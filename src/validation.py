import cv2
import numpy as np
from collections import Counter

def detect_rectangles_and_analyze(image_path):
    # 1. Load image
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"Could not load image: {image_path}")
    
    original = img.copy()
    height, width = img.shape[:2]

    # 2. Convert to grayscale and blur
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)

    # 3. Edge detection
    edges = cv2.Canny(blurred, 50, 150)

    # 4. Find contours
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    rectangles = []
    print(f"{'No':<4} {'Area (px²)':<12} {'Width':<8} {'Height':<8} {'Dominant Color (BGR)':<20} {'Color (RGB)'}")
    print("-" * 80)

    for i, cnt in enumerate(contours):
        # Approximate contour to polygon
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)

        # Keep only quadrilaterals (4 corners)
        if len(approx) == 4:
            x, y, w, h = cv2.boundingRect(approx)

            # Filter very small or very large noise
            area = w * h
            if area < 500 or area > (width * height * 0.8):  # adjust thresholds as needed
                continue

            # Get the region of interest (the rectangle content)
            roi = original[y:y+h, x:x+w]

            # Calculate dominant color using k-means clustering (robust)
            pixels = roi.reshape(-1, 3)
            pixels = np.float32(pixels)

            criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0)
            K = 1
            _, labels, centers = cv2.kmeans(pixels, K, None, criteria, 10, cv2.KMEANS_RANDOM_CENTERS)
            dominant_bgr = centers[0].astype(int)
            dominant_rgb = tuple(map(int, dominant_bgr[::-1]))  # convert BGR → RGB

            rectangles.append({
                'index': i+1,
                'area': area,
                'width': w,
                'height': h,
                'dominant_color_bgr': tuple(map(int, dominant_bgr)),
                'dominant_color_rgb': dominant_rgb,
                'bbox': (x, y, w, h)
            })

            # Print info
            print(f"{i+1:<4} {area:<12} {w:<8} {h:<8} {str(tuple(map(int, dominant_bgr))):<20} {dominant_rgb}")

            # Draw rectangle and label on image
            cv2.rectangle(img, (x, y), (x+w, y+h), (0, 255, 0), 2)
            label = f"{i+1}: {area}px²"
            cv2.putText(img, label, (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

    # Final summary
    print("-" * 80)
    print(f"Total rectangles detected: {len(rectangles)}")
    if rectangles:
        total_area = sum(r['area'] for r in rectangles)
        print(f"Total area of all rectangles: {total_area} pixels")
        print(f"Image resolution: {width}×{height} = {width*height} pixels")

    # Show result
    # cv2.imshow('Detected Rectangles', img)
    # cv2.imshow('Edges', edges)
    # cv2.waitKey(0)
    # cv2.destroyAllWindows()

    return rectangles, original

# ==================== USAGE ====================
if __name__ == "__main__":
    # Replace with your image path
    image_path = "data/sample_image1.png"   # Put your image here (e.g., grid of colored rectangles)
    image_path = "data/sample_image2.png"   # Put your image here (e.g., grid of colored rectangles)

    try:
        rectangles, original_img = detect_rectangles_and_analyze(image_path)

        # Optional: Save annotated image
        cv2.imwrite("output/output_with_rectangles.jpg", original_img)

        # Optional: Save results to CSV
        import csv
        with open("output/rectangle_analysis.csv", "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["ID", "Area(px²)", "Width", "Height", "Color_RGB", "Color_BGR"])
            for r in rectangles:
                writer.writerow([r['index'], r['area'], r['width'], r['height'], r['dominant_color_rgb'], r['dominant_color_bgr']])

        print("\nResults saved to 'output/rectangle_analysis.csv' and 'output/output_with_rectangles.jpg'")

    except Exception as e:
        print("Error:", e)