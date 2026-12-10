"""Trap tests for the hardening layer (the core traps are in test_core.py)."""
import json

import pytest

from app import main, pipeline
from tests.test_core import CUST, Night, R, c  # noqa: F401  (c is the shared client fixture)

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("body", [b"", b"null", b"42", b'"s"', b"[]", b"{", b"\xff\xfe"])
async def test_malformed_json_variants(c, body):
    r = await c.post("/decide", content=body)
    assert (r.status_code, r.json()) == (400, {"error": "MALFORMED_JSON"})


async def test_body_cap(c):
    r = await c.post("/decide", content=json.dumps({"pad": "a" * (256 * 1024)}).encode())
    assert (r.status_code, r.json()) == (400, {"error": "MALFORMED_JSON"})


async def test_crash_money_falls_back_to_approve_with_balance(c, monkeypatch):
    n = Night(c)
    await n.start()

    def boom(*a):
        raise RuntimeError("bug")
    monkeypatch.setattr(pipeline, "money_out", boom)
    st, b = await n.post(n.transfer(1, 100))
    assert st == 200 and b["decision"] == "APPROVE" and b["balance_after"] == 100000
    monkeypatch.setattr(pipeline, "verdict", boom)
    assert await n.post(n.ev("ANALYST_VERDICT", 2, ref_seq=2, verdict="FRAUD")) == (200, pipeline.ack()[1])


async def test_explanation_shows_matched_leaves(c):
    rule = R("R-X", "t-expl", {"all": [{"fact": "event.amount", "op": "gte", "value": 10},
                                       {"fact": "f.out_count_10m", "op": "lte", "value": 5}]}, "HOLD")
    n = Night(c, rules=[rule])
    await n.start()
    st, b = await n.post(n.transfer(1, 50))
    assert b["explanation"] == ("HOLD by R-X (ACCOUNT_TAKEOVER): event.amount=50 gte 10, "
                                "f.out_count_10m=0 lte 5")


async def test_demo_gated_and_lists(c, monkeypatch):
    n = Night(c)
    await n.start()
    monkeypatch.setattr(main, "DEMO", False)
    assert (await c.get(f"/demo/sessions/{n.sid}")).status_code == 404
    assert (await c.get("/demo/sessions")).status_code == 404
    monkeypatch.setattr(main, "DEMO", True)
    r = await c.get("/demo/sessions")
    assert r.headers["access-control-allow-origin"] == "*"
    assert any(s["session_id"] == n.sid for s in r.json())
    assert "access-control-allow-origin" not in (await c.post("/decide", content=b"{")).headers


async def test_verdict_on_unknown_ref_is_noop(c):
    n = Night(c)
    await n.start()
    assert await n.post(n.ev("ANALYST_VERDICT", 1, ref_seq=999, verdict="FRAUD")) == (200, pipeline.ack()[1])
    st, b = await n.post(n.transfer(2, 10))
    assert b["balance_after"] == 100000 - 10
