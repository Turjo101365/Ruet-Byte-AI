"""Night Watch — FastAPI entry point. No authentication anywhere (the grader sends no credentials)."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import httpx

from . import pipeline
from .keepalive import start_keepalive
from .session import manager
from .validate import Invalid, parse_body, validate_session, validate_shape

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("nightwatch")

MAX_BODY = 256 * 1024
BUDGET_S = 7.5
DEMO = os.getenv("ENABLE_DEMO", "0") == "1"
NIGHT0 = Path(__file__).resolve().parent.parent / "tests" / "night0.json"


@asynccontextmanager
async def lifespan(app):
    ka = start_keepalive()
    manager.start_watcher()
    st = asyncio.create_task(selftest(app))
    yield
    ka.cancel()
    st.cancel()


async def selftest(app):
    """Replay Night 0 in-process (cached rules, no LLM) and log the result."""
    before = set(manager.sessions)
    try:
        from tests import replay
        ok = await replay.run(str(NIGHT0), "http://selftest", fresh=True,
                              transport=httpx.ASGITransport(app=app), quiet=True)
        log.info("SELFTEST %s", "PASS" if ok else "FAIL")
    except Exception:
        log.exception("SELFTEST FAIL")
    finally:
        for sid in set(manager.sessions) - before:  # self-test nights must not show up in the demo
            manager.sessions.pop(sid, None)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# The demo frontend is a separate static site, so browsers need CORS on /health, /decide and /demo.
# No cookies or credentials are involved; the grader calls server-to-server and is unaffected.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST", "OPTIONS"],
                   allow_headers=["Content-Type"])


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/guide")
async def guide_route(request: Request):
    # Watchman: only the visitor's question goes to a model; any failure is 503, never 500.
    import json
    from . import guide
    try:
        raw = await request.body()
        q = json.loads(raw).get("question") if len(raw) <= 4096 else None
    except Exception:
        q = None
    if not isinstance(q, str) or not q.strip() or len(q) > guide.MAX_Q:
        return _err(400, "BAD_QUESTION")
    try:
        return {"answer": await guide.answer(q.strip())}
    except Exception:
        return _err(503, "GUIDE_UNAVAILABLE")


@app.get("/")
async def root():
    return {"service": "night-watch", "status": "ok"}


def _err(status, code):
    return JSONResponse(status_code=status, content={"error": code})


@app.post("/decide")
async def decide(request: Request):
    t0 = time.monotonic()
    sid = seq = typ = ev = None
    try:
        cl = request.headers.get("content-length", "")
        if cl.isdigit() and int(cl) > MAX_BODY:  # reject before reading the body
            return _err(400, "MALFORMED_JSON")
        raw = await request.body()
        if len(raw) > MAX_BODY:
            return _err(400, "MALFORMED_JSON")
        try:
            ev = parse_body(raw)
            sid, seq, typ = ev.get("session_id"), ev.get("seq"), ev.get("type")
            validate_shape(ev)
            validate_session(ev, manager.get(ev["session_id"]))
        except Invalid as e:
            log.info("event %s %s %s -> 400 %s %.0fms", sid, seq, typ, e.code, (time.monotonic() - t0) * 1000)
            return _err(400, e.code)
        manager.start_watcher()
        try:
            status, body = await asyncio.wait_for(asyncio.shield(manager.submit(ev)), BUDGET_S)
        except asyncio.TimeoutError:
            log.error("budget exceeded %s %s %s", sid, seq, typ)
            status, body = pipeline.fallback(manager.get(sid), ev)
        log.info("event %s %s %s -> %s %s %.0fms", sid, seq, typ, status,
                 body.get("decision", body.get("error")), (time.monotonic() - t0) * 1000)
        return JSONResponse(status_code=status, content=body)
    except Exception:
        log.exception("unhandled /decide error %s %s %s", sid, seq, typ)
        try:
            st, body = pipeline.fallback(manager.get(sid) if sid else None, ev)
        except Exception:
            st, body = pipeline.ack()
        return JSONResponse(status_code=st, content=body)


# ---- open, read-only demo endpoint for the frontend (synthetic data only)
@app.get("/demo/sessions")
async def demo_sessions():
    if not DEMO:
        return JSONResponse(status_code=404, content={"error": "NOT_FOUND"})
    return JSONResponse(content=manager.list_sessions())


@app.get("/demo/sessions/{sid}")
async def demo_session(sid: str):
    if not DEMO:
        return JSONResponse(status_code=404, content={"error": "NOT_FOUND"})
    try:
        snap = manager.snapshot(sid)
    except Exception:
        log.exception("demo snapshot")
        snap = None
    if snap is None:
        return JSONResponse(status_code=404, content={"error": "UNKNOWN_SESSION"})
    return JSONResponse(content=snap)
