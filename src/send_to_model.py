"""
Send an image + prompt to a Black Forest Labs FLUX model via API
and save the returned edited image.

This script uses Replicate's REST API to call BFL's FLUX models
(`black-forest-labs/flux-dev` or `black-forest-labs/flux-pro`).

Requirements:
- Put a token in `.env` at repo root (or export in your shell). Supported keys in order: `REPLICATE_API_TOKEN`, `REPLICATE_TOKEN`, `BFL_API_KEY`, `API_TOKEN`.
- Install deps: `pip install -r requirements.txt`

Usage:
	python -m src.send_to_model \
		--image path/to/input.jpg \
		--output output/edited.jpg \
		--model black-forest-labs/flux-dev \
		--strength 0.7 --guidance 3.5 --seed 42 \
		--prompt-file config/prompt.yaml

Prompt precedence:
- If `--prompt` is provided, it overrides the YAML.
- Otherwise the script loads `prompt` from `--prompt-file` (default: `config/prompt.yaml`).

Notes:
- `image` is uploaded first to Replicate's Files API, then used by the prediction.
- Output is downloaded from the prediction's `output` URL.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import requests
from dotenv import load_dotenv, find_dotenv
import yaml


REPLICATE_API_BASE = "https://api.replicate.com/v1"

# Load environment variables from .env if present (best-effort at import time)
load_dotenv(find_dotenv(), override=False)


@dataclass
class PredictionResult:
	id: str
	status: str
	output: Optional[Any]


def _require_env(name: str) -> str:
	val = os.getenv(name)
	if not val:
		raise RuntimeError(f"Environment variable {name} is required")
	return val


def get_replicate_token() -> str:
	"""Return a valid API token from common env keys.

	Checks in order:
	- REPLICATE_API_TOKEN
	- REPLICATE_TOKEN
	- BFL_API_KEY
	- API_TOKEN
	"""
	for key in ("REPLICATE_API_TOKEN", "REPLICATE_TOKEN", "BFL_API_KEY", "API_TOKEN"):
		val = os.getenv(key)
		if val:
			return val
	raise RuntimeError(
		"No API token found. Set one of: REPLICATE_API_TOKEN, REPLICATE_TOKEN, BFL_API_KEY, API_TOKEN (via .env or environment)."
	)


def upload_file_to_replicate(file_path: Path, token: str) -> str:
	url = f"{REPLICATE_API_BASE}/files"
	headers = {"Authorization": f"Bearer {token}"}

	with file_path.open("rb") as f:
		files = {"file": (file_path.name, f, "application/octet-stream")}
		resp = requests.post(url, headers=headers, files=files, timeout=120)
	if resp.status_code >= 300:
		try:
			detail = resp.json()
		except Exception:
			detail = resp.text
		raise RuntimeError(f"Failed to upload file: {resp.status_code} {detail}")

	data = resp.json()
	if "id" not in data or "serve_url" not in data:
		raise RuntimeError(f"Unexpected upload response: {data}")
	return data["serve_url"]


def create_prediction(
	model: str,
	token: str,
	input_payload: Dict[str, Any],
) -> PredictionResult:
	url = f"{REPLICATE_API_BASE}/predictions"
	headers = {
		"Authorization": f"Bearer {token}",
		"Content-Type": "application/json",
	}
	body = {"model": model, "input": input_payload}
	resp = requests.post(url, headers=headers, json=body, timeout=120)

	if resp.status_code >= 300:
		try:
			detail = resp.json()
		except Exception:
			detail = resp.text
		raise RuntimeError(f"Failed to create prediction: {resp.status_code} {detail}")

	data = resp.json()
	return PredictionResult(
		id=data.get("id", ""),
		status=data.get("status", ""),
		output=data.get("output"),
	)


def get_prediction(prediction_id: str, token: str) -> PredictionResult:
	url = f"{REPLICATE_API_BASE}/predictions/{prediction_id}"
	headers = {"Authorization": f"Bearer {token}"}
	resp = requests.get(url, headers=headers, timeout=120)
	if resp.status_code >= 300:
		try:
			detail = resp.json()
		except Exception:
			detail = resp.text
		raise RuntimeError(f"Failed to fetch prediction: {resp.status_code} {detail}")

	data = resp.json()
	return PredictionResult(
		id=data.get("id", prediction_id),
		status=data.get("status", ""),
		output=data.get("output"),
	)


def download_file(url: str, dest: Path) -> None:
	with requests.get(url, stream=True, timeout=300) as r:
		r.raise_for_status()
		dest.parent.mkdir(parents=True, exist_ok=True)
		with dest.open("wb") as f:
			for chunk in r.iter_content(chunk_size=8192):
				if chunk:
					f.write(chunk)


def run_image_edit(
	image_path: Path,
	prompt: str,
	output_path: Path,
	model: str = "black-forest-labs/flux-dev",
	strength: float = 0.7,
	guidance: float = 3.5,
	seed: Optional[int] = None,
	image_size: Optional[str] = None,
) -> Path:
	token = get_replicate_token()

	# 1) Upload the source image to Replicate to obtain a URL
	image_url = upload_file_to_replicate(image_path, token)

	# 2) Create prediction. Common inputs for FLUX img2img on Replicate
	input_payload: Dict[str, Any] = {
		"prompt": prompt,
		"image": image_url,
		"strength": float(strength),
		"guidance": float(guidance),
	}
	if seed is not None:
		input_payload["seed"] = int(seed)
	if image_size:
		input_payload["image_size"] = image_size  # e.g., "square", "landscape", or WxH like "1024x768"

	pred = create_prediction(model=model, token=token, input_payload=input_payload)

	# 3) Poll until completion
	while pred.status in {"starting", "processing", "queued"}:
		time.sleep(1.2)
		pred = get_prediction(pred.id, token)

	if pred.status != "succeeded":
		raise RuntimeError(f"Prediction failed with status '{pred.status}' and output: {pred.output}")

	# Replicate typically returns a list of image URLs in output
	output_urls = pred.output
	if not output_urls:
		raise RuntimeError("No output received from prediction")

	# Choose the first output
	if isinstance(output_urls, list):
		first_url = output_urls[0]
	else:
		first_url = output_urls

	download_file(first_url, output_path)
	return output_path


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
	parser = argparse.ArgumentParser(description="Edit an image using BFL FLUX via Replicate API")
	parser.add_argument("--image", required=True, help="Path to input image")
	parser.add_argument("--prompt", required=False, help="Text prompt describing the edit (overrides YAML)")
	parser.add_argument(
		"--output",
		default="output/edited.jpg",
		help="Destination path for the edited image (default: output/edited.jpg)",
	)
	parser.add_argument(
		"--model",
		default="black-forest-labs/flux-dev",
		help="Replicate model id (e.g., black-forest-labs/flux-dev or flux-pro)",
	)
	parser.add_argument("--strength", type=float, default=0.7, help="Edit strength (0-1)")
	parser.add_argument("--guidance", type=float, default=3.5, help="Guidance scale")
	parser.add_argument("--seed", type=int, default=None, help="Optional seed for reproducibility")
	parser.add_argument("--image-size", default=None, help='Optional size: "square", "landscape", or WxH like "1024x768"')
	parser.add_argument("--prompt-file", default="config/prompt.yaml", help="Path to YAML with a 'prompt' field")
	parser.add_argument("--env-file", default=".env", help="Path to .env file containing API token")
	return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> None:
	args = parse_args(argv)
	image_path = Path(args.image)
	output_path = Path(args.output)

	# Explicitly load the provided .env file if present
	env_path = Path(args.env_file)
	if env_path.exists():
		load_dotenv(env_path, override=False)

	if not image_path.exists():
		raise SystemExit(f"Input image not found: {image_path}")

	# Determine prompt: CLI overrides YAML
	prompt_text: Optional[str] = args.prompt
	if not prompt_text:
		prompt_path = Path(args.prompt_file)
		if not prompt_path.exists():
			raise SystemExit(f"Prompt file not found: {prompt_path}")
		with prompt_path.open("r", encoding="utf-8") as f:
			data = yaml.safe_load(f) or {}
		prompt_text = data.get("prompt")
		if not prompt_text:
			raise SystemExit(f"No 'prompt' key found in YAML: {prompt_path}")

	saved = run_image_edit(
		image_path=image_path,
		prompt=prompt_text,
		output_path=output_path,
		model=args.model,
		strength=args.strength,
		guidance=args.guidance,
		seed=args.seed,
		image_size=args.image_size,
	)
	print(f"Saved: {saved}")


if __name__ == "__main__":
	main()
