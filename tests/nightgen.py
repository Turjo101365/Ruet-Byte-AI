"""Shared helpers for load_test.py and fuzz.py: build synthetic events (Night 0 rule texts, so no LLM)."""
import json
import random
import time
import uuid
from datetime import datetime, timedelta

from app.compiler import N0_R2_ATO02, N0_R2_ATO03

T0 = datetime.fromisoformat("2026-12-10T22:30:00+06:00")
CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "avg_monthly_out": 30000,
        "home_geo": "Rajshahi", "account_age_days": 900, "last_active_days": 1}


def ts(sec):
    return (T0 + timedelta(seconds=sec)).isoformat()


def start(sid, balance):
    rules = [{"id": "R-ATO-02", "priority": 10, "enabled": True, "text": N0_R2_ATO02},
             {"id": "R-ATO-03", "priority": 20, "enabled": True, "text": N0_R2_ATO03}]
    return {"session_id": sid, "seq": 1, "type": "SESSION_START", "ts": ts(0), "received_at": ts(0),
            "config": {"night_start": ts(0), "night_end": ts(19800), "hold_capacity_per_hour": 5,
                       "gap_timeout_ms": 1500,
                       "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": balance}],
                       "rules": {"version": "R-2", "default": {"decision": "APPROVE", "reason": "NONE"},
                                 "rules": rules}}}


def event(sid, seq, rng):
    base = {"session_id": sid, "seq": seq, "ts": ts(seq * 30), "received_at": ts(seq * 30), "customer": CUST}
    kind = rng.choice(["TRANSFER", "TRANSFER", "MFS_CASHOUT", "SALARY_CREDIT", "LOGIN", "SIM_SWAP"])
    amt = rng.choice([100, 2000, 9000, 30000, 60000])
    if kind == "TRANSFER":
        return dict(base, type=kind, account_id="A-1", amount=amt, rail="NPSB", device_id="D-1", geo="Dhaka",
                    counterparty={"account_id": f"X-{rng.randint(1, 3)}", "bank": "B", "name": "N",
                                  "first_seen": rng.choice([None, "2026-01-01"])}, memo=None)
    if kind == "MFS_CASHOUT":
        return dict(base, type=kind, account_id="A-1", amount=amt, agent_id="AG-1", geo="Dhaka")
    if kind == "SALARY_CREDIT":
        return dict(base, type=kind, account_id="A-1", amount=amt, source="EMPLOYER")
    if kind == "LOGIN":
        return dict(base, type=kind, device_id="D-1", geo="Dhaka", success=rng.random() < 0.5)
    return dict(base, type="SIM_SWAP")


async def post(client, ev):
    t0 = time.monotonic()
    r = await client.post("/decide", content=json.dumps(ev).encode())
    dt = time.monotonic() - t0
    assert dt < 8, f"seq {ev.get('seq')} took {dt:.2f}s"
    return r.status_code, r.json()


def new_sid(tag):
    return f"{tag}-{uuid.uuid4().hex[:8]}"
