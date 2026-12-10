# /guide: Watchman's model-backed answers. Only the visitor's question goes to a model; failures give 503, never 500.
import pytest

from app import guide, llm
from tests.test_core import c  # noqa: F401

pytestmark = pytest.mark.asyncio


async def test_guide_answers(c, monkeypatch):  # noqa: F811
    seen = {}

    async def fake(p, m, system, user):
        seen["user"] = user
        return "Night Watch is a fraud rule engine."
    monkeypatch.setattr(llm, "_call", fake)
    monkeypatch.setattr(llm, "voters", lambda n: [("xpl", "m")])
    monkeypatch.setattr(guide, "_last", 0.0)
    r = await c.post("/guide", json={"question": "what is this?"})
    assert r.status_code == 200 and r.json()["answer"].startswith("Night Watch")
    assert seen["user"] == "what is this?"


async def test_guide_failure_is_503(c, monkeypatch):  # noqa: F811
    async def boom(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(llm, "_call", boom)
    monkeypatch.setattr(llm, "voters", lambda n: [("xpl", "m")])
    monkeypatch.setattr(guide, "_last", 0.0)
    r = await c.post("/guide", json={"question": "hi"})
    assert r.status_code == 503 and r.json() == {"error": "GUIDE_UNAVAILABLE"}


@pytest.mark.parametrize("body", [b"{bad", b'{"question": ""}', b'{"question": 5}', ('{"question": "%s"}' % ("x" * 500)).encode()])
async def test_guide_rejects_bad_input(c, body):  # noqa: F811
    r = await c.post("/guide", content=body)
    assert r.status_code == 400 and r.json() == {"error": "BAD_QUESTION"}
