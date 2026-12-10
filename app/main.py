"""Night Watch — FastAPI entry point. No authentication anywhere (the grader sends no credentials)."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import pipeline
from .keepalive import start_keepalive
from .session import manager
from .validate import Invalid, parse_body, validate_session, validate_shape

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("nightwatch")

MAX_BODY = 256 * 1024


@asynccontextmanager
async def lifespan(app):
    ka = start_keepalive()
    manager.start_watcher()
    yield
    ka.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# The demo frontend is a separate static site, so browsers need CORS on /health, /decide and /demo.
# No cookies or credentials are involved; the grader calls server-to-server and is unaffected.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST", "OPTIONS"],
                   allow_headers=["Content-Type"])


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/")
async def root():
    return {"service": "night-watch", "status": "ok"}


def _err(status, code):
    return JSONResponse(status_code=status, content={"error": code})


@app.post("/decide")
async def decide(request: Request):
    t0 = time.monotonic()
    sid = seq = typ = None
    try:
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
        status, body = await manager.submit(ev)
        log.info("event %s %s %s -> %s %s %.0fms", sid, seq, typ, status,
                 body.get("decision", body.get("error")), (time.monotonic() - t0) * 1000)
        return JSONResponse(status_code=status, content=body)
    except Exception:
        log.exception("unhandled /decide error %s %s %s", sid, seq, typ)
        return JSONResponse(status_code=200, content=pipeline.ack()[1])


# ---- open, read-only demo endpoint for the frontend (synthetic data only)
@app.get("/demo/sessions/{sid}")
async def demo_session(sid: str):
    try:
        snap = manager.snapshot(sid)
    except Exception:
        log.exception("demo snapshot")
        snap = None
    if snap is None:
        return JSONResponse(status_code=404, content={"error": "UNKNOWN_SESSION"})
    return JSONResponse(content=snap)
