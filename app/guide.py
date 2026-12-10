"""Watchman guide: answers visitor questions about Night Watch with a free model.

Only the visitor's question is sent, with fixed facts as context; never events, memos or session data.
Calls llm._call directly, outside the compile semaphore and breakers, and one at a time, so it can
never slow or block rule compilation for /decide.
"""
from __future__ import annotations

import asyncio
import logging
import time

from . import llm

log = logging.getLogger("nightwatch.guide")
MAX_Q = 400
TIMEOUT_S = 6.0
MIN_GAP_S = 2.0  # global spacing between model calls
_lock = asyncio.Lock()
_last = 0.0

SYSTEM = """You are Watchman, the guide on the Night Watch demo site. Answer in 2 to 4 plain sentences, no markdown.
Only talk about Night Watch using the facts below. If asked anything else, or something the facts do not cover,
say you only know about Night Watch. Never invent numbers, users or features.

Facts:
- Night Watch is a real-time fraud rule engine built for Byte City Bank at the RUET CSE Fest 2K27 AI hackathon.
- The risk desk writes fraud rules in plain English. Night Watch compiles each rule once into exact JSON conditions.
- Only rule texts go to language models, never event data. Free models vote (NVIDIA nemotron and inkling,
  XPL gpt-6-luna); two identical answers win; every vote is checked for known fact names and valid shape;
  agreed rules are cached by text.
- Events arrive late, doubled and shuffled. A per-session reorder buffer keyed by seq puts them back in order.
  A duplicate gets its stored answer again; the same seq with a different payload gets 409.
- Every POST /decide returns decision, reason_codes, matched_rules, actions, balance_after and facts.
  Decisions are made by plain deterministic code in a 7-step money pipeline, not by a model.
- One FastAPI service, one worker, all state in memory. Answers within 8 seconds, never a 500.
- Locally the test suite passes and the official Night 0 replay matches 7 of 7 deliveries.
- The dashboard has Live replay (real backend, fresh session) and Recorded mode, plus an Inspector.
"""


class Unavailable(Exception):
    pass


async def answer(question: str) -> str:
    global _last
    if _lock.locked():
        raise Unavailable("busy")
    async with _lock:
        wait = MIN_GAP_S - (time.monotonic() - _last)
        if wait > 0:
            await asyncio.sleep(wait)
        _last = time.monotonic()
        for p, m in llm.voters(2):
            try:
                out = await asyncio.wait_for(llm._call(p, m, SYSTEM, question), TIMEOUT_S)
                out = (out or "").strip()
                if out:
                    return out[:1200]
            except asyncio.CancelledError:
                raise
            except Exception as e:  # try the next model; never surface details
                log.warning("guide %s %s failed: %s", p, m, type(e).__name__)
        raise Unavailable("no model answered")
