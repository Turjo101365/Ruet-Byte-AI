"""usage: python tools/watch.py BASE_URL -- ping /health every 60 s, print latency, shout DOWN after 2 failures."""
import sys
import time
from datetime import datetime

import httpx

base, fails = sys.argv[1].rstrip("/"), 0
while True:
    t0 = time.monotonic()
    try:
        ok = httpx.get(f"{base}/health", timeout=60).json().get("status") == "ok"
    except Exception:
        ok = False
    ms = (time.monotonic() - t0) * 1000
    fails = 0 if ok else fails + 1
    print(f"{datetime.now():%H:%M:%S} {'up' if ok else 'FAIL'} {ms:.0f}ms", flush=True)
    if fails >= 2:
        print("\a*** DOWN ***", flush=True)
    time.sleep(60)
