"""Self-ping every 10 minutes while awake (layer 3 of keep-alive).
Render sets RENDER_EXTERNAL_URL automatically; override with SELF_URL."""
import asyncio
import os

import httpx

INTERVAL_S = int(os.getenv("KEEPALIVE_INTERVAL_S", "600"))


async def _loop():
    url = (os.getenv("SELF_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")
    if not url:
        return
    async with httpx.AsyncClient(timeout=30) as client:
        while True:
            await asyncio.sleep(INTERVAL_S)
            try:
                await client.get(f"{url}/health")
            except Exception:
                pass  # never let keep-alive crash the app


def start_keepalive() -> asyncio.Task:
    return asyncio.create_task(_loop())
