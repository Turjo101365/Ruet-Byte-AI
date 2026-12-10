"""List the models each key can use, benchmark them on the Night 0 rules, optionally write *_MODELS to .env.

usage: python tools/check_models.py [--write]
"""
from __future__ import annotations

import asyncio
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import compiler, llm  # noqa: E402  (app/__init__ loads .env)

SKIP = re.compile(r"embed|audio|tts|whisper|transcri|image|dall-e|moderation|realtime|speech|search|"
                  r"guard|rerank|vision|imagen|veo|aqa|computer-use|live", re.I)
CASES = [(compiler.N0_R1, compiler.N0_ATO02_JSON), (compiler.N0_R2_ATO02, compiler.N0_ATO02_JSON),
         (compiler.N0_R2_ATO03, compiler.N0_ATO03_JSON)]
RUNS = 2
SHORTLIST = 6


def chat_models(p, raw):
    out = []
    for m in raw:
        if p == "gemini":
            if "generateContent" not in m.get("supportedGenerationMethods", []):
                continue
            mid, created = m["name"].removeprefix("models/"), 0
        else:
            mid = m.get("id")
            created = m.get("created") or m.get("created_at") or 0
        if mid and re.fullmatch(r"[\w.:/-]+", mid) and not SKIP.search(mid):
            out.append((str(created), mid))
    out.sort(reverse=True)  # newest first where the provider gives a date
    return [mid for _, mid in out]


async def bench(p, m):
    ok, ms = 0, []
    for _ in range(RUNS):
        for text, want in CASES:
            t0 = time.monotonic()
            try:
                got = await compiler.vote(text, p, m)
                ok += compiler.canon(got) == compiler.canon(compiler.normalize(want))
            except Exception:
                pass
            ms.append((time.monotonic() - t0) * 1000)
    ms.sort()
    return p, m, ok, statistics.median(ms), ms[min(len(ms) - 1, int(0.95 * len(ms)))]


async def main(write):
    provs = [p for p in llm.PROVIDERS if llm._key(p)]
    if not provs:
        print("No provider keys set. Fill .env from .env.example first.")
        return
    shortlist = {}
    for p in provs:
        try:
            ms = chat_models(p, await llm.list_models(p))
        except Exception as e:
            print(f"{p}: list-models failed: {type(e).__name__} {getattr(getattr(e, 'response', None), 'status_code', '')}")
            continue
        print(f"{p}: {len(ms)} chat models: {', '.join(ms)}")
        shortlist[p] = ms[:SHORTLIST]
    rows = await asyncio.gather(*(bench(p, m) for p, ms in shortlist.items() for m in ms))
    total = RUNS * len(CASES)
    print(f"\n{'provider':<11} {'model':<45} {'correct':>8} {'p50 ms':>8} {'p95 ms':>8}")
    for p, m, ok, p50, p95 in rows:
        print(f"{p:<11} {m:<45} {f'{ok}/{total}':>8} {p50:>8.0f} {p95:>8.0f}")
    lines = {}
    for p in shortlist:
        good = sorted((r for r in rows if r[0] == p and r[2] == total and r[4] < 4000), key=lambda r: r[4])
        if good:
            lines[f"{p.upper()}_MODELS"] = ",".join(r[1] for r in good)
    print("\nPaste into Render Environment:")
    for k, v in lines.items():
        print(f"{k}={v}")
    if write and lines:
        env = Path(".env")
        text = env.read_text(encoding="utf-8") if env.exists() else ""
        for k, v in lines.items():
            if re.search(rf"^{k}=.*$", text, re.M):
                text = re.sub(rf"^{k}=.*$", lambda _m: f"{k}={v}", text, flags=re.M)  # no backslash escapes
            else:
                text += f"\n{k}={v}\n"
        env.write_text(text, encoding="utf-8")
        print("written to .env")


if __name__ == "__main__":
    asyncio.run(main("--write" in sys.argv))
