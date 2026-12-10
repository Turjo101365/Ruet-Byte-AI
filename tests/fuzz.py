"""usage: python tests/fuzz.py BASE_URL [nights=3] [seed]
Random nights: shuffled ooo waves, duplicates, one dropped seq whose late copy must get 409 STALE_SEQ."""
import asyncio
import random
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import nightgen as g  # noqa: E402


async def night(base, rng):
    sid = g.new_sid("FUZZ")
    n = rng.randint(15, 30)
    evs = [g.event(sid, s, rng) for s in range(2, n + 1)]
    dropped = rng.choice(evs[2:-2])
    stored = {}
    async with httpx.AsyncClient(base_url=base, timeout=15) as c:
        assert (await g.post(c, g.start(sid, 50000)))[0] == 200
        live = [e for e in evs if e is not dropped]
        for i in range(0, len(live), 4):
            wave = live[i:i + 4]
            rng.shuffle(wave)
            res = await asyncio.gather(*(g.post(c, e) for e in wave))
            for e, (st, b) in zip(wave, res):
                assert st == 200, (e["seq"], st, b)
                if "balance_after" in b:
                    assert b["balance_after"] >= 0, (e["seq"], b)
                stored[e["seq"]] = (st, b)
            dup = rng.choice(wave)
            assert await g.post(c, dict(dup, received_at=g.ts(99999))) == stored[dup["seq"]], "duplicate differs"
        await asyncio.sleep(4)
        assert await g.post(c, dropped) == (409, {"error": "STALE_SEQ"}), "late copy not stale"
    return n


async def main(base, nights, seed):
    rng = random.Random(seed)
    sizes = await asyncio.gather(*(night(base, random.Random(rng.random())) for _ in range(nights)))
    print(f"fuzz: {nights} nights ({sum(sizes)} events), seed {seed}\nFUZZ PASS")


if __name__ == "__main__":
    a = sys.argv
    asyncio.run(main(a[1], int(a[2]) if len(a) > 2 else 3, int(a[3]) if len(a) > 3 else random.randrange(10**6)))
