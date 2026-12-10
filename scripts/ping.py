"""Keep-alive ping for the Render cron job: GET $TARGET_URL/health with retries (covers a cold start)."""
import os
import sys
import time
import urllib.request

url = os.environ["TARGET_URL"].rstrip("/") + "/health"
for i in range(4):
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            print(f"attempt {i + 1}: {r.status}")
            if r.status == 200:
                sys.exit(0)
    except Exception as e:
        print(f"attempt {i + 1}: {e!r}")
    time.sleep(15)
sys.exit(1)
