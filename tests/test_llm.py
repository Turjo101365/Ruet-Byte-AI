import asyncio
import time

import pytest

from app import compiler, llm

GOOD = {"when": {"fact": "event.amount", "op": "gte", "value": 5}, "then": {"decision": "HOLD", "reason": "NONE", "freeze": False}, "stop": False}
OTHER = dict(GOOD, stop=True)
BADFACT = dict(GOOD, when={"fact": "f.risk_score", "op": "gte", "value": 5})


@pytest.fixture
def env(monkeypatch):
    for p, (k, _) in llm.PROVIDERS.items():
        monkeypatch.delenv(k, raising=False)
        monkeypatch.delenv(f"{p.upper()}_MODELS", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "x"); monkeypatch.setenv("OPENAI_MODELS", "o1,o2")
    monkeypatch.setenv("GROQ_API_KEY", "x"); monkeypatch.setenv("GROQ_MODELS", "g1")
    monkeypatch.setenv("GEMINI_MODELS", "nokey")  # no key -> disabled
    llm._open_until.clear(); llm._fails.clear()
    return monkeypatch


def fake(env, answers, delay=0.0):
    """answers: {(provider, model): rule dict or Exception}"""
    calls = []

    async def complete(p, m, system, user):
        calls.append((p, m, user))
        await asyncio.sleep(delay)
        a = answers[(p, m)]
        if isinstance(a, Exception):
            raise a
        return compiler.canon(a(user) if callable(a) else a)
    env.setattr(llm, "complete", complete)
    return calls


def test_voters_round_robin(env):
    assert llm.voters(3) == [("openai", "o1"), ("groq", "g1"), ("openai", "o2")]
    assert llm.voters(4)[3] == ("openai", "o1")


async def test_circuit_breaker(env):
    async def boom(*a):
        raise RuntimeError("x")
    env.setattr(llm, "_call", boom)
    for _ in range(3):
        with pytest.raises(RuntimeError):
            await llm.complete("groq", "g1", "s", "u")
    assert ("groq", "g1") not in llm.voters(3)


async def test_early_agree_cancels_rest(env):
    calls = fake(env, {("openai", "o1"): GOOD, ("groq", "g1"): GOOD, ("openai", "o2"): OTHER})
    got = await compiler.compile_text("t-early-" + str(time.time()), time.monotonic() + 5)
    assert compiler.canon(got) == compiler.canon(compiler.normalize(GOOD))


async def test_single_vote_used_not_cached(env):
    err = RuntimeError("down")
    fake(env, {("openai", "o1"): GOOD, ("groq", "g1"): err, ("openai", "o2"): err})
    text = "t-single-" + str(time.time())
    assert (await compiler.compile_text(text, time.monotonic() + 5))["then"]["decision"] == "HOLD"
    assert compiler._key(text) not in compiler._cache


async def test_no_vote_fails(env):
    err = RuntimeError("down")
    fake(env, {k: err for k in [("openai", "o1"), ("groq", "g1"), ("openai", "o2")]})
    with pytest.raises(compiler.CompileFailed):
        await compiler.compile_text("t-fail-" + str(time.time()), time.monotonic() + 5)


async def test_fact_guard_reasks(env):
    ans = lambda user: GOOD if "not in the keyword table" in user else BADFACT
    calls = fake(env, {k: ans for k in [("openai", "o1"), ("groq", "g1"), ("openai", "o2")]})
    got = await compiler.compile_text("t-guard-" + str(time.time()), time.monotonic() + 5)
    assert got["when"]["fact"] == "event.amount"
    assert any("Fact f.risk_score is not in the keyword table" in u for _, _, u in calls)


# --- P1 paraphrase-suite findings
def test_extract_json_repairs_one_missing_object_closer():
    # nemotron, seen live: the "not" object is left unclosed before the enclosing array closes
    raw = ('{"when":{"all":[{"fact":"txn.geo_is_home","op":"eq","value":false},{"any":[{"fact":"f.mins_since_device_change",'
           '"op":"lte","value":30},{"not":{"all":[{"fact":"f.mins_since_login","op":"lte","value":120},'
           '{"fact":"event.device_id","op":"eq","value":"D-1"}]}]}]},"then":{"decision":"DECLINE",'
           '"reason":"ACCOUNT_TAKEOVER","freeze":false},"stop":true}')
    r = compiler.normalize(compiler._extract_json(raw))
    inner = r["when"]["all"][1]["any"][1]
    assert inner == {"not": {"all": [{"fact": "f.mins_since_login", "op": "lte", "value": 120},
                                     {"fact": "event.device_id", "op": "eq", "value": "D-1"}]}}
    assert r["stop"] is True


def test_extract_json_repair_never_touches_brackets_inside_strings():
    raw = '{"when":{"fact":"event.memo","op":"contains_any","value":["a]}b"]},"then":{"decision":"HOLD","reason":"NONE","freeze":false},"stop":false}'
    assert compiler._extract_json(raw)["when"]["value"] == ["a]}b"]


async def test_vote_rejected_when_reask_still_uses_unknown_fact(env):
    fake(env, {("openai", "o1"): BADFACT})
    with pytest.raises(compiler.BadRule):
        await compiler.vote("t", "openai", "o1")


def test_close_brackets_respects_escaped_quotes():
    s = '{"a":["x\\"]}y"}'  # escaped quote inside a string, one missing "]"
    assert __import__("json").loads(compiler._close_brackets(s)) == {"a": ['x"]}y']}
