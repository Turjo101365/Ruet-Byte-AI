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

from . import llm
from .features import KNOWN_FACTS, facts_in

log = logging.getLogger("nightwatch.compiler")

HERE = Path(__file__).parent
PROMPT = (HERE / "prompt.md").read_text(encoding="utf-8")
CACHE_FILE = Path(os.getenv("RULE_CACHE") or HERE / "rule_cache.json")

DEADLINE_S = float(os.getenv("COMPILE_DEADLINE_S", "6.5"))
VOTES = int(os.getenv("COMPILE_VOTES", "3"))
EARLY_AGREE = int(os.getenv("COMPILE_EARLY_AGREE", "2"))
MAX_RULES = int(os.getenv("MAX_RULES", "50"))
MAX_TEXT = int(os.getenv("MAX_RULE_TEXT", "4000"))
MAX_DEPTH = 8
PER_RULESET_CALLS = int(os.getenv("PER_RULESET_CALLS", "6"))  # leave LLM slots for other nights
SECOND_VOTE_S = 2.5  # after the first valid vote, wait at most this long for agreement
MAX_CACHE = 5000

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
        try:
            return json.loads(text[i:j + 1])
        except Exception:
            return json.loads(_close_brackets(text[i:j + 1]))
    raise BadRule("no json")


def _close_brackets(s: str) -> str:
    """Insert closers a model forgot before an outer one ('...}]' where '...}}]' was meant).
    Brackets inside strings are left alone. The result must still parse and still win a vote."""
    out, stack, in_str, esc = [], [], False, False
    for ch in s:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            while stack and stack[-1] != ch:
                out.append(stack.pop())
            if stack:
                stack.pop()
        out.append(ch)
    return "".join(out)


# ---------------------------------------------------------------- LLM votes
def _bad_fact(r: dict):
    names: list = []
    facts_in(r["when"], names)
    for n in names:
        if n not in KNOWN_FACTS and not n.startswith(("event.", "undefined.")):
            return n
    return None


async def vote(text: str, provider: str, model: str) -> dict:
    """One vote. Re-asks once if the answer uses a fact name outside the keyword table."""
    user = "Rule text:\n" + json.dumps(text, ensure_ascii=False)
    r = normalize(_extract_json(await llm.complete(provider, model, PROMPT, user)))
    bad = _bad_fact(r)
    if bad:
        user += (f"\n\nFact {bad} is not in the keyword table. "
                 "Use the exact keyword or undefined.<name>.")
        r = normalize(_extract_json(await llm.complete(provider, model, PROMPT, user)))
        if _bad_fact(r):
            raise BadRule("unknown fact after re-ask")  # an invented name must not win a vote
    return r


async def _limited(sem, coro):
    async with sem:
        return await coro


async def _round(text, voters, deadline, counts, by_canon, sem):
    """Run votes until EARLY_AGREE identical answers or the deadline. Returns the agreed rule or None."""
    tasks = [asyncio.create_task(_limited(sem, vote(text, p, m))) for p, m in voters]
    try:
        pending = set(tasks)
        while pending:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            done, pending = await asyncio.wait(pending, timeout=left, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if t.exception() is None:
                    c = canon(t.result())
                    counts[c] += 1
                    by_canon[c] = t.result()
                    if counts[c] >= EARLY_AGREE:
                        return t.result()
                    deadline = min(deadline, time.monotonic() + SECOND_VOTE_S)
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
    return None


_inflight: dict[str, asyncio.Task] = {}


async def compile_text(text: str, deadline: float, sem: asyncio.Semaphore | None = None) -> dict:
    """Cached, or one shared compile per text even when several nights send it at once."""
    k = _key(text)
    if k in _cache:
        return _cache[k]
    task = _inflight.get(k)
    if task is None:
        task = asyncio.create_task(_compile(text, k, deadline, sem or asyncio.Semaphore(PER_RULESET_CALLS)))
        _inflight[k] = task
        task.add_done_callback(lambda _t: _inflight.pop(k, None))
    return await asyncio.shield(task)


async def _compile(text, k, deadline, sem) -> dict:
    pool = llm.voters(VOTES * 2)
    if not pool:
        raise CompileFailed("no LLM provider configured")
    counts: Counter = Counter()
    by_canon: dict[str, dict] = {}
    agreed = await _round(text, pool[:VOTES], deadline, counts, by_canon, sem)
    if agreed is None and not counts and deadline - time.monotonic() > 1.0:
        agreed = await _round(text, pool[VOTES:], deadline, counts, by_canon, sem)  # retry once, next voters
    if agreed is None and counts:
        best, n = counts.most_common(1)[0]
        agreed = by_canon[best]
        if n < EARLY_AGREE:
            return agreed  # single vote: use it, but do not cache an unconfirmed answer
    if agreed is None:
        raise CompileFailed("no valid vote")  # rule text stays out of logs
    if len(_cache) < MAX_CACHE:
        _cache[k] = agreed
        _save_cache()
    return agreed


async def compile_ruleset(ruleset: dict, deadline: float | None = None) -> list[dict]:
    """-> list of {id, priority, enabled, when, then, stop}. Disabled rules are not compiled."""
    deadline = min(time.monotonic() + DEADLINE_S, deadline or float("inf"))
    sem = asyncio.Semaphore(PER_RULESET_CALLS)
    rules = ruleset.get("rules") or []
    enabled = [r for r in rules if r.get("enabled")]
    if len(rules) > MAX_RULES or any(len(r.get("text") or "") > MAX_TEXT for r in enabled):
        raise CompileFailed("ruleset over limits")
    results = await asyncio.gather(*(compile_text(r["text"], deadline, sem) for r in enabled),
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
