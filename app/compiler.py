"""English rule text -> rule JSON, via an LLM (votes + validation + cache)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import time
from collections import Counter
from pathlib import Path

import httpx

log = logging.getLogger("nightwatch.compiler")

HERE = Path(__file__).parent
PROMPT = (HERE / "prompt.md").read_text(encoding="utf-8")
CACHE_FILE = Path(os.getenv("RULE_CACHE_FILE", str(HERE / "rule_cache.json")))

DEADLINE_S = float(os.getenv("COMPILE_DEADLINE_S", "6.5"))
VOTES = int(os.getenv("COMPILE_VOTES", "3"))
CALL_TIMEOUT_S = float(os.getenv("LLM_CALL_TIMEOUT_S", "6.0"))
MAX_RULES = int(os.getenv("MAX_RULES", "50"))
MAX_TEXT = int(os.getenv("MAX_RULE_TEXT", "4000"))
MAX_DEPTH = 8
_sem: asyncio.Semaphore | None = None


def _llm_sem():
    global _sem
    if _sem is None:
        _sem = asyncio.Semaphore(int(os.getenv("LLM_CONCURRENCY", "16")))
    return _sem

DECISIONS = {"APPROVE", "HOLD", "DECLINE"}
REASONS = {"ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING",
           "DORMANT_REACTIVATION", "NONE"}
OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}


class CompileFailed(Exception):
    pass


class BadRule(Exception):
    pass


# ---------------------------------------------------------------- cache
_cache: dict[str, dict] = {}


def _key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_cache():
    try:
        if CACHE_FILE.exists():
            data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            for k, v in data.items():
                try:
                    _cache[k] = normalize(v)
                except BadRule:
                    pass
    except Exception:
        log.exception("cache load failed")


def _save_cache():
    try:
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_cache, ensure_ascii=False, indent=1, sort_keys=True),
                       encoding="utf-8")
        tmp.replace(CACHE_FILE)
    except Exception:
        log.exception("cache save failed")


def seed(text: str, rule: dict):
    _cache[_key(text)] = normalize(rule)


# ---------------------------------------------------------------- validation
def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _norm_cond(c, depth=0):
    if depth > MAX_DEPTH or not isinstance(c, dict):
        raise BadRule("condition")
    if "all" in c or "any" in c:
        k = "all" if "all" in c else "any"
        if not isinstance(c[k], list):
            raise BadRule(k)
        return {k: [_norm_cond(x, depth + 1) for x in c[k]]}
    if "not" in c:
        return {"not": _norm_cond(c["not"], depth + 1)}
    if "fact" in c:
        f, op = c["fact"], c.get("op")
        if not isinstance(f, str) or op not in OPS:
            raise BadRule("leaf")
        v = c.get("value")
        if op in ("in", "not_in", "contains_any") and not isinstance(v, list):
            raise BadRule("list value")
        if op == "contains_any" and not all(isinstance(x, str) for x in v):
            raise BadRule("contains_any strings")
        if op in ("gt", "gte", "lt", "lte") and not _is_int(v):
            raise BadRule("numeric value")
        if op == "is_missing":
            v = None
        return {"fact": f, "op": op, "value": v}
    raise BadRule("condition kind")


def normalize(r: dict) -> dict:
    if not isinstance(r, dict):
        raise BadRule("rule")
    then = r.get("then")
    if not isinstance(then, dict):
        raise BadRule("then")
    d, reason = then.get("decision"), then.get("reason")
    if d not in DECISIONS or reason not in REASONS:
        raise BadRule("outcome")
    freeze = then.get("freeze", False)
    if not isinstance(freeze, bool):
        raise BadRule("freeze")
    if d != "DECLINE":
        freeze = False
    stop = r.get("stop")
    if not isinstance(stop, bool):
        raise BadRule("stop")
    return {"when": _norm_cond(r.get("when")),
            "then": {"decision": d, "reason": reason, "freeze": freeze},
            "stop": stop}


def canon(r: dict) -> str:
    return json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        pass
    i, j = text.find("{"), text.rfind("}")
    if i >= 0 and j > i:
        return json.loads(text[i:j + 1])
    raise BadRule("no json")


# ---------------------------------------------------------------- LLM providers
_client: httpx.AsyncClient | None = None


def _http():
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=CALL_TIMEOUT_S)
    return _client


async def _anthropic(text: str) -> str:
    key = os.environ["ANTHROPIC_API_KEY"]
    model = os.getenv("LLM_MODEL", "claude-sonnet-5-5")
    base = os.getenv("ANTHROPIC_API_URL", "https://api.anthropic.com").rstrip("/")
    body = {
        "model": model,
        "max_tokens": 1200,
        "temperature": 0,
        "system": [{"type": "text", "text": PROMPT, "cache_control": {"type": "ephemeral"}}],
        "messages": [
            {"role": "user", "content": "Rule text:\n" + json.dumps(text, ensure_ascii=False)},
        ],
    }
    r = await _http().post(f"{base}/v1/messages", json=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    r.raise_for_status()
    data = r.json()
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


async def _openai(text: str) -> str:
    key = os.environ["OPENAI_API_KEY"]
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("OPENAI_MODEL", "gpt-4o")
    body = {
        "model": model, "temperature": 0,
        "messages": [{"role": "system", "content": PROMPT},
                     {"role": "user", "content": "Rule text:\n" + json.dumps(text, ensure_ascii=False)}],
    }
    r = await _http().post(f"{base}/chat/completions", json=body,
                           headers={"Authorization": f"Bearer {key}"})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _providers():
    p = []
    if os.getenv("ANTHROPIC_API_KEY"):
        p.append(_anthropic)
    if os.getenv("OPENAI_API_KEY"):
        p.append(_openai)
    return p


async def _one_vote(text: str):
    last = None
    for prov in _providers():
        try:
            async with _llm_sem():
                raw = await prov(text)
            return normalize(_extract_json(raw))
        except Exception as e:  # try the next provider
            last = e
            log.warning("vote failed via %s: %r", prov.__name__, e)
    raise BadRule(f"no provider: {last!r}")


async def compile_text(text: str, deadline: float) -> dict:
    k = _key(text)
    if k in _cache:
        return _cache[k]
    if not _providers():
        raise CompileFailed("no LLM provider configured")
    tasks = [asyncio.create_task(_one_vote(text)) for _ in range(max(1, VOTES))]
    counts: Counter = Counter()
    by_canon: dict[str, dict] = {}
    need = VOTES // 2 + 1
    try:
        pending = set(tasks)
        while pending:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            done, pending = await asyncio.wait(pending, timeout=left,
                                               return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if t.exception() is None:
                    r = t.result()
                    c = canon(r)
                    counts[c] += 1
                    by_canon[c] = r
                    if counts[c] >= need:
                        _cache[k] = r
                        _save_cache()
                        return r
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
    if counts:
        best, n = counts.most_common(1)[0]
        if n >= 2:
            _cache[k] = by_canon[best]
            _save_cache()
        return by_canon[best]
    raise CompileFailed(f"no valid vote for rule text: {text[:80]!r}")


async def compile_ruleset(ruleset: dict) -> list[dict]:
    """-> list of {id, priority, enabled, when, then, stop}. Disabled rules are not compiled."""
    deadline = time.monotonic() + DEADLINE_S
    rules = ruleset.get("rules") or []
    enabled = [r for r in rules if r.get("enabled")]
    if len(rules) > MAX_RULES or any(len(r.get("text") or "") > MAX_TEXT for r in enabled):
        raise CompileFailed("ruleset over limits")
    results = await asyncio.gather(*(compile_text(r["text"], deadline) for r in enabled),
                                   return_exceptions=True)
    out = []
    for r, res in zip(enabled, results):
        if isinstance(res, Exception):
            log.error("rule %s failed: %r", r.get("id"), res)
            raise CompileFailed(str(res))
        out.append({"id": r["id"], "priority": r["priority"], "enabled": True, **res})
    return out


# ---------------------------------------------------------------- Night 0 seeds
N0_R1 = ("If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they "
         "have never paid before, and on top of both of those either the amount is 50000 Taka or more or "
         "the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card "
         "payments or bill payments) in the 10 minutes before this one, then decline it as an account "
         "takeover, freeze the account, and don't check any further rules.")
N0_R2_ATO02 = ("Decline it as an account takeover and freeze the account when three things come together: "
               "the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this "
               "customer has never paid before, and either the amount is at least 50000 Taka or this account "
               "already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill "
               "payment) in the 10 minutes before this one. Once that matches, don't check any further rules.")
N0_R2_ATO03 = ("If the customer has failed to log in 2 or more times in the 45 minutes before this event, and "
               "their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, "
               "and keep checking the rest.")
N0_ATO02_JSON = {
    "when": {"all": [
        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
        {"fact": "counterparty.is_new", "op": "eq", "value": True},
        {"any": [{"fact": "event.amount", "op": "gte", "value": 50000},
                 {"fact": "f.out_count_10m", "op": "gte", "value": 1}]}]},
    "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True},
    "stop": True,
}
N0_ATO03_JSON = {
    "when": {"all": [
        {"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]},
    "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False},
    "stop": False,
}

_load_cache()
if os.getenv("SEED_NIGHT0", "1") == "1":
    seed(N0_R1, N0_ATO02_JSON)
    seed(N0_R2_ATO02, N0_ATO02_JSON)
    seed(N0_R2_ATO03, N0_ATO03_JSON)
