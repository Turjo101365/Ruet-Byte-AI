# Night Watch — Architecture

## 1. Overview
```
Grader ──HTTPS──► Render (1 instance, uvicorn --workers 1)
                    │
                    ├─ GET  /health ─► {"status":"ok"}
                    └─ POST /decide
                         │
                 [1] Validator ──400──► {"error": CODE}     (not stored, no turn)
                         │
                 [2] Sequencer (per session, asyncio.Lock)
                         ├─ seq answered?   same payload → stored response
                         │                  different    → 409 PAYLOAD_MISMATCH
                         ├─ seq given up?   → 409 STALE_SEQ
                         ├─ seq == next     → process, then drain buffer
                         └─ seq  > next     → buffer + await Future (gap timer)
                         │
                 [3] Processor (strict seq order)
                         ├─ SESSION_START / RULES_UPDATE → Compiler → ACK | 422
                         ├─ ANALYST_VERDICT → release / capture / mark payee → ACK
                         ├─ other non-money → ACK
                         └─ money → Pipeline §10.2
                                     1 money-in credit
                                     2 frozen → DECLINE ACCOUNT_FROZEN
                                     3 funds  → DECLINE INSUFFICIENT_FUNDS
                                     4 rules  → Evaluator(facts, features)
                                     5 hold capacity
                                     6 freeze
                                     7 apply money, store response
                         │
                 [4] History append (every processed valid event)

Frontend (separate Render static site) ──► only for the demo video; never on the grading path
Keep-alive: GitHub Action cron + cron-job.org + in-app self-ping ──► GET /health
```

## 2. Modules
| File | Responsibility |
|---|---|
| `app/main.py` | FastAPI routes, JSON parsing, error mapping |
| `app/validate.py` | Schemas per event type → MISSING_FIELD / INVALID_FIELD / UNKNOWN_* |
| `app/session.py` | `Session` state, sequencer, reorder buffer, gap timer |
| `app/pipeline.py` | Money pipeline, ledger, holds, verdicts, freeze, response building |
| `app/features.py` | Keyword table: features, built-in facts, operators, evaluator (done) |
| `app/compiler.py` | English → rule JSON (LLM, votes, validation, cache) |
| `app/prompt.md` | Compiler system prompt: §1 language + §1.7 conventions + §2 keyword table + Night 0 example |
| `app/keepalive.py` | Background self-ping |
| `tests/replay.py` | Replays a night JSON with its waves and diffs every field |
| `tests/nights/*.json` | Our own trap nights |

## 3. Session state (one per `session_id`, never shared)
```python
class Session:
    config: dict                 # night_start/end, hold_capacity_per_hour, gap_timeout_ms
    accounts: set[str]
    avail: dict[str, int]        # available balance
    frozen: set[str]
    holds: dict[int, Hold]       # seq -> {account, amount, rail, cp_account, open}
    hold_used: dict[int, int]    # dhaka hour bucket -> holds used
    fraud_payees: set[str]
    rules: list | None           # compiled live ruleset (None after failed SESSION_START)
    default: dict
    history: list[(t, event)]    # valid, non-duplicate, processed, seq order
    events: dict[int, dict]      # seq -> event (for verdict lookups)
    responses: dict[int, (status, body, payload_hash)]
    given_up: set[int]
    next_seq: int
    buffer: dict[int, (event, Future)]
    gap_since: float | None
    lock: asyncio.Lock
```
Global: `sessions: dict[str, Session]`. Several nights run at once, each with its own lock, so there is no cross-talk.

## 4. Sequencer algorithm
```
on valid event e (seq s):
  async with S.lock:
    if s in responses: return stored (or 409 PAYLOAD_MISMATCH)
    if s in given_up or s < next_seq: return 409 STALE_SEQ
    if s in buffer: (same payload) await the same Future, else 409 PAYLOAD_MISMATCH
    buffer[s] = (e, fut); await drain()
  return await asyncio.wait_for(fut, 7.5)

drain():
  while next_seq in buffer: process(buffer.pop(next_seq)); next_seq += 1
  gap_since = now if buffer else None

gap watcher (50 ms tick per session):
  if gap_since and now - gap_since >= gap_timeout_ms:
      lowest = min(buffer); given_up |= range(next_seq, lowest); next_seq = lowest; drain()
```
Processing runs inside the lock, so money ops on the same account can never interleave. That covers concurrency and the ledger.

## 5. Decision combination (config flag)
```
matched = [rules that matched, in eval order, stopping after a matched stop rule]
if no match: decision, reasons = default.decision, [default.reason]
else: decision = max severity; reasons = dedupe([r.reason for r in matched if r.reason != NONE]) or ["NONE"]
```

## 6. Compiler
- One LLM call per rule, all in parallel, temperature 0, 3 votes, majority on canonical JSON.
- Validate decision/reason enums, operators, list values. Unknown fact names are allowed (they read missing).
- Cache by sha256(text) in memory + `rule_cache.json` (identical texts across nights cost 0 ms).
- Deadline 6.5 s. With no valid vote → 422 (last resort).

## 7. Responses
- Non-money: `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`
- Money: plus `balance_after`, `explanation`, and `facts` (only if step 4 was reached).
- Facts = every built-in fact and feature read by any **enabled** rule. Missing → `null`. No `event.*`.
