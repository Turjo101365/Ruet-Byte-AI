"""Regression tests for the review findings (ECC python/security reviewers + gstack adversarial pass)."""
import asyncio
import json
import time

import pytest

from app import compiler, llm, main
from app.session import manager
from tests.test_core import CUST, Night, c  # noqa: F401

pytestmark = pytest.mark.asyncio

GOOD = {"when": {"fact": "event.amount", "op": "gte", "value": 5},
        "then": {"decision": "HOLD", "reason": "NONE", "freeze": False}, "stop": False}


def mock_llm(monkeypatch, delay=0.0, hang=False):
    state = {"calls": 0, "live": 0, "peak": 0}

    async def complete(p, m, system, user):
        state["calls"] += 1
        state["live"] += 1
        state["peak"] = max(state["peak"], state["live"])
        try:
            await asyncio.sleep(1000 if hang else delay)
            return compiler.canon(GOOD)
        finally:
            state["live"] -= 1
    monkeypatch.setattr(llm, "complete", complete)
    monkeypatch.setattr(llm, "voters", lambda n: [("mock", f"m{i}") for i in range(n)])
    return state


def rules_update(n, seq, minute, text):
    return n.ev("RULES_UPDATE", minute, seq=seq, rules={
        "version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [{"id": "R-1", "priority": 1, "enabled": True, "text": text}]})


async def test_lone_surrogate_is_processed_not_lost(c):
    n = Night(c)
    await n.start()
    e = n.transfer(1, 100, memo="\ud800")
    raw = json.dumps(e).encode()  # ensure_ascii -> the escape "\ud800" on the wire
    r1 = await c.post("/decide", content=raw)
    r2 = await c.post("/decide", content=raw)
    assert r1.status_code == 200 and r1.json()["balance_after"] == 100000 - 100
    assert (r2.status_code, r2.json()) == (r1.status_code, r1.json())


async def test_reply_matches_stored_response_after_gap_and_slow_compile(c, monkeypatch):
    mock_llm(monkeypatch, hang=True)
    n = Night(c)
    await n.start()
    # seq 2 is dropped; seq 3 recompiles with a hanging LLM; seq 4 waits behind both
    upd = rules_update(n, 3, 1, f"never-seen {n.sid}")
    tr = n.transfer(2, 100, seq=4)
    t0 = time.monotonic()
    (s3, b3), (s4, b4) = await asyncio.gather(n.post(upd), n.post(tr))
    assert time.monotonic() - t0 < 8
    assert await n.post(tr) == (s4, b4), "a duplicate must return exactly what the client got"
    assert await n.post(upd) == (s3, b3)
    assert b4["balance_after"] == 100000 - 100


async def test_one_sessions_compile_does_not_stall_other_gaps(c, monkeypatch):
    mock_llm(monkeypatch, hang=True)
    a, b = Night(c), Night(c)
    await a.start()
    await b.start()
    ta = asyncio.create_task(a.post(rules_update(a, 3, 1, f"slow {a.sid}")))  # a: seq 2 dropped
    await asyncio.sleep(0.2)
    t0 = time.monotonic()
    await b.post(b.ev("LOGIN", 1, seq=3, customer=CUST, device_id="D", geo="Dhaka", success=True))  # b: seq 2 dropped
    assert time.monotonic() - t0 < 3.0, "b's gap release waited on a's compile"
    await ta


async def test_one_ruleset_cannot_take_every_llm_slot(monkeypatch):
    st = mock_llm(monkeypatch, delay=0.05)
    rs = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
          "rules": [{"id": f"R{i}", "priority": i, "enabled": True, "text": f"starve {i} {time.time()}"}
                    for i in range(20)]}
    await compiler.compile_ruleset(rs)
    assert st["peak"] <= getattr(compiler, "PER_RULESET_CALLS", 6)


async def test_same_text_compiled_once_when_concurrent(monkeypatch):
    st = mock_llm(monkeypatch, delay=0.2)
    text = f"dedupe {time.time()}"
    d = time.monotonic() + 5
    r1, r2 = await asyncio.gather(compiler.compile_text(text, d), compiler.compile_text(text, d))
    assert r1 == r2 and st["calls"] <= compiler.VOTES


async def test_single_fast_vote_does_not_wait_out_deadline(monkeypatch):
    async def complete(p, m, system, user):
        await asyncio.sleep(0.05 if m == "m0" else 1000)
        return compiler.canon(GOOD)
    monkeypatch.setattr(llm, "complete", complete)
    monkeypatch.setattr(llm, "voters", lambda n: [("mock", f"m{i}") for i in range(n)])
    t0 = time.monotonic()
    await compiler.compile_text(f"lonely {time.time()}", time.monotonic() + 6.5)
    assert time.monotonic() - t0 < 3.5


def test_voters_half_open_when_every_breaker_is_open(monkeypatch):
    for p in llm.PROVIDERS:
        monkeypatch.delenv(llm.PROVIDERS[p][0], raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.setenv("NVIDIA_MODELS", "a,b")
    monkeypatch.setattr(llm, "_open_until", {("nvidia", "a"): time.monotonic() + 60,
                                             ("nvidia", "b"): time.monotonic() + 60})
    assert llm.voters(3), "all breakers open must not mean 'no provider configured'"


async def test_hanging_call_counts_against_breaker(monkeypatch):
    async def hang(*a):
        await asyncio.sleep(1000)
    monkeypatch.setattr(llm, "_call", hang)
    monkeypatch.setenv("LLM_TIMEOUT_S", "0.05")
    monkeypatch.setattr(llm, "_fails", {})
    monkeypatch.setattr(llm, "_open_until", {})
    for _ in range(3):
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(llm.complete("nvidia", "h", "s", "u"), 2)
    assert not llm.available("nvidia", "h")


async def test_selftest_leaves_no_sessions_behind():
    before = set(manager.sessions)
    await main.selftest(main.app)
    assert set(manager.sessions) == before
