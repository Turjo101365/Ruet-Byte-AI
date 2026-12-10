"""Replay a night JSON against a base URL and diff every graded field.

usage: python tests/replay.py tests/night0.json http://localhost:8000 [--fresh]
--fresh rewrites session_id to a random one so the night can be replayed repeatedly.
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
import uuid

import httpx

GRADED = ("decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts")


def _seq(d):
    return d["event"].get("seq") if isinstance(d["event"], dict) else None


def _typ(d):
    return d["event"].get("type") if isinstance(d["event"], dict) else "non-object"


def diff(exp_status, exp_body, status, body):
    out = []
    if status != exp_status:
        out.append(f"status {status} != {exp_status}")
    if not isinstance(body, dict):
        return out + [f"body not object: {body!r}"]
    if "error" in exp_body:
        if body.get("error") != exp_body["error"]:
            out.append(f"error {body.get('error')} != {exp_body['error']}")
        return out
    for k in GRADED:
        if k not in exp_body:
            continue
        if k == "facts":
            got = body.get("facts") or {}
            for fk, fv in exp_body["facts"].items():
                if got.get(fk, "<absent>") != fv or type(got.get(fk)) is not type(fv):
                    out.append(f"facts[{fk}] {got.get(fk, '<absent>')!r} != {fv!r}")
            continue
        if body.get(k) != exp_body[k]:
            out.append(f"{k} {body.get(k)!r} != {exp_body[k]!r}")
    return out


async def run(path, base, fresh=False, transport=None, quiet=False):
    night = json.load(open(path, encoding="utf-8"))
    deliveries = night["deliveries"]
    sid_map = {}

    def prep(ev):
        ev = json.loads(json.dumps(ev))
        if fresh and isinstance(ev, dict) and "session_id" in ev:
            sid_map.setdefault(ev["session_id"], f"{ev['session_id']}-{uuid.uuid4().hex[:8]}")
            ev["session_id"] = sid_map[ev["session_id"]]
        return ev

    results = [None] * len(deliveries)
    async with httpx.AsyncClient(base_url=base, timeout=15, transport=transport) as c:
        async def send(i):
            d = deliveries[i]
            t0 = time.monotonic()
            r = await c.post("/decide", content=json.dumps(prep(d["event"]), ensure_ascii=False).encode())
            try:
                body = r.json()
            except Exception:
                body = r.text
            results[i] = (r.status_code, body, time.monotonic() - t0)

        i = 0
        wave_idx = 0
        while i < len(deliveries):
            d = deliveries[i]
            if d.get("wave") == "ooo":
                block = d.get("block", 0)
                idxs = []
                while i < len(deliveries) and deliveries[i].get("wave") == "ooo" \
                        and deliveries[i].get("block", 0) == block:
                    idxs.append(i)
                    i += 1
                order = night.get("waves", [{}])[wave_idx].get("order") if wave_idx < len(night.get("waves", [])) else None
                wave_idx += 1
                if order:
                    by_seq = {_seq(deliveries[j]): j for j in idxs}
                    idxs = [by_seq[s] for s in order if s in by_seq] + [j for j in idxs if _seq(deliveries[j]) not in order]
                tasks = []
                for j in idxs:
                    tasks.append(asyncio.create_task(send(j)))
                    await asyncio.sleep(0.05)
                await asyncio.gather(*tasks)
            else:
                await send(i)
                i += 1

    ok = 0
    for d, res in zip(deliveries, results):
        st, body, dt = res
        ds = diff(d["status"], d["body"], st, body)
        seq = _seq(d)
        if ds:
            print(f"seq {seq} ({_typ(d)}) [{dt:.2f}s] DIFF: " + "; ".join(ds)) if not quiet else None
        else:
            ok += 1
            print(f"seq {seq} ({_typ(d)}) [{dt:.2f}s] ok") if not quiet else None
    quiet or print(f"\n{ok}/{len(deliveries)} deliveries match\n{'PASS' if ok == len(deliveries) else 'FAIL'}")
    return ok == len(deliveries)


if __name__ == "__main__":
    good = asyncio.run(run(sys.argv[1], sys.argv[2], "--fresh" in sys.argv))
    sys.exit(0 if good else 1)
