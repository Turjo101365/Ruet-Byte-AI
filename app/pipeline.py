"""Event processing: money pipeline (Problem Statement §10), verdicts, rulesets."""
from __future__ import annotations

import logging
import os

from . import compiler
from .features import (IN_TYPES, MISSING, OUT_TYPES, collect_facts, epoch, eval_cond,
                       fact_value, parse_ts)

log = logging.getLogger("nightwatch.pipeline")

SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}
REASON_MODE = os.getenv("REASON_MODE", "all")  # all | final

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def ack():
    return 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def fallback(sess, ev) -> tuple[int, dict]:
    """Safety net when processing failed or timed out: ACK, or APPROVE with the current balance."""
    if not isinstance(ev, dict) or ev.get("type") not in IN_TYPES + OUT_TYPES:
        return ack()
    bal = sess.avail.get(ev.get("account_id")) if sess is not None else None
    return 200, {"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
                 "balance_after": bal, "explanation": "APPROVE (fallback)."}


def _leaves(cond, out):
    if isinstance(cond, dict):
        for k in ("all", "any"):
            for c in cond.get(k) or []:
                _leaves(c, out)
        if "not" in cond:
            _leaves(cond["not"], out)
        if "fact" in cond:
            out.append(cond)
    return out


def hour_bucket(ts: str) -> str:
    d = parse_ts(ts)  # always +06:00 => Dhaka clock
    return d.strftime("%Y-%m-%dT%H")


async def install_ruleset(sess, ruleset) -> bool:
    """Compile and install. Returns False on compilation failure (state unchanged)."""
    try:
        compiled = await compiler.compile_ruleset(ruleset, getattr(sess, "deadline", None))
    except compiler.CompileFailed:
        return False
    except Exception:
        log.exception("compile crashed")
        return False
    sess.rules = sorted(compiled, key=lambda r: (r["priority"], r["id"]))
    sess.default = dict(ruleset["default"])
    sess.version = ruleset.get("version")
    return True


async def process(sess, ev) -> tuple[int, dict]:
    typ = ev["type"]
    if typ == "SESSION_START":
        ok = await install_ruleset(sess, ev["config"]["rules"])
        return (200, ACK_copy()) if ok else (422, {"error": "COMPILATION_FAILED"})
    if typ == "RULES_UPDATE":
        ok = await install_ruleset(sess, ev["rules"])
        return (200, ACK_copy()) if ok else (422, {"error": "COMPILATION_FAILED"})
    if typ == "ANALYST_VERDICT":
        verdict(sess, ev)
        return ack()
    if typ in IN_TYPES:
        return money_in(sess, ev)
    if typ in OUT_TYPES:
        return money_out(sess, ev)
    return ack()


def ACK_copy():
    return ack()[1]


def money_in(sess, ev):
    acc = ev["account_id"]
    sess.avail[acc] = sess.avail.get(acc, 0) + ev["amount"]
    return 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
        "balance_after": sess.avail[acc],
        "explanation": f"APPROVE: {ev['type']} of {ev['amount']} credited to {acc}.",
    }


def _sys_decline(sess, acc, code, why):
    return 200, {
        "decision": "DECLINE", "reason_codes": [code], "matched_rules": [], "actions": [],
        "balance_after": sess.avail[acc], "explanation": f"DECLINE ({code}): {why}.",
    }


def money_out(sess, ev):
    acc = ev["account_id"]
    amt = ev["amount"]
    if acc in sess.frozen:
        return _sys_decline(sess, acc, "ACCOUNT_FROZEN", f"account {acc} is frozen")
    if sess.avail[acc] < amt:
        return _sys_decline(sess, acc, "INSUFFICIENT_FUNDS",
                            f"available {sess.avail[acc]} < amount {amt}")

    # ---- step 4: rule engine
    t = epoch(ev["ts"])
    cache = {}

    def getf(name):
        if name not in cache:
            try:
                cache[name] = fact_value(name, ev, t, sess.history, sess)
            except Exception:
                log.exception("fact %s failed", name)
                cache[name] = MISSING
        return cache[name]

    rules = sess.rules or []
    matched = []
    for r in rules:
        if not r.get("enabled", True):
            continue
        if eval_cond(r["when"], getf):
            matched.append(r)
            if r.get("stop"):
                break
    facts = collect_facts(rules, getf)

    if not matched:
        decision = sess.default["decision"]
        reasons = [sess.default["reason"]]
    else:
        decision = max((r["then"]["decision"] for r in matched), key=lambda d: SEVERITY[d])
        src = matched if REASON_MODE == "all" else [r for r in matched if r["then"]["decision"] == decision]
        reasons = []
        for r in src:
            rc = r["then"]["reason"]
            if rc != "NONE" and rc not in reasons:
                reasons.append(rc)
        if not reasons:
            reasons = ["NONE"]
    matched_ids = [r["id"] for r in matched]

    # ---- step 5: hold capacity
    bucket = hour_bucket(ev["ts"])
    cap_note = ""
    if decision == "HOLD":
        if sess.hold_used.get(bucket, 0) >= sess.config["hold_capacity_per_hour"]:
            decision = "APPROVE"
            reasons = ["HOLD_CAPACITY_EXCEEDED"]
            cap_note = " (hold capacity for this hour used up)"
        else:
            sess.hold_used[bucket] = sess.hold_used.get(bucket, 0) + 1

    # ---- step 6: freeze
    actions = []
    if decision == "DECLINE" and any(r["then"]["decision"] == "DECLINE" and r["then"].get("freeze")
                                     for r in matched):
        actions = [{"type": "FREEZE", "account_id": acc}]
        sess.frozen.add(acc)

    # ---- step 7: apply
    internal_cp = None
    if ev["type"] == "TRANSFER" and ev.get("rail") == "INTERNAL":
        internal_cp = ev["counterparty"]["account_id"]
    if decision == "APPROVE":
        sess.avail[acc] -= amt
        if internal_cp is not None:
            sess.avail[internal_cp] = sess.avail.get(internal_cp, 0) + amt
    elif decision == "HOLD":
        sess.avail[acc] -= amt
        sess.holds[ev["seq"]] = {"account": acc, "amount": amt, "cp": internal_cp, "open": True}

    by = ", ".join(matched_ids) if matched_ids else f"default ({sess.default['decision']})"
    seen, parts = set(), []
    for r in matched:
        for lf in _leaves(r["when"], []):
            v = getf(lf["fact"])
            key = (lf["fact"], lf["op"], _fmt(lf["value"]))
            if key not in seen:
                seen.add(key)
                parts.append(f"{lf['fact']}={_fmt(None if v is MISSING else v)} {lf['op']} {_fmt(lf['value'])}")
    expl = f"{decision} by {by} ({', '.join(reasons)}){cap_note}" + (": " + ", ".join(parts) if parts else "")
    return 200, {
        "decision": decision, "reason_codes": reasons, "matched_rules": matched_ids,
        "actions": actions, "balance_after": sess.avail[acc], "facts": facts,
        "explanation": expl,
    }


def _fmt(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def verdict(sess, ev):
    ref = ev["ref_seq"]
    orig = sess.events.get(ref)
    if orig is None:
        return
    hold = sess.holds.get(ref)
    if hold and hold["open"]:
        if ev["verdict"] == "FRAUD":
            sess.avail[hold["account"]] += hold["amount"]
        else:
            if hold["cp"] is not None:
                sess.avail[hold["cp"]] = sess.avail.get(hold["cp"], 0) + hold["amount"]
        hold["open"] = False
    if ev["verdict"] == "FRAUD" and orig.get("type") == "TRANSFER":
        cpa = (orig.get("counterparty") or {}).get("account_id")
        if cpa is not None:
            sess.fraud_payees.add(cpa)
