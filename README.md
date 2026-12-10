# Night Watch — RUET CSE Fest 2K27 AI Hackathon

Real-time fraud rule engine for Byte City Bank. One HTTP service:

- `GET /health` → `{"status":"ok"}`
- `POST /decide` → one event in, one decision out
- `GET /demo/sessions/{id}` → open, read-only snapshot for the demo dashboard (`balances`, `frozen`, `open_holds`, `history`), CORS `*` on `/demo/*` only

No authentication on any endpoint (the grader sends no credentials). All data is synthetic.

## How it works
- **Validator** (`app/validate.py`): 400 error codes (MALFORMED_JSON, MISSING_FIELD, INVALID_FIELD, UNKNOWN_TYPE, UNKNOWN_SESSION, UNKNOWN_ACCOUNT). A 400 changes no state and does not take the seq's turn.
- **Sequencer** (`app/session.py`): one `Session` per `session_id`, each with its own `asyncio.Lock`. Events are processed strictly in `seq` order; out-of-order events wait in a buffer; a missing seq is given up after `gap_timeout_ms`; duplicates return the stored response; 409 PAYLOAD_MISMATCH / STALE_SEQ.
- **Pipeline** (`app/pipeline.py`): money-in, frozen, funds, rule engine, hold capacity, freeze, apply (Problem Statement §10.2), analyst verdicts (release / capture / confirmed-fraud payee).
- **Facts & features** (`app/features.py`): every keyword of the Rule Language §2 table, strict operator semantics (missing → false, booleans are not numbers, NFC + lower-case `contains_any`).
- **Rule compiler** (`app/compiler.py`, `app/prompt.md`): each English rule text is translated to rule JSON by an LLM (3 parallel votes at temperature 0, majority, schema validation, cache by SHA-256 of the text, 6.5 s deadline). 422 COMPILATION_FAILED only as a last resort.
- All state is in memory, single process (`--workers 1`).
- Limits: body 256 KB, ≤50 rules per ruleset, ≤4000 chars per rule text, ≤16 concurrent LLM calls, ≤2000 sessions (idle > 6 h dropped), condition depth ≤8.

## Run locally
```bash
pip install -r requirements-dev.txt
export ANTHROPIC_API_KEY=...        # or OPENAI_API_KEY (+ OPENAI_BASE_URL, OPENAI_MODEL)
uvicorn app.main:app --port 8000 --workers 1
python tests/replay.py tests/night0.json http://localhost:8000 --fresh
python -m pytest -q
```

## Environment variables
| Var | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | – | LLM provider for the rule compiler (first one set is tried first) |
| `LLM_MODEL` | `claude-sonnet-5-5` | Anthropic model |
| `COMPILE_VOTES` | `3` | votes per rule |
| `COMPILE_DEADLINE_S` | `6.5` | compile deadline |
| `REASON_MODE` | `all` | `all`: reasons of every matched rule; `final`: only rules with the final decision |
| `DUP_IGNORE_RECEIVED_AT` | `1` | ignore `received_at` when comparing duplicate payloads |

## Keep-alive (Render free tier)
`/health` is pinged every 10 minutes by: a GitHub Actions cron (`.github/workflows/keepalive.yml`, secret `RENDER_URL`), a Render cron job (`scripts/ping.py`, env `TARGET_URL`), cron-job.org, and an in-app self-ping (`app/keepalive.py`).

## AI disclosure
Built with the help of Claude Code (Anthropic). At runtime an LLM (Anthropic Claude, or an OpenAI-compatible model) translates the English rule texts into rule JSON. Only rule texts are sent to the LLM — never memos or event data.
