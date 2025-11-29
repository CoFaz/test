# This reads polling_url and request_id from poll_results folder
import time
import requests
from pathlib import Path

# Read polling_url and request_id from poll_results folder
poll_results_dir = Path("poll_results")
with open(poll_results_dir / "polling_url.txt", "r") as f:
    polling_url = f.read().strip()

with open(poll_results_dir / "request_id.txt", "r") as f:
    request_id = f.read().strip()

while True:
    time.sleep(0.5)
    result = requests.get(
        polling_url,
        headers={
            'accept': 'application/json',
            'x-key': '9f8ee884-d0e5-41e4-948b-d1e62f837c36',
        },
        params={
            'id': request_id,
        },
    ).json()
    
    status = result["status"]
    print(f"Status: {status}")
    
    if status == "Ready":
        print(f"Result: {result['result']['sample']}")
        break
    elif status in ["Error", "Failed"]:
        print(f"Generation failed: {result}")
        break