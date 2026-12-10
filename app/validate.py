"""Request validation -> (event, None) or (None, ERROR_CODE). Problem Statement §7, §8.4."""
from __future__ import annotations

import json
import re
from datetime import date, datetime

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}
ENTRY = {"ONLINE", "POS"}
VERDICTS = {"FRAUD", "LEGIT"}
SEGMENTS = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
AGES = {"18-25", "26-35", "36-45", "46-59", "60+"}
DECISIONS = {"APPROVE", "HOLD", "DECLINE"}
REASONS = {"ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING",
           "DORMANT_REACTIVATION", "NONE"}

ENVELOPE = ["session_id", "seq", "type", "ts", "received_at"]
CUSTOMER = ["id", "segment", "age_band", "avg_monthly_out", "home_geo", "account_age_days",
            "last_active_days"]

TYPES = {
    "ANALYST_VERDICT": ["ref_seq", "verdict"],
    "BENEFICIARY_ADD": ["customer", "beneficiary"],
    "BILL_PAY": ["customer", "account_id", "amount", "biller_category"],
    "CARD_TXN": ["customer", "account_id", "amount", "card_id", "merchant", "entry_mode"],
    "DEVICE_CHANGE": ["customer", "old_device_id", "new_device_id"],
    "LOGIN": ["customer", "device_id", "geo", "success"],
    "MFS_CASHOUT": ["customer", "account_id", "amount", "agent_id", "geo"],
    "PASSWORD_RESET": ["customer", "device_id", "method"],
    "REMITTANCE_IN": ["customer", "account_id", "amount", "source_country"],
    "RULES_UPDATE": ["rules"],
    "SALARY_CREDIT": ["customer", "account_id", "amount", "source"],
    "SESSION_END": [],
    "SESSION_START": ["config"],
    "SIM_SWAP": ["customer"],
    "TRANSFER": ["customer", "account_id", "amount", "rail", "device_id", "geo", "counterparty"],
}
MONEY = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "SALARY_CREDIT", "REMITTANCE_IN"}

STRING_FIELDS = {"session_id", "type", "account_id", "device_id", "geo", "agent_id", "card_id",
                 "biller_category", "source", "source_country", "old_device_id", "new_device_id",
                 "method"}


class Invalid(Exception):
    def __init__(self, code):
        self.code = code


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_str(v):
    return isinstance(v, str)


def _ts_ok(v):
    if not isinstance(v, str) or not TS_RE.match(v):
        return False
    try:
        datetime.fromisoformat(v)
        return True
    except Exception:
        return False


def _date_ok(v):
    if not isinstance(v, str) or not DATE_RE.match(v):
        return False
    try:
        date.fromisoformat(v)
        return True
    except Exception:
        return False


def _need(obj, keys):
    for k in keys:
        if k not in obj or obj[k] is None:
            raise Invalid("MISSING_FIELD")


def _need_obj(obj, key, keys, nullable=()):
    """obj[key] must be an object with keys (null allowed only for keys in nullable, key must exist)."""
    sub = obj[key]
    if not isinstance(sub, dict):
        raise Invalid("INVALID_FIELD")
    for k in keys:
        if k not in sub:
            raise Invalid("MISSING_FIELD")
        if sub[k] is None and k not in nullable:
            raise Invalid("MISSING_FIELD")
    return sub


def _check_missing(ev, typ):
    """All MISSING_FIELD checks (deep). Wrong container types raise INVALID_FIELD later."""
    _need(ev, TYPES[typ])
    if "customer" in TYPES[typ]:
        c = ev["customer"]
        if isinstance(c, dict):
            _need(c, CUSTOMER)
    if typ == "TRANSFER" and isinstance(ev["counterparty"], dict):
        cp = ev["counterparty"]
        for k in ("account_id", "bank", "name", "first_seen"):
            if k not in cp:
                raise Invalid("MISSING_FIELD")
            if cp[k] is None and k != "first_seen":
                raise Invalid("MISSING_FIELD")
    if typ == "CARD_TXN" and isinstance(ev["merchant"], dict):
        _need(ev["merchant"], ["id", "category", "country"])
    if typ == "BENEFICIARY_ADD" and isinstance(ev["beneficiary"], dict):
        _need(ev["beneficiary"], ["account_id", "bank", "name"])
    if typ == "SESSION_START" and isinstance(ev["config"], dict):
        cfg = ev["config"]
        _need(cfg, ["night_start", "night_end", "hold_capacity_per_hour", "gap_timeout_ms",
                    "accounts", "rules"])
        if isinstance(cfg["accounts"], list):
            for a in cfg["accounts"]:
                if isinstance(a, dict):
                    _need(a, ["account_id", "customer_id", "balance"])
        if isinstance(cfg["rules"], dict):
            _check_ruleset_missing(cfg["rules"])
    if typ == "RULES_UPDATE" and isinstance(ev["rules"], dict):
        _check_ruleset_missing(ev["rules"])


def _check_ruleset_missing(rs):
    _need(rs, ["version", "default", "rules"])
    if isinstance(rs["default"], dict):
        _need(rs["default"], ["decision", "reason"])
    if isinstance(rs["rules"], list):
        for r in rs["rules"]:
            if isinstance(r, dict):
                _need(r, ["id", "priority", "enabled", "text"])


def _check_ruleset_types(rs):
    if not isinstance(rs, dict):
        raise Invalid("INVALID_FIELD")
    d = rs["default"]
    if not isinstance(d, dict) or d["decision"] not in DECISIONS or d["reason"] not in REASONS:
        raise Invalid("INVALID_FIELD")
    if not isinstance(rs["rules"], list):
        raise Invalid("INVALID_FIELD")
    for r in rs["rules"]:
        if not isinstance(r, dict):
            raise Invalid("INVALID_FIELD")
        if not _is_str(r["id"]) or not _is_int(r["priority"]) or not isinstance(r["enabled"], bool) \
                or not _is_str(r["text"]):
            raise Invalid("INVALID_FIELD")


def _check_types(ev, typ):
    # envelope
    if not _is_str(ev["session_id"]):
        raise Invalid("INVALID_FIELD")
    if not _is_int(ev["seq"]) or ev["seq"] < 1:
        raise Invalid("INVALID_FIELD")
    if not _ts_ok(ev["ts"]) or not _ts_ok(ev["received_at"]):
        raise Invalid("INVALID_FIELD")

    for k in TYPES[typ]:
        if k in STRING_FIELDS and not _is_str(ev[k]):
            raise Invalid("INVALID_FIELD")

    if "customer" in TYPES[typ]:
        c = ev["customer"]
        if not isinstance(c, dict):
            raise Invalid("INVALID_FIELD")
        if not _is_str(c["id"]) or not _is_str(c["home_geo"]):
            raise Invalid("INVALID_FIELD")
        if c["segment"] not in SEGMENTS or c["age_band"] not in AGES:
            raise Invalid("INVALID_FIELD")
        for k in ("avg_monthly_out", "account_age_days", "last_active_days"):
            if not _is_int(c[k]) or c[k] < 0:
                raise Invalid("INVALID_FIELD")

    if "amount" in TYPES[typ]:
        if not _is_int(ev["amount"]) or ev["amount"] <= 0:
            raise Invalid("INVALID_FIELD")

    if "memo" in ev and ev["memo"] is not None and not _is_str(ev["memo"]):
        if typ in ("TRANSFER", "MFS_CASHOUT"):
            raise Invalid("INVALID_FIELD")

    if typ == "TRANSFER":
        if not isinstance(ev["rail"], str) or ev["rail"] not in RAILS:
            raise Invalid("INVALID_FIELD")
        cp = ev["counterparty"]
        if not isinstance(cp, dict):
            raise Invalid("INVALID_FIELD")
        for k in ("account_id", "bank", "name"):
            if not _is_str(cp[k]):
                raise Invalid("INVALID_FIELD")
        if cp["first_seen"] is not None and not _date_ok(cp["first_seen"]):
            raise Invalid("INVALID_FIELD")
    elif typ == "CARD_TXN":
        m = ev["merchant"]
        if not isinstance(m, dict) or not all(_is_str(m[k]) for k in ("id", "category", "country")):
            raise Invalid("INVALID_FIELD")
        if not isinstance(ev["entry_mode"], str) or ev["entry_mode"] not in ENTRY:
            raise Invalid("INVALID_FIELD")
    elif typ == "LOGIN":
        if not isinstance(ev["success"], bool):
            raise Invalid("INVALID_FIELD")
    elif typ == "ANALYST_VERDICT":
        if not _is_int(ev["ref_seq"]) or ev["ref_seq"] < 1:
            raise Invalid("INVALID_FIELD")
        if not isinstance(ev["verdict"], str) or ev["verdict"] not in VERDICTS:
            raise Invalid("INVALID_FIELD")
    elif typ == "BENEFICIARY_ADD":
        b = ev["beneficiary"]
        if not isinstance(b, dict) or not all(_is_str(b[k]) for k in ("account_id", "bank", "name")):
            raise Invalid("INVALID_FIELD")
    elif typ == "SESSION_START":
        cfg = ev["config"]
        if not isinstance(cfg, dict):
            raise Invalid("INVALID_FIELD")
        if not _ts_ok(cfg["night_start"]) or not _ts_ok(cfg["night_end"]):
            raise Invalid("INVALID_FIELD")
        if not _is_int(cfg["hold_capacity_per_hour"]) or cfg["hold_capacity_per_hour"] < 0:
            raise Invalid("INVALID_FIELD")
        if not _is_int(cfg["gap_timeout_ms"]) or cfg["gap_timeout_ms"] < 0:
            raise Invalid("INVALID_FIELD")
        if not isinstance(cfg["accounts"], list):
            raise Invalid("INVALID_FIELD")
        for a in cfg["accounts"]:
            if not isinstance(a, dict) or not _is_str(a["account_id"]) or not _is_str(a["customer_id"]) \
                    or not _is_int(a["balance"]):
                raise Invalid("INVALID_FIELD")
        _check_ruleset_types(cfg["rules"])
    elif typ == "RULES_UPDATE":
        _check_ruleset_types(ev["rules"])


def parse_body(raw: bytes):
    """-> dict or raises Invalid(MALFORMED_JSON)."""
    def _bad_const(_):
        raise ValueError("bad constant")
    try:
        text = raw.decode("utf-8")
        obj = json.loads(text, parse_constant=_bad_const)
    except Exception:
        raise Invalid("MALFORMED_JSON")
    if not isinstance(obj, dict):
        raise Invalid("MALFORMED_JSON")
    return obj


def validate_shape(ev: dict):
    """Session-independent checks. Raises Invalid."""
    _need(ev, ENVELOPE)
    if not isinstance(ev["type"], str):
        raise Invalid("INVALID_FIELD")
    typ = ev["type"]
    if typ not in TYPES:
        raise Invalid("UNKNOWN_TYPE")
    _check_missing(ev, typ)
    _check_types(ev, typ)


def validate_session(ev: dict, sess):
    """Session-dependent checks. sess is None if the session has no SESSION_START yet."""
    typ = ev["type"]
    if typ == "SESSION_START":
        return
    if sess is None:
        raise Invalid("UNKNOWN_SESSION")
    if typ in MONEY:
        if ev["account_id"] not in sess.accounts:
            raise Invalid("UNKNOWN_ACCOUNT")
        if typ == "TRANSFER" and ev["rail"] == "INTERNAL":
            if ev["counterparty"]["account_id"] not in sess.accounts:
                raise Invalid("UNKNOWN_ACCOUNT")
