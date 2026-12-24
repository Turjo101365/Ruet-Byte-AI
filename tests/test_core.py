import asyncio
import json
import uuid

import httpx
import pytest

from app import compiler
from app.main import app
from app.session import manager

pytestmark = pytest.mark.asyncio

CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "avg_monthly_out": 30000,
        "home_geo": "Rajshahi", "account_age_days": 100, "last_active_days": 1}
CUST2 = dict(CUST, id="C-2")


def R(rid, text, when, decision, reason="ACCOUNT_TAKEOVER", freeze=False, stop=False, prio=10, enabled=True):
    compiler.seed(text, {"when": when, "then": {"decision": decision, "reason": reason, "freeze": freeze},
                         "stop": stop})
    return {"id": rid, "priority": prio, "enabled": enabled, "text": text}


def ts(m, s=0):
    from datetime import datetime, timedelta
    d = datetime.fromisoformat("2026-12-10T22:00:00+06:00") + timedelta(minutes=m, seconds=s)
    return d.isoformat()


class Night:
    def __init__(self, c, rules=None, balances=None, cap=5):
        self.c = c
        self.sid = "T-" + uuid.uuid4().hex[:8]
        self.seq = 0
        self.rules = rules or []
        self.balances = balances or {"A-1": 100000, "A-2": 50000}
        self.cap = cap

    def ev(self, typ, minute, seq=None, **kw):
        if seq is None:
            self.seq += 1
            seq = self.seq
        e = {"session_id": self.sid, "seq": seq, "type": typ, "ts": ts(minute), "received_at": ts(minute)}
        e.update(kw)
        return e

    async def post(self, e):
        r = await self.c.post("/decide", content=json.dumps(e).encode())
        return r.status_code, r.json()

    async def start(self):
        e = self.ev("SESSION_START", 0, config={
            "night_start": ts(0), "night_end": ts(300), "hold_capacity_per_hour": self.cap,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": a, "customer_id": "C-" + a[2:], "balance": b} for a, b in self.balances.items()],
            "rules": {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": self.rules}})
        return await self.post(e)

    def transfer(self, minute, amount, acc="A-1", cust=CUST, cp="X-1", rail="NPSB", first_seen=None, seq=None, **kw):
        return self.ev("TRANSFER", minute, seq=seq, customer=cust, account_id=acc, amount=amount, rail=rail,
                       device_id="D-1", geo="Dhaka",
                       counterparty={"account_id": cp, "bank": "B", "name": "N", "first_seen": first_seen}, **kw)


@pytest.fixture
async def c():
    manager.start_watcher()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as cl:
        yield cl


# ------------------------------------------------------------ validation
async def test_validation_codes(c):
    n = Night(c)
    assert (await n.start())[0] == 200
    r = await c.post("/decide", content=b"{bad")
    assert r.status_code == 400 and r.json() == {"error": "MALFORMED_JSON"}
    r = await c.post("/decide", content=b"[1,2]")
    assert r.json() == {"error": "MALFORMED_JSON"}
    e = n.transfer(1, 100, seq=2); del e["amount"]
    assert await n.post(e) == (400, {"error": "MISSING_FIELD"})
    e = n.transfer(1, 100, seq=2); e["counterparty"].pop("first_seen")
    assert await n.post(e) == (400, {"error": "MISSING_FIELD"})
    e = n.transfer(1, 100, seq=2); e["memo"] = None
    assert (await n.post(e))[0] == 200
    e = n.transfer(1, True, seq=3)
    assert await n.post(e) == (400, {"error": "INVALID_FIELD"})
    e = n.transfer(1, 0, seq=3)
    assert await n.post(e) == (400, {"error": "INVALID_FIELD"})
    e = n.transfer(1, 10, seq=3, rail="SWIFT")
    assert await n.post(e) == (400, {"error": "INVALID_FIELD"})
    e = n.transfer(1, 10, seq=3); e["ts"] = "2026-12-10T22:01:00Z"
    assert await n.post(e) == (400, {"error": "INVALID_FIELD"})
    e = n.ev("FOO", 1, seq=3)
    assert await n.post(e) == (400, {"error": "UNKNOWN_TYPE"})
    e = n.transfer(1, 10, seq=3); e["session_id"] = "nope-" + n.sid
    assert await n.post(e) == (400, {"error": "UNKNOWN_SESSION"})
    e = n.transfer(1, 10, seq=3, acc="A-9")
    assert await n.post(e) == (400, {"error": "UNKNOWN_ACCOUNT"})
    e = n.transfer(1, 10, seq=3, rail="INTERNAL", cp="X-1")
    assert await n.post(e) == (400, {"error": "UNKNOWN_ACCOUNT"})
    # a 400 does not take the turn: seq 3 still processable
    assert (await n.post(n.transfer(1, 10, seq=3)))[0] == 200


# ------------------------------------------------------------ duplicates / ordering
async def test_duplicates_and_mismatch(c):
    rule = R("R-A", "t-dup-1 hold big", {"fact": "event.amount", "op": "gte", "value": 1000}, "HOLD")
    n = Night(c, rules=[rule])
    await n.start()
    e = n.transfer(1, 5000)
    st, b1 = await n.post(e)
    assert b1["decision"] == "HOLD"
    # rules change, duplicate still returns stored response
    await n.post(n.ev("RULES_UPDATE", 2, rules={"version": "R-2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}))
    e2 = dict(e, received_at=ts(5))
    assert await n.post(e2) == (200, b1)
    e3 = dict(e, amount=7)
    assert await n.post(e3) == (409, {"error": "PAYLOAD_MISMATCH"})


async def test_out_of_order_and_gap(c):
    n = Night(c)
    await n.start()
    e2 = n.ev("LOGIN", 1, customer=CUST, device_id="D", geo="Dhaka", success=False)
    e3 = n.ev("LOGIN", 2, customer=CUST, device_id="D", geo="Dhaka", success=False)
    e4 = n.ev("LOGIN", 3, customer=CUST, device_id="D", geo="Dhaka", success=False)
    t4 = asyncio.create_task(n.post(e4))
    t3 = asyncio.create_task(n.post(e3))
    await asyncio.sleep(0.1)
    await n.post(e2)
    assert (await t3)[0] == 200 and (await t4)[0] == 200
    # drop seq 5, send 6: given up after ~1.5 s
    e5 = n.ev("SIM_SWAP", 4, customer=CUST)
    e6 = n.ev("SIM_SWAP", 5, customer=CUST)
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    assert (await n.post(e6))[0] == 200
    assert 1.4 <= loop.time() - t0 < 4
    assert await n.post(e5) == (409, {"error": "STALE_SEQ"})


# ------------------------------------------------------------ concurrency / isolation
async def test_concurrent_no_overspend(c):
    n = Night(c, balances={"A-1": 10000})
    await n.start()
    evs = [n.transfer(1, 1000) for _ in range(30)]
    res = await asyncio.gather(*(n.post(e) for e in evs))
    approved = sum(1 for st, b in res if b["decision"] == "APPROVE")
    assert approved == 10
    assert all(b["reason_codes"] == ["INSUFFICIENT_FUNDS"] for st, b in res if b["decision"] == "DECLINE")
    assert manager.sessions[n.sid].avail["A-1"] == 0


async def test_isolation(c):
    a, b = Night(c), Night(c)
    await a.start(); await b.start()
    await asyncio.gather(a.post(a.transfer(1, 40000)), b.post(b.transfer(1, 1000)))
    assert manager.sessions[a.sid].avail["A-1"] == 60000
    assert manager.sessions[b.sid].avail["A-1"] == 99000


# ------------------------------------------------------------ holds / verdicts / freeze
async def test_hold_fraud_legit_and_payee(c):
    rule = R("R-H", "t-hold-all", {"fact": "event.amount", "op": "gte", "value": 1}, "HOLD", "MULE_ACTIVITY")
    chk = R("R-C", "t-check-fraud-payee", {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": True},
            "APPROVE", "NONE", prio=20)
    n = Night(c, rules=[rule, chk])
    await n.start()
    st, b = await n.post(n.transfer(1, 1000))                          # seq 2
    assert b["decision"] == "HOLD" and b["balance_after"] == 99000
    assert b["facts"] == {"counterparty.confirmed_fraud": False}
    await n.post(n.ev("ANALYST_VERDICT", 2, ref_seq=2, verdict="FRAUD"))   # seq 3
    assert manager.sessions[n.sid].avail["A-1"] == 100000
    await n.post(n.ev("ANALYST_VERDICT", 3, ref_seq=2, verdict="FRAUD"))   # repeat: nothing
    assert manager.sessions[n.sid].avail["A-1"] == 100000
    st, b = await n.post(n.transfer(4, 500, rail="INTERNAL", cp="A-2"))   # seq 5
    assert b["facts"]["counterparty.confirmed_fraud"] is False
    await n.post(n.ev("ANALYST_VERDICT", 5, ref_seq=5, verdict="LEGIT"))
    s = manager.sessions[n.sid]
    assert s.avail["A-1"] == 99500 and s.avail["A-2"] == 50500
    st, b = await n.post(n.transfer(6, 10))
    assert b["facts"]["counterparty.confirmed_fraud"] is True
    assert b["matched_rules"] == ["R-H", "R-C"] and b["decision"] == "HOLD"


async def test_freeze(c):
    rule = R("R-F", "t-freeze-big", {"fact": "event.amount", "op": "gte", "value": 5000}, "DECLINE",
             freeze=True, stop=True)
    n = Night(c, rules=[rule])
    await n.start()
    st, b = await n.post(n.transfer(1, 6000))
    assert b["actions"] == [{"type": "FREEZE", "account_id": "A-1"}] and b["balance_after"] == 100000
    st, b = await n.post(n.transfer(2, 10))
    assert b["reason_codes"] == ["ACCOUNT_FROZEN"] and b["matched_rules"] == []
    st, b = await n.post(n.ev("SALARY_CREDIT", 3, customer=CUST, account_id="A-1", amount=500, source="X"))
    assert b["decision"] == "APPROVE" and b["balance_after"] == 100500 and "facts" not in b


async def test_hold_capacity(c):
    rule = R("R-H2", "t-hold-cap", {"fact": "event.amount", "op": "gte", "value": 1}, "HOLD")
    n = Night(c, rules=[rule], cap=1)
    await n.start()
    st, b = await n.post(n.transfer(1, 10))
    assert b["decision"] == "HOLD"
    st, b = await n.post(n.transfer(2, 10))
    assert b["decision"] == "APPROVE" and b["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"] and b["matched_rules"] == ["R-H2"]
    st, b = await n.post(n.transfer(61, 10))   # next Dhaka hour
    assert b["decision"] == "HOLD"


async def test_facts_stop_disabled_missing(c):
    r1 = R("R-1", "t-f-1", {"fact": "event.amount", "op": "gte", "value": 1}, "HOLD", stop=True, prio=1)
    r2 = R("R-2", "t-f-2", {"fact": "f.out_count_10m", "op": "gte", "value": 1}, "DECLINE", prio=2)
    r3 = R("R-3", "t-f-3", {"fact": "f.tr_max_60m", "op": "gte", "value": 1}, "DECLINE", prio=3, enabled=False)
    r4 = R("R-4", "t-f-4", {"fact": "undefined.risk", "op": "gte", "value": 1}, "DECLINE", prio=4)
    r5 = R("R-5", "t-f-5", {"fact": "f.mins_since_sim_swap", "op": "is_missing", "value": None}, "DECLINE", prio=5)
    n = Night(c, rules=[r1, r2, r3, r4, r5])
    await n.start()
    st, b = await n.post(n.transfer(1, 10))
    assert b["matched_rules"] == ["R-1"]
    assert b["facts"] == {"f.out_count_10m": 0, "f.mins_since_sim_swap": None}


async def test_operators():
    from app.features import MISSING, apply_op, eval_cond
    assert apply_op("eq", True, 1) is False
    assert apply_op("neq", MISSING, 1) is False
    assert eval_cond({"not": {"fact": "x", "op": "neq", "value": 1}}, lambda n: MISSING) is True
    assert apply_op("not_in", MISSING, [1]) is False
    assert apply_op("contains_any", "Invest BONUS", ["bonus"]) is True
    assert apply_op("contains_any", "abc", [""]) is True
    assert apply_op("contains_any", "abc", []) is False
    assert apply_op("in", 1, ["1"]) is False
    assert apply_op("gt", True, 0) is False
    assert eval_cond({"all": []}, lambda n: MISSING) is True
    assert eval_cond({"any": []}, lambda n: MISSING) is False


async def test_combination_reasons(c):
    r1 = R("R-a", "t-c-1", {"fact": "event.amount", "op": "gte", "value": 1}, "HOLD", "MULE_ACTIVITY", prio=1)
    r2 = R("R-b", "t-c-2", {"fact": "event.amount", "op": "gte", "value": 1}, "APPROVE", "NONE", prio=2)
    r3 = R("R-c", "t-c-3", {"fact": "event.amount", "op": "gte", "value": 1}, "DECLINE", "CARD_TESTING", prio=2)
    n = Night(c, rules=[r1, r3, r2])
    await n.start()
    st, b = await n.post(n.transfer(1, 10))
    assert b["matched_rules"] == ["R-a", "R-b", "R-c"]
    assert b["decision"] == "DECLINE" and b["reason_codes"] == ["MULE_ACTIVITY", "CARD_TESTING"]
    assert b["actions"] == []


async def test_422_stored(c, monkeypatch):
    n = Night(c)
    await n.start()
    e = n.ev("RULES_UPDATE", 1, rules={"version": "x", "default": {"decision": "APPROVE", "reason": "NONE"},
                                      "rules": [{"id": "Z", "priority": 1, "enabled": True, "text": "never-seen-text " + n.sid}]})
    monkeypatch.setattr(__import__("app.llm").llm, "voters", lambda n: [])  # no provider available
    assert await n.post(e) == (422, {"error": "COMPILATION_FAILED"})
    assert await n.post(e) == (422, {"error": "COMPILATION_FAILED"})


async def test_demo_endpoint_is_off_by_default(c, monkeypatch):
    monkeypatch.setattr("app.main.DEMO", False)
    n = Night(c)
    await n.start()
    assert (await c.get("/demo/sessions")).status_code == 404
    assert (await c.get(f"/demo/sessions/{n.sid}")).status_code == 404


async def test_demo_endpoint(c, monkeypatch):
    monkeypatch.setattr("app.main.DEMO", True)
    n = Night(c)
    await n.start()
    await n.post(n.transfer(1, 100))
    r = await c.get(f"/demo/sessions/{n.sid}", headers={"Origin": "https://demo.example"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "*"
    pre = await c.options("/decide", headers={"Origin": "https://demo.example", "Access-Control-Request-Method": "POST",
                                             "Access-Control-Request-Headers": "content-type"})
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == "*"
    d = r.json()
    assert d["balances"]["A-1"] == 99900 and d["history"][-1]["decision"] == "APPROVE"
    assert (await c.get("/demo/sessions/nope")).status_code == 404
    big = b'{"a":"' + b"x" * (300 * 1024) + b'"}'
    r = await c.post("/decide", content=big)
    assert r.json() == {"error": "MALFORMED_JSON"}


@pytest.mark.skipif(not __import__("app.llm").llm.enabled(),
                    reason="needs an LLM key")
async def test_llm_night0_compiles_exactly():
    import time as _t
    for text, want in ((compiler.N0_R1, compiler.N0_ATO02_JSON), (compiler.N0_R2_ATO02, compiler.N0_ATO02_JSON),
                       (compiler.N0_R2_ATO03, compiler.N0_ATO03_JSON)):
        compiler._cache.pop(compiler._key(text), None)
        got = await compiler.compile_text(text, _t.monotonic() + 6.5)
        assert compiler.canon(got) == compiler.canon(compiler.normalize(want))
