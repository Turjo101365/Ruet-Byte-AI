"""Per-night state + sequencer (reorder buffer, gap timeout, duplicates)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time

from . import pipeline
from .features import epoch

log = logging.getLogger("nightwatch.session")

DUP_IGNORE_RECEIVED_AT = os.getenv("DUP_IGNORE_RECEIVED_AT", "1") == "1"
BUDGET_S = float(os.getenv("REQUEST_BUDGET_S", "7.5"))
MAX_SESSIONS = int(os.getenv("MAX_SESSIONS", "2000"))
SESSION_TTL_S = float(os.getenv("SESSION_TTL_HOURS", "6")) * 3600
# a compile may run until the oldest waiting event is this old, leaving room to answer within 8 s
COMPILE_BUDGET_S = float(os.getenv("COMPILE_BUDGET_S", "6.0"))


def payload_hash(ev: dict) -> str:
    e = dict(ev)
    if DUP_IGNORE_RECEIVED_AT:
        e.pop("received_at", None)
    return hashlib.sha256(json.dumps(e, sort_keys=True, ensure_ascii=True,  # lone surrogates must not crash
                                     separators=(",", ":")).encode()).hexdigest()


class Session:
    def __init__(self, sid: str, first_seq: int):
        self.sid = sid
        self.started = False          # SESSION_START processed (even if 422)
        self.config: dict = {}
        self.accounts: set = set()
        self.avail: dict = {}
        self.frozen: set = set()
        self.holds: dict = {}
        self.hold_used: dict = {}
        self.fraud_payees: set = set()
        self.rules = None
        self.default = {"decision": "APPROVE", "reason": "NONE"}
        self.version = None
        self.history: list = []
        self.events: dict = {}
        self.responses: dict = {}     # seq -> (status, body, hash)
        self.given_up: set = set()
        self.next_seq = first_seq
        self.buffer: dict = {}        # seq -> (event, hash, future, arrived)
        self.deadline = None          # compile deadline for the event being processed
        self.releasing = False        # a gap release task is running
        self.gap_since = None
        self.lock = asyncio.Lock()
        self.last_active = time.monotonic()

    def start(self, ev):
        cfg = ev["config"]
        self.config = {k: cfg[k] for k in ("night_start", "night_end", "hold_capacity_per_hour",
                                           "gap_timeout_ms")}
        for a in cfg["accounts"]:
            self.accounts.add(a["account_id"])
            self.avail[a["account_id"]] = a["balance"]
        self.started = True


class Manager:
    def __init__(self):
        self.sessions: dict[str, Session] = {}
        self._watcher = None

    def get(self, sid):
        s = self.sessions.get(sid)
        return s if (s is not None and s.started) else None

    def start_watcher(self):
        if self._watcher is None or self._watcher.done():
            self._watcher = asyncio.create_task(self._watch())
        return self._watcher

    async def submit(self, ev: dict):
        """ev is shape-valid and session-valid. Returns (status, body)."""
        sid, s = ev["session_id"], ev["seq"]
        sess = self.sessions.get(sid)
        if sess is None:
            # only SESSION_START reaches here for an unknown session
            self._evict()
            sess = Session(sid, s)
            self.sessions[sid] = sess
        sess.last_active = time.monotonic()
        h = payload_hash(ev)

        async with sess.lock:
            if s in sess.responses:
                st, body, ph = sess.responses[s]
                if ph == h:
                    return st, body
                return 409, {"error": "PAYLOAD_MISMATCH"}
            if s in sess.given_up or s < sess.next_seq:
                return 409, {"error": "STALE_SEQ"}
            if s in sess.buffer:
                _, bh, fut, _ = sess.buffer[s]
                if bh != h:
                    return 409, {"error": "PAYLOAD_MISMATCH"}
            else:
                fut = asyncio.get_running_loop().create_future()
                sess.buffer[s] = (ev, h, fut, time.monotonic())
                await self._drain(sess)

        try:
            return await asyncio.wait_for(asyncio.shield(fut), BUDGET_S)
        except asyncio.TimeoutError:
            log.error("timeout waiting for %s seq %s", sid, s)
            return pipeline.fallback(sess, ev)

    def _evict(self):
        now = time.monotonic()
        for k, v in list(self.sessions.items()):
            if now - v.last_active > SESSION_TTL_S and not v.buffer:
                del self.sessions[k]
        if len(self.sessions) >= MAX_SESSIONS:
            idle = sorted((v.last_active, k) for k, v in self.sessions.items() if not v.buffer)
            for _, k in idle[: len(self.sessions) - MAX_SESSIONS + 1]:
                del self.sessions[k]

    def snapshot(self, sid):
        sess = self.sessions.get(sid)
        if sess is None:
            return None
        hist = []
        for seq in sorted(sess.events):
            st, body, _ = sess.responses.get(seq, (None, {}, None))
            hist.append({"seq": seq, "type": sess.events[seq].get("type"),
                         "decision": body.get("decision", body.get("error")),
                         "balance_after": body.get("balance_after"),
                         "matched_rules": body.get("matched_rules", [])})
        return {
            "balances": dict(sess.avail),
            "frozen": sorted(sess.frozen),
            "open_holds": [{"seq": q, "account_id": h["account"], "amount": h["amount"]}
                           for q, h in sorted(sess.holds.items()) if h["open"]],
            "history": hist,
        }

    def list_sessions(self):
        return [{"session_id": k, "started": v.started, "events": len(v.events), "frozen": sorted(v.frozen)}
                for k, v in self.sessions.items()]

    async def _drain(self, sess: Session):
        progressed = False
        while sess.next_seq in sess.buffer:
            progressed = True
            seq = sess.next_seq
            oldest = min(a for *_, a in sess.buffer.values())
            ev, h, fut, _ = sess.buffer.pop(seq)
            sess.deadline = oldest + COMPILE_BUDGET_S
            try:
                if ev["type"] == "SESSION_START" and not sess.started:
                    sess.start(ev)
                st, body = await pipeline.process(sess, ev)
            except Exception:
                log.exception("process failed %s seq %s", sess.sid, seq)
                st, body = pipeline.fallback(sess, ev)
            sess.responses[seq] = (st, body, h)
            sess.events[seq] = ev
            try:
                sess.history.append((epoch(ev["ts"]), ev))
            except Exception:
                log.exception("history append")
            sess.next_seq = seq + 1
            if not fut.done():
                fut.set_result((st, body))
        if not sess.buffer:
            sess.gap_since = None
        elif progressed or sess.gap_since is None:
            sess.gap_since = time.monotonic()

    async def _watch(self):
        while True:
            await asyncio.sleep(0.05)
            try:
                now = time.monotonic()
                for sess in list(self.sessions.values()):
                    if sess.gap_since is None or not sess.buffer:
                        continue
                    timeout = (sess.config.get("gap_timeout_ms") or 1500) / 1000.0
                    if now - sess.gap_since < timeout:
                        continue
                    if not sess.releasing:  # own task: one session's compile never stalls another's gap
                        sess.releasing = True
                        asyncio.create_task(self._release(sess, timeout))
            except Exception:
                log.exception("gap watcher")

    async def _release(self, sess: Session, timeout: float):
        try:
            async with sess.lock:
                if not sess.buffer or sess.gap_since is None or time.monotonic() - sess.gap_since < timeout:
                    return
                lowest = min(sess.buffer)
                for q in range(sess.next_seq, lowest):
                    sess.given_up.add(q)
                sess.next_seq = lowest
                await self._drain(sess)
        except Exception:
            log.exception("gap release %s", sess.sid)
        finally:
            sess.releasing = False


manager = Manager()
