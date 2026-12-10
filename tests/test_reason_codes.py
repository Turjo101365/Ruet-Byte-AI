# Organiser clarification: "When there are multiple reason codes including NONE, there is no need to include NONE."
# Real events through the pipeline: reasons of all matched rules, in order, de-duplicated, NONE dropped.
import pytest

from tests.test_core import Night, R, c  # noqa: F401  (c is the shared client fixture)

pytestmark = pytest.mark.asyncio
ALWAYS = {"fact": "event.amount", "op": "gte", "value": 0}


def rules(spec):
    # spec: list of (decision, reason); every rule always matches, evaluated in list order.
    return [R(f"R-{i}", f"reason-codes rule {i} {d} {rc}", ALWAYS, d, reason=rc, prio=10 + i)
            for i, (d, rc) in enumerate(spec)]


@pytest.mark.parametrize("spec,want", [
    ([("HOLD", "ACCOUNT_TAKEOVER"), ("APPROVE", "NONE")], ["ACCOUNT_TAKEOVER"]),
    ([("APPROVE", "NONE"), ("HOLD", "MULE_ACTIVITY"), ("HOLD", "ACCOUNT_TAKEOVER")], ["MULE_ACTIVITY", "ACCOUNT_TAKEOVER"]),
    ([("HOLD", "MULE_ACTIVITY"), ("HOLD", "MULE_ACTIVITY")], ["MULE_ACTIVITY"]),
    ([("APPROVE", "NONE"), ("APPROVE", "NONE")], ["NONE"]),
])
async def test_matched_reasons(c, spec, want):  # noqa: F811
    n = Night(c, rules=rules(spec))
    assert (await n.start())[0] == 200
    st, b = await n.post(n.transfer(1, 100))
    assert st == 200 and b["reason_codes"] == want
    assert b["matched_rules"] == [f"R-{i}" for i in range(len(spec))]


@pytest.mark.parametrize("default_reason", ["NONE", "CARD_TESTING"])
async def test_no_match_uses_default(c, default_reason):  # noqa: F811
    never = R("R-X", "reason-codes never rule", {"fact": "event.amount", "op": "lt", "value": 0}, "DECLINE")
    n = Night(c, rules=[never])
    start = n.ev("SESSION_START", 0, config={
        "night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T03:00:00+06:00",
        "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
        "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000}],
        "rules": {"version": "R-1", "default": {"decision": "APPROVE", "reason": default_reason}, "rules": [never]}})
    assert (await n.post(start))[0] == 200
    st, b = await n.post(n.transfer(1, 100))
    assert st == 200 and b["reason_codes"] == [default_reason] and b["matched_rules"] == []


async def test_hold_capacity_replaces_reasons(c):  # noqa: F811
    n = Night(c, rules=rules([("HOLD", "ACCOUNT_TAKEOVER"), ("HOLD", "MULE_ACTIVITY")]), cap=1)
    assert (await n.start())[0] == 200
    _, first = await n.post(n.transfer(1, 100))
    assert first["decision"] == "HOLD"
    _, b = await n.post(n.transfer(2, 100))
    assert b["decision"] == "APPROVE" and b["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert b["matched_rules"] == ["R-0", "R-1"]
