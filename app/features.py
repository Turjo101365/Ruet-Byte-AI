"""Keyword table (Rule Language §2): built-in facts, features, operators, evaluator.

history: list of (epoch_seconds, event) for every valid, non-duplicate event already
processed this night, in seq order (the current event is NOT in it yet).
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from datetime import date, datetime

MISSING = object()

OUT_TYPES = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
IN_TYPES = ("SALARY_CREDIT", "REMITTANCE_IN")
MONEY_TYPES = OUT_TYPES + IN_TYPES


# ---------------------------------------------------------------- helpers
def parse_ts(s: str) -> datetime:
    return datetime.fromisoformat(s)


def epoch(s: str) -> float:
    return parse_ts(s).timestamp()


def get_path(ev: dict, path: str):
    """Dotted path into the event. Absent or null -> MISSING. Arrays not addressable."""
    cur = ev
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return MISSING
        cur = cur[part]
    if cur is None:
        return MISSING
    return cur


def _typed_key(v):
    """Distinct-count key where values of different JSON types differ."""
    if isinstance(v, bool):
        t = "bool"
    elif isinstance(v, (int, float)):
        t = "num"
    elif isinstance(v, str):
        t = "str"
    else:
        t = type(v).__name__
    try:
        return (t, json.dumps(v, sort_keys=True))
    except Exception:
        return (t, repr(v))


def _same(a, b) -> bool:
    return _typed_key(a) == _typed_key(b)


# ---------------------------------------------------------------- feature specs
# kind: count | distinct | sum | max | latest_field | mins_since
# key: path of the shared key on the event
# types: event types considered
# window: minutes (None for latest/mins_since)
# inc: current event also counts if it qualifies
# filt: extra predicate on a past/current event
# field: value path (distinct/sum/max/latest_field)

def _fail(ev):
    return get_path(ev, "success") is False


def _big(ev):
    a = get_path(ev, "amount")
    return isinstance(a, int) and not isinstance(a, bool) and a >= 10000


def _small(ev):
    a = get_path(ev, "amount")
    return isinstance(a, int) and not isinstance(a, bool) and a <= 100


def _login_ok(ev):
    return get_path(ev, "success") is True


def _cp_new(ev):
    # counterparty.first_seen missing or null
    return get_path(ev, "counterparty.first_seen") is MISSING


F = {}


def _spec(name, kind, key, types, window=None, inc=False, filt=None, field=None):
    F[name] = dict(kind=kind, key=key, types=tuple(types), window=window, inc=inc,
                   filt=filt, field=field)


_spec("f.agents_90m", "distinct", "account_id", ["MFS_CASHOUT"], 90, inc=True, field="agent_id")
_spec("f.bills_20m", "count", "account_id", ["BILL_PAY"], 20)
_spec("f.card_30m", "count", "card_id", ["CARD_TXN"], 30)
_spec("f.card_cnt_5m", "count", "card_id", ["CARD_TXN"], 5)
_spec("f.card_count_10m", "count", "card_id", ["CARD_TXN"], 10)
_spec("f.card_max_120m", "max", "card_id", ["CARD_TXN"], 120, inc=True, field="amount")
_spec("f.card_max_30m", "max", "card_id", ["CARD_TXN"], 30, field="amount")
_spec("f.card_txn_15m", "count", "card_id", ["CARD_TXN"], 15)
_spec("f.cash_count_60m", "count", "customer.id", ["MFS_CASHOUT"], 60)
_spec("f.cash_max_45m", "max", "account_id", ["MFS_CASHOUT"], 45, field="amount")
_spec("f.cashouts_10m", "count", "account_id", ["MFS_CASHOUT"], 10)
_spec("f.cp_senders_30m", "distinct", "counterparty.account_id", ["TRANSFER"], 30, inc=True, field="account_id")
_spec("f.cust_amt_60m", "sum", "customer.id", ["TRANSFER", "LOGIN"], 60, field="amount")
_spec("f.dev_big_60m", "count", "device_id", ["TRANSFER", "MFS_CASHOUT"], 60, filt=_big)
_spec("f.dev_fail_30m", "count", "device_id", ["LOGIN"], 30, filt=_fail)
_spec("f.dev_people_60m", "distinct", "device_id", ["LOGIN", "TRANSFER"], 60, field="customer.id")
_spec("f.devices_60m", "distinct", "customer.id", ["LOGIN"], 60, field="device_id")
_spec("f.failed_25m", "count", "customer.id", ["LOGIN"], 25, filt=_fail)
for _n in (20, 30, 45, 60):
    _spec(f"f.failed_logins_{_n}m", "count", "customer.id", ["LOGIN"], _n, filt=_fail)
_spec("f.last_memo", "latest_field", "account_id", ["TRANSFER"], field="memo")
_spec("f.last_out_memo", "latest_field", "account_id", ["TRANSFER", "MFS_CASHOUT"], field="memo")
_spec("f.last_reset_method", "latest_field", "customer.id", ["PASSWORD_RESET"], field="method")
_spec("f.mins_since_device_change", "mins_since", "customer.id", ["DEVICE_CHANGE"])
_spec("f.mins_since_fail", "mins_since", "customer.id", ["LOGIN"], filt=_fail)
_spec("f.mins_since_login", "mins_since", "customer.id", ["LOGIN"], filt=_login_ok)
_spec("f.mins_since_out", "mins_since", "account_id", OUT_TYPES)
_spec("f.mins_since_reset", "mins_since", "customer.id", ["PASSWORD_RESET"])
_spec("f.mins_since_sim_swap", "mins_since", "customer.id", ["SIM_SWAP"])
_spec("f.new_device", "latest_field", "customer.id", ["DEVICE_CHANGE"], field="new_device_id")
_spec("f.out_cnt_60m", "count", "account_id", OUT_TYPES, 60)
for _n in (10, 15, 20, 25, 30):
    _spec(f"f.out_count_{_n}m", "count", "account_id", OUT_TYPES, _n)
_spec("f.out_new_sum_90m", "sum", "account_id", ["TRANSFER"], 90, filt=_cp_new, field="amount")
_spec("f.out_sum_30m_inc", "sum", "account_id", OUT_TYPES, 30, inc=True, field="amount")
for _n in (15, 30, 60, 90):
    _spec(f"f.out_sum_{_n}m", "sum", "account_id", OUT_TYPES, _n, field="amount")
_spec("f.payers_60m", "distinct", "counterparty.account_id", ["TRANSFER"], 60, field="account_id")
_spec("f.senders_15m", "distinct", "counterparty.account_id", ["TRANSFER"], 15, inc=True, field="account_id")
_spec("f.senders_to_cp_60m", "distinct", "counterparty.account_id", ["TRANSFER"], 60, inc=True, field="account_id")
_spec("f.small_card_10m", "count", "card_id", ["CARD_TXN"], 10, filt=_small)
_spec("f.tr_max_60m", "max", "account_id", ["TRANSFER"], 60, field="amount")

BUILTIN = (
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
)
KNOWN_FACTS = set(BUILTIN) | set(F)


def is_known(name) -> bool:
    return isinstance(name, str) and name in KNOWN_FACTS


# ---------------------------------------------------------------- feature engine
def _qualifies(spec, ev, keyval) -> bool:
    if ev.get("type") not in spec["types"]:
        return False
    k = get_path(ev, spec["key"])
    if k is MISSING or not _same(k, keyval):
        return False
    if spec["filt"] and not spec["filt"](ev):
        return False
    return True


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def feature_value(name, ev, t, history):
    spec = F[name]
    keyval = get_path(ev, spec["key"])
    if keyval is MISSING:
        return MISSING
    kind = spec["kind"]

    if kind in ("latest_field", "mins_since"):
        for pt, pe in reversed(history):
            if _qualifies(spec, pe, keyval):
                if kind == "mins_since":
                    return int(math.floor((t - pt) / 60.0))
                return get_path(pe, spec["field"])
        return MISSING

    lo = t - spec["window"] * 60
    items = [pe for pt, pe in history if lo <= pt <= t and _qualifies(spec, pe, keyval)]
    if spec["inc"] and _qualifies(spec, ev, keyval):
        items.append(ev)

    if kind == "count":
        return len(items)
    if kind == "distinct":
        vals = set()
        for pe in items:
            v = get_path(pe, spec["field"])
            if v is not MISSING:
                vals.add(_typed_key(v))
        return len(vals)
    if kind == "sum":
        total = 0
        for pe in items:
            v = get_path(pe, spec["field"])
            if _num(v):
                total += v
        return total
    if kind == "max":
        best = MISSING
        for pe in items:
            v = get_path(pe, spec["field"])
            if _num(v) and (best is MISSING or v > best):
                best = v
        return best
    return MISSING


# ---------------------------------------------------------------- built-in facts
def builtin_value(name, ev, t, history, sess):
    typ = ev.get("type")
    out = typ in OUT_TYPES
    if name == "account.balance":
        if not out:
            return MISSING
        acc = ev.get("account_id")
        return sess.avail.get(acc, MISSING) if acc is not None else MISSING
    if name == "txn.hour":
        if not out:
            return MISSING
        return parse_ts(ev["ts"]).hour
    if name == "txn.geo_is_home":
        if not out:
            return MISSING
        geo = get_path(ev, "geo")
        home = get_path(ev, "customer.home_geo")
        if geo is MISSING:
            return MISSING
        return home is not MISSING and geo == home
    if name == "txn.amount_pct_of_monthly_avg":
        if not out:
            return MISSING
        amt = get_path(ev, "amount")
        avg = get_path(ev, "customer.avg_monthly_out")
        if not _num(amt):
            return MISSING
        if not _num(avg):
            avg = 0
        return int((amt * 100) // max(1, avg))
    if typ != "TRANSFER":
        return MISSING
    cp = ev.get("counterparty") or {}
    if name == "counterparty.is_new":
        return cp.get("first_seen") is None
    if name == "counterparty.first_seen_days":
        fs = cp.get("first_seen")
        if fs is None:
            return MISSING
        try:
            d0 = date.fromisoformat(fs)
        except Exception:
            return MISSING
        return (parse_ts(ev["ts"]).date() - d0).days
    if name == "counterparty.confirmed_fraud":
        cpa = cp.get("account_id")
        if cpa is None:
            return MISSING
        return cpa in sess.fraud_payees
    if name == "counterparty.mins_since_beneficiary_add":
        cpa = cp.get("account_id")
        cid = get_path(ev, "customer.id")
        if cpa is None or cid is MISSING:
            return MISSING
        for pt, pe in reversed(history):
            if (pe.get("type") == "BENEFICIARY_ADD"
                    and _same(get_path(pe, "customer.id"), cid)
                    and _same(get_path(pe, "beneficiary.account_id"), cpa)):
                return int(math.floor((t - pt) / 60.0))
        return MISSING
    return MISSING


def fact_value(name, ev, t, history, sess):
    if not isinstance(name, str):
        return MISSING
    if name.startswith("event."):
        return get_path(ev, name[len("event."):])
    if name in F:
        return feature_value(name, ev, t, history)
    if name in BUILTIN:
        return builtin_value(name, ev, t, history, sess)
    return MISSING


# ---------------------------------------------------------------- operators
def _jtype(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "num"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "obj"
    if v is None:
        return "null"
    return "other"


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", s).lower()


def apply_op(op, fv, value) -> bool:
    if op == "is_missing":
        return fv is MISSING or fv is None
    if fv is MISSING or fv is None:
        return False
    if op in ("eq", "neq"):
        if _jtype(fv) != _jtype(value):
            return False
        return (fv == value) if op == "eq" else (fv != value)
    if op in ("gt", "gte", "lt", "lte"):
        if not _num(fv) or not _num(value):
            return False
        if op == "gt":
            return fv > value
        if op == "gte":
            return fv >= value
        if op == "lt":
            return fv < value
        return fv <= value
    if op in ("in", "not_in"):
        if not isinstance(value, list):
            return False
        hit = any(_jtype(x) == _jtype(fv) and x == fv for x in value)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if not isinstance(fv, str) or not isinstance(value, list):
            return False
        s = _norm(fv)
        for x in value:
            if isinstance(x, str) and _norm(x) in s:
                return True
        return False
    return False


MAX_DEPTH = 8


def eval_cond(cond, getf, depth=0) -> bool:
    """getf(name) -> value or MISSING. Never raises."""
    try:
        if not isinstance(cond, dict) or depth > MAX_DEPTH:
            return False
        if "all" in cond:
            return all(eval_cond(c, getf, depth + 1) for c in (cond["all"] or []))
        if "any" in cond:
            return any(eval_cond(c, getf, depth + 1) for c in (cond["any"] or []))
        if "not" in cond:
            return not eval_cond(cond["not"], getf, depth + 1)
        if "fact" in cond:
            return apply_op(cond.get("op"), getf(cond["fact"]), cond.get("value"))
    except Exception:
        return False
    return False


def facts_in(cond, out: list):
    if not isinstance(cond, dict):
        return
    for k in ("all", "any"):
        if k in cond and isinstance(cond[k], list):
            for c in cond[k]:
                facts_in(c, out)
            return
    if "not" in cond:
        facts_in(cond["not"], out)
        return
    if "fact" in cond:
        out.append(cond["fact"])


def collect_facts(rules, getf) -> dict:
    """Every built-in fact / feature read by any enabled rule. Missing -> None."""
    names = []
    for r in rules or []:
        if not r.get("enabled", True):
            continue
        facts_in(r.get("when"), names)
    res = {}
    for n in names:
        if n in res or not is_known(n):
            continue
        v = getf(n)
        res[n] = None if v is MISSING else v
    return res
