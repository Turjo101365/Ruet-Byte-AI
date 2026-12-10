"""Paraphrase stress suite: compile every hand-written text in tests/rules_gold.json (cache off)
and diff it against the gold JSON by meaning.

usage: python tools/paraphrase_suite.py [--only G01,G02] [--concurrency 2]

Meaning-equal: children of all/any and elements of in/not_in/contains_any are compared as sets
(order never changes the truth), and every undefined.* name is the same (all read as missing).
"""
import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# the suite's compiles must never land in the committed cache
os.environ["RULE_CACHE"] = str(Path(tempfile.gettempdir()) / "paraphrase_suite_cache.json")
sys.path.insert(0, str(ROOT))

from app import compiler  # noqa: E402


def meaning(c):
    """Order-free, undefined-name-free form of a condition."""
    if "fact" in c:
        f = "undefined.*" if c["fact"].startswith("undefined.") else c["fact"]
        v = c["value"]
        if c["op"] in ("in", "not_in", "contains_any") and isinstance(v, list):
            v = sorted(json.dumps(x, ensure_ascii=False) for x in v)
        if c["op"] == "is_missing":
            v = None
        return ["leaf", f, c["op"], json.dumps(v, ensure_ascii=False)]
    if "not" in c:
        return ["not", meaning(c["not"])]
    k = "all" if "all" in c else "any"
    return [k, sorted(json.dumps(meaning(x)) for x in c[k])]


def same(a, b):
    return (meaning(a["when"]) == meaning(b["when"]) and a["then"] == b["then"]
            and a["stop"] == b["stop"])


async def one(rule, i, text, sem):
    async with sem:
        compiler._cache.clear()
        t0 = time.monotonic()
        try:
            got = await compiler._compile(text, f"suite-{rule['id']}-{i}",
                                          time.monotonic() + compiler.DEADLINE_S,
                                          asyncio.Semaphore(compiler.PER_RULESET_CALLS))
            err = None
        except Exception as e:  # report, keep going
            got, err = None, repr(e)
        return rule, i, text, got, err, (time.monotonic() - t0) * 1000


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--concurrency", type=int, default=2)  # XPL free tier: 10 requests/min/model
    a = ap.parse_args()
    gold = json.loads((ROOT / "tests" / "rules_gold.json").read_text(encoding="utf-8"))
    if a.only:
        keep = set(a.only.split(","))
        gold = [g for g in gold if g["id"] in keep]
    sem = asyncio.Semaphore(a.concurrency)
    jobs = [one(g, i, t, sem) for g in gold for i, t in enumerate(g["texts"])]
    results = await asyncio.gather(*jobs)

    per = defaultdict(lambda: [0, 0])
    fails, lat, ok_n = [], [], 0
    for rule, i, text, got, err, ms in results:
        lat.append(ms)
        good = got is not None and same(got, compiler.normalize(rule["gold"]))
        ok_n += good
        for c in rule["constructs"]:
            per[c][0] += good
            per[c][1] += 1
        if not good:
            fails.append((rule, i, text, got, err))

    print("\nper construct:")
    for c, (g, n) in sorted(per.items(), key=lambda kv: kv[1][0] / kv[1][1]):
        print(f"  {c:28s} {g}/{n}")
    for rule, i, text, got, err in fails:
        print(f"\nFAIL {rule['id']} text {i}: {text}")
        print("  want:", compiler.canon(compiler.normalize(rule["gold"])))
        print("  got: ", err or compiler.canon(got))
    lat.sort()
    p95 = lat[max(0, int(round(0.95 * len(lat))) - 1)]
    total = len(results)
    print(f"\n{ok_n}/{total} correct ({100 * ok_n / total:.1f}%)  compile p95 {p95:.0f} ms  max {lat[-1]:.0f} ms")
    return 0 if ok_n / total >= 0.95 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
