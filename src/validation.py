import cv2
import numpy as np
import csv
import glob
def analyze_rectangles_and_empty_space(image_path):
    # Load image
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"Cannot load image: {image_path}")

    original = img.copy()
    height, width = img.shape[:2]
    total_pixels = width * height

    # Grayscale → Blur → Edge detection
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)

    # Find external contours
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    rectangles = []
    mask = np.zeros((height, width), dtype=np.uint8)  # To mark filled rectangle areas

    print(f"{'ID':<4} {'Area (px²)':<12} {'Width':<8} {'Height':<8} {'Color (RGB)':<15} {'% of Image'}")
    print("-" * 75)

    total_rectangle_pixels = 0

    for i, cnt in enumerate(contours):
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)

        if len(approx) == 4:  # Quadrilateral
            x, y, w, h = cv2.boundingRect(approx)
            area = w * h

            # Filter noise (adjust these thresholds if needed)
            if area < 500 or area > (total_pixels * 0.8):
                continue

            roi = original[y:y+h, x:x+w]
            pixels = roi.reshape(-1, 3)
            pixels = np.float32(pixels)

            # Dominant color via k-means
            _, _, centers = cv2.kmeans(pixels, 1, None,
                                      (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0),
                                      10, cv2.KMEANS_RANDOM_CENTERS)
            dominant_bgr = centers[0].astype(int).flatten()
            dominant_rgb = tuple(dominant_bgr[::-1])

            rectangles.append({
                'id': len(rectangles) + 1,
                'area': area,
                'width': w,
                'height': h,
                'color_rgb': dominant_rgb,
                'bbox': (x, y, w, h)
            })

            # Mark this rectangle on the mask (to avoid double-counting overlapping ones)
            cv2.rectangle(mask, (x, y), (x + w, y + h), 255, -1)

            total_rectangle_pixels += area

            percent = (area / total_pixels) * 100
            print(f"{len(rectangles):<4} {area:<12} {w:<8} {h:<8} {str(dominant_rgb):<15} {percent:.2f}%")

            # Draw on output image
            cv2.rectangle(img, (x, y), (x + w, y + h), (0, 255, 0), 3)
            cv2.putText(img, str(len(rectangles)), (x + 5, y + 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)

    # Calculate real occupied pixels (handles overlapping rectangles correctly)
    real_occupied_pixels = np.sum(mask == 255)
    empty_pixels = total_pixels - real_occupied_pixels
    empty_percentage = (empty_pixels / total_pixels) * 100

    # Final Summary
    print("=" * 75)
    print(f"Image resolution          : {width} × {height} = {total_pixels:,} pixels")
    print(f"Detected rectangles       : {len(rectangles)}")
    print(f"Pixels covered (no overlap): {real_occupied_pixels:,}")
    print(f"Empty space pixels        : {empty_pixels:,}")
    print(f"Empty space percentage    : {empty_percentage:.2f}%")
    print(f"Filled percentage         : {100 - empty_percentage:.2f}%")

    # Visual result
    cv2.putText(img, f"Empty: {empty_pixels:,} px ({empty_percentage:.1f}%)",
                (10, height - 20), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 3)

    # cv2.imshow("Detected Rectangles", img)
    # cv2.imshow("Occupied Mask (white = filled)", mask)
    # cv2.waitKey(0)
    # cv2.destroyAllWindows()
    image_name = image_path.split("/")[-1].split(".")[0]    
    # Save results
    cv2.imwrite(f"output/{image_name}_rectangles_labeled.jpg", img)
    cv2.imwrite(f"output/{image_name}_mask_occupied_areas.jpg", mask)

    # Save to CSV
    with open(f"output/{image_name}_rectangle_report.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["ID", "Area_px", "Width", "Height", "Color_RGB", "Percentage"])
        for r in rectangles:
            writer.writerow([r['id'], r['area'], r['width'], r['height'], r['color_rgb'],
                           (r['area']/total_pixels)*100])

    print("\nFiles saved:")
    print("   → output/output_rectangles_labeled.jpg")
    print("   → output/mask_occupied_areas.jpg")
    print("   → output/rectangle_report.csv")

    return {
        'total_pixels': total_pixels,
        'occupied_pixels': real_occupied_pixels,
        'empty_pixels': empty_pixels,
        'empty_percentage': empty_percentage,
        'rectangle_count': len(rectangles),
        'rectangles': rectangles
    }

# ==================== RUN IT ====================
if __name__ == "__main__":
    image_paths = glob.glob("data/*.png")   # ← Change to your image!

    for image_path in sorted(image_paths):
        print(f"\nAnalyzing image: {image_path}\n")
        result = analyze_rectangles_and_empty_space(image_path)