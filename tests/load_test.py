"""usage: python tests/load_test.py BASE_URL  -- 5 Night 0 replays in parallel + a 30-request burst on one account."""
import asyncio
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import nightgen as g, replay  # noqa: E402


async def burst(base):
    sid = g.new_sid("LOAD")
    async with httpx.AsyncClient(base_url=base, timeout=15) as c:
        assert (await g.post(c, g.start(sid, 100000)))[0] == 200
        evs = []
        for s in range(2, 32):
            e = g.event(sid, s, __import__("random").Random(s))
            evs.append(dict(e, type="TRANSFER", account_id="A-1", amount=5000, rail="NPSB", device_id="D-1",
                            geo="Dhaka", memo=None,
                            counterparty={"account_id": "X-1", "bank": "B", "name": "N", "first_seen": "2026-01-01"}))
        res = await asyncio.gather(*(g.post(c, e) for e in evs))
    approved = sum(5000 for st, b in res if b.get("decision") in ("APPROVE", "HOLD"))
    assert all(st == 200 for st, _ in res), res
    assert all(b["balance_after"] >= 0 for _, b in res), "negative balance"
    assert approved == 100000, f"overspend/underspend: {approved}"
    assert min(b["balance_after"] for _, b in res) == 0
    print(f"burst: 30 transfers, {approved} spent of 100000, no overspend")


async def main(base):
    results = await asyncio.gather(*(replay.run("tests/night0.json", base, fresh=True, quiet=True) for _ in range(5)),
                                   burst(base))
    assert all(results[:5]), f"parallel Night 0 replays: {results[:5]}"
    print("5 parallel Night 0 replays: all PASS (no cross-session leak)")
    print("LOAD PASS")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
