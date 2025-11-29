# Install requests: pip install requests

import os
import base64
import requests
from pathlib import Path

# Optional: Set path to input image for image-to-image editing
# Leave as None for text-to-image generation only
input_image_path = "Sample.png"  # e.g., "path/to/your/image.png"

# Prepare the request payload
payload = {
    'prompt': '''Industrial Design Visualization Prompt: 2D Computing PCB Board Layout

Spacing & Alignment: All lines and edges should be perfectly orthogonal or parallel to the board edges. You are given a starting image, you should keep all the starting components with the correct label and move them to make them fit closer together, reducing white space but without overlaps.

Style Modifiers: 2D top-down view, clean lines.

Constraint: No shadows, gradients, reflections, or any elements that suggest 3D depth. The focus is on the geometric layout.''',
    "aspect_ratio": "1:1"
}

# Add image input if provided (for image-to-image editing)
if input_image_path and os.path.exists(input_image_path):
    # Read and encode image as base64
    with open(input_image_path, "rb") as image_file:
        image_data = base64.b64encode(image_file.read()).decode('utf-8')
        payload['image'] = image_data
    print(f"Using input image: {input_image_path}")
else:
    print("Generating image from text prompt only (no input image)")

request = requests.post(
    'https://api.bfl.ai/v1/flux-kontext-pro',
    headers={
        'accept': 'application/json',
        'x-key': '9f8ee884-d0e5-41e4-948b-d1e62f837c36',
        'Content-Type': 'application/json',
    },
    json=payload,
).json()

print(request)
request_id = request["id"]
polling_url = request["polling_url"]
print(f"Request ID: {request_id}")
print(f"Polling URL: {polling_url}")

# Export polling_url to poll_results folder
poll_results_dir = Path("poll_results")
poll_results_dir.mkdir(exist_ok=True)

with open(poll_results_dir / "polling_url.txt", "w") as f:
    f.write(polling_url)

with open(poll_results_dir / "request_id.txt", "w") as f:
    f.write(request_id)






