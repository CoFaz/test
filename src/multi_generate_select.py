import os
import sys
import json
import time
import argparse
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

from flux_generate import submit_generation
from poll_results import poll_until_ready
from validation import analyze_rectangles_and_empty_space
from send_to_model import _load_prompt_from_yaml, _load_image_from_yaml, _save_image


def generate_and_validate(
    prompt: str,
    aspect_ratio: str,
    input_image_path: Optional[Path],
    api_key: Optional[str],
    sleep_seconds: float,
    timeout_seconds: float,
    output_dir: Path,
    count: int,
) -> List[Dict[str, Any]]:
    """Generate multiple candidate images, validate each, and return metrics list."""
    candidates: List[Dict[str, Any]] = []
    for i in range(1, count + 1):
        print(f"\n=== Generating candidate {i}/{count} ===")
        request_id, polling_url = submit_generation(
            prompt=prompt,
            aspect_ratio=aspect_ratio,
            input_image_path=str(input_image_path) if input_image_path else None,
            api_key=api_key,
        )
        print(f"Request ID: {request_id}")

        def progress_cb(status: str, _data):
            print(f"Status: {status}")

        result = poll_until_ready(
            polling_url=polling_url,
            request_id=request_id,
            api_key=api_key,
            sleep_seconds=sleep_seconds,
            timeout_seconds=timeout_seconds,
            on_progress=progress_cb,
        )
        sample = result.get("result", {}).get("sample")
        if not sample:
            print("No sample returned; skipping this candidate.")
            candidates.append({
                "index": i,
                "path": None,
                "error": "No sample in API response"
            })
            continue
        saved_path = _save_image(sample, output_dir, filename_prefix=f"flux_candidate_{i}")
        print(f"Candidate {i} saved to: {saved_path}")
        # Run validation
        try:
            summary = analyze_rectangles_and_empty_space(str(saved_path))
            rectangles = summary.get("rectangles", [])
            rect_areas = [r.get("area") for r in rectangles if isinstance(r, dict) and r.get("area") is not None]
            candidates.append({
                "index": i,
                "path": str(saved_path),
                "empty_percentage": summary.get("empty_percentage"),
                "rectangle_count": summary.get("rectangle_count"),
                "occupied_pixels": summary.get("occupied_pixels"),
                "total_pixels": summary.get("total_pixels"),
                "rect_areas": rect_areas,
            })
        except Exception as e:
            print(f"Validation failed for candidate {i}: {e}")
            candidates.append({
                "index": i,
                "path": str(saved_path),
                "error": str(e),
            })
        # Small pause to avoid hammering API too fast
        time.sleep(0.2)
    return candidates


def _size_match_score(orig_areas: List[float], cand_areas: List[float]) -> float:
    """Compute a size-match score: lower is better (mean relative difference).

    - Sort both lists and compare up to min length.
    - If lengths differ, penalize by adding 1.0 per missing/excess element.
    """
    if not orig_areas or not cand_areas:
        return float("inf")
    a = sorted([float(x) for x in orig_areas])
    b = sorted([float(x) for x in cand_areas])
    n = min(len(a), len(b))
    if n == 0:
        return float("inf")
    diffs = []
    for i in range(n):
        oa, ca = a[i], b[i]
        if oa <= 0:
            diffs.append(1.0)
        else:
            diffs.append(abs(ca - oa) / oa)
    penalty = abs(len(a) - len(b)) * 1.0
    return (sum(diffs) / n) + penalty


def select_best(
    candidates: List[Dict[str, Any]],
    original_rect_count: Optional[int],
    original_rect_areas: Optional[List[float]],
) -> Optional[Dict[str, Any]]:
    """Select the best candidate prioritizing:
    1) Matching rectangle count to original
    2) Better size match to original block areas
    3) Lower empty percentage
    """
    valid = [c for c in candidates if c.get("empty_percentage") is not None]
    if not valid:
        return None

    def sort_key(c: Dict[str, Any]) -> Tuple[int, float, float]:
        count_mismatch = 0
        if original_rect_count is not None:
            count_mismatch = 0 if c.get("rectangle_count") == original_rect_count else 1
        size_score = float("inf")
        if original_rect_areas:
            size_score = _size_match_score(original_rect_areas, c.get("rect_areas", []))
        empty = float(c.get("empty_percentage", float("inf")))
        return (count_mismatch, size_score, empty)

    best = min(valid, key=sort_key)
    return best


def main():
    parser = argparse.ArgumentParser(description="Generate multiple images, validate, and select best.")
    parser.add_argument("--num", type=int, default=5, help="Number of candidates to generate")
    parser.add_argument("--aspect", type=str, default="1:1", help="Aspect ratio for generation")
    parser.add_argument("--prompt", type=str, default=None, help="Override prompt text")
    parser.add_argument("--input", type=str, default=None, help="Path to input image for editing")
    parser.add_argument("--sleep", type=float, default=0.75, help="Polling sleep seconds")
    parser.add_argument("--timeout", type=float, default=300, help="Polling timeout seconds")
    parser.add_argument("--output", type=str, default="output", help="Output directory")
    args = parser.parse_args()

    workspace_root = Path(__file__).resolve().parents[1]
    config_prompt_path = workspace_root / "config" / "prompt.yaml"

    prompt = args.prompt or _load_prompt_from_yaml(config_prompt_path) or (
        "Edit the input image to reduce occupied area while preserving recognizability and topology."
    )

    input_image_path: Optional[Path] = None
    if args.input:
        ipath = Path(args.input)
        if ipath.exists():
            input_image_path = ipath
    else:
        inferred = _load_image_from_yaml(config_prompt_path)
        if inferred:
            ipath = workspace_root / "data" / inferred
            if ipath.exists():
                input_image_path = ipath

    if input_image_path:
        print(f"Using input image: {input_image_path}")
    else:
        print("No input image provided or found; pure text-to-image mode.")

    api_key = os.getenv("BFL_API_KEY")
    output_dir = workspace_root / args.output
    output_dir.mkdir(exist_ok=True)

    original_rect_count: Optional[int] = None
    original_rect_areas: Optional[List[float]] = None
    if input_image_path and input_image_path.exists():
        try:
            print("Analyzing original image for baseline shape count...")
            original_summary = analyze_rectangles_and_empty_space(str(input_image_path))
            original_rect_count = original_summary.get("rectangle_count")
            orig_rectangles = original_summary.get("rectangles", [])
            original_rect_areas = [r.get("area") for r in orig_rectangles if isinstance(r, dict) and r.get("area") is not None]
            print(f"Original rectangle count: {original_rect_count}")
        except Exception as e:
            print(f"Failed to analyze original image: {e}")

    candidates = generate_and_validate(
        prompt=prompt,
        aspect_ratio=args.aspect,
        input_image_path=input_image_path,
        api_key=api_key,
        sleep_seconds=args.sleep,
        timeout_seconds=args.timeout,
        output_dir=output_dir,
        count=args.num,
    )

    best = select_best(candidates, original_rect_count, original_rect_areas)
    summary_path = output_dir / "multi_generation_summary.json"
    payload = {
        "prompt": prompt,
        "input_image": str(input_image_path) if input_image_path else None,
        "original_rectangle_count": original_rect_count,
        "candidates": candidates,
        "selected": best,
        "selection_reason": (
            "Prioritized rectangle count match, then closest block sizes, then lowest empty percentage"
        ),
    }
    summary_path.write_text(json.dumps(payload, indent=2))
    if best:
        print(f"\nBest candidate: {best['path']} (empty %={best.get('empty_percentage')}, rectangles={best.get('rectangle_count')})")
    else:
        print("\nNo valid candidate selected.")
    print(f"Full summary written to {summary_path}")

    return 0 if best else 1


if __name__ == "__main__":
    sys.exit(main())
