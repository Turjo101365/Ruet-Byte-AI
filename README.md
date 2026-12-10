<p align="center"><img src="docs/assets/night-watch-logo.png" width="420" alt="Night Watch logo: a shield with a watching eye"></p>

# Night Watch — RUET CSE Fest 2K27 AI Hackathon

Real-time fraud rule engine for Byte City Bank. One HTTP service:

- `GET /health` → `{"status":"ok"}`
- `POST /decide` → one event in, one decision out
- `GET /demo/sessions` and `GET /demo/sessions/{id}` (only with `ENABLE_DEMO=1`) → open, read-only snapshots for the demo dashboard (`balances`, `frozen`, `open_holds`, `history` with `matched_rules`), CORS `*` on `/demo/*` only

No authentication on any endpoint (the grader sends no credentials). All data is synthetic.

## How it works
- **Validator** (`app/validate.py`): 400 error codes (MALFORMED_JSON, MISSING_FIELD, INVALID_FIELD, UNKNOWN_TYPE, UNKNOWN_SESSION, UNKNOWN_ACCOUNT). A 400 changes no state and does not take the seq's turn.
- **Sequencer** (`app/session.py`): one `Session` per `session_id`, each with its own `asyncio.Lock`. Events are processed strictly in `seq` order; out-of-order events wait in a buffer; a missing seq is given up after `gap_timeout_ms`; duplicates return the stored response; 409 PAYLOAD_MISMATCH / STALE_SEQ.
- **Pipeline** (`app/pipeline.py`): money-in, frozen, funds, rule engine, hold capacity, freeze, apply (Problem Statement §10.2), analyst verdicts (release / capture / confirmed-fraud payee).
- **Facts & features** (`app/features.py`): every keyword of the Rule Language §2 table, strict operator semantics (missing → false, booleans are not numbers, NFC + lower-case `contains_any`).
- **Rule compiler** (`app/compiler.py`, `app/prompt.md`): each English rule text is translated to rule JSON by an LLM. All rules compile in parallel; each gets `COMPILE_VOTES` (3) votes at temperature 0, spread round-robin across providers. As soon as `COMPILE_EARLY_AGREE` (2) votes give identical canonical JSON, the rest are cancelled. Otherwise: majority, then a single valid vote, then one retry with the next voters. Fact names outside the keyword table trigger one re-ask. Output is schema-validated, never executed. Agreed answers are cached by SHA-256 of the text (`app/rule_cache.json`, committed, pre-seeded with Night 0). Deadline 6.5 s. 422 COMPILATION_FAILED only when no valid vote exists.
- **LLM layer** (`app/llm.py`): raw `httpx`, no SDKs. Providers: Anthropic, OpenAI, Gemini, Groq, OpenRouter, DeepSeek, NVIDIA, XPL (Experiential Labs). A provider is used only if its key and `<PROVIDER>_MODELS` are set. XPL calls always carry the `:free` suffix, so a paid model can never be billed. A model failing 3 times in a row is skipped for 60 s. Logs one line per call (provider, model, ms, ok/error), never keys or prompts.
- **Safety net** (`app/main.py`): every `/decide` answers within 7.5 s and never 500s; on any internal failure it returns ACK (non-money) or APPROVE with the current `balance_after` (money).
- **Startup self-test**: on boot, Night 0 is replayed in-process from cached rules (no LLM) and the log shows `SELFTEST PASS`.
- All state is in memory, single process (`--workers 1`).
- Limits: body 256 KB, ≤50 rules per ruleset, ≤4000 chars per rule text, ≤16 concurrent LLM calls, ≤2000 sessions (idle > 6 h dropped), condition depth ≤8.

## Run locally
```bash
pip install -r requirements.txt
cp .env.example .env                  # fill in at least one provider key + its *_MODELS
python tools/check_models.py --write  # list models, benchmark on Night 0, write the passing ones to .env
uvicorn app.main:app --port 8000 --workers 1
python tests/replay.py tests/night0.json http://localhost:8000 --fresh   # prints PASS
python -m pytest -q
python tests/load_test.py http://localhost:8000    # 5 parallel nights + 30-transfer burst
python tests/fuzz.py http://localhost:8000 5       # random ooo waves, duplicates, dropped seq
```

## Test results (local, Python 3.14)
- `pytest`: 32 passed (validation codes, 409s, 422, gap timeout, concurrency, isolation, holds/verdicts, freeze, hold capacity, facts, operators, LLM voting, circuit breaker, safety net, demo gating).
- Night 0 replay: 7/7, PASS. Load test: PASS (no overspend, no cross-session leak, all < 8 s). Fuzz: PASS.

## Models used
Chosen by `tools/check_models.py` (6/6 exact on the Night 0 rules, p95 < 4 s):
- NVIDIA: `nvidia/nemotron-3.5-bolt-e4b` (p95 2.2 s), `thinkingmachines/inkling-2-mini` (p95 3.2 s)
- XPL (free tier only): `gpt-6-luna` (p95 3.4 s)

## Environment variables
See `.env.example` (every key is declared in `render.yaml` with `sync: false`). Main ones:
| Var | Default | Meaning |
|---|---|---|
| `<PROVIDER>_API_KEY`, `<PROVIDER>_MODELS` | – | provider key and comma list of models, best first |
| `LLM_TIMEOUT_S` / `LLM_MAX_CONCURRENCY` | `6` / `16` | per-call timeout, global concurrency |
| `COMPILE_VOTES` / `COMPILE_EARLY_AGREE` / `COMPILE_DEADLINE_S` | `3` / `2` / `6.5` | voting |
| `RULE_CACHE` | `app/rule_cache.json` | compiled-rule cache file |
| `SESSION_TTL_HOURS` | `6` | idle sessions dropped after this |
| `ENABLE_DEMO` | `0` | `1` opens read-only `GET /demo/sessions` and `/demo/sessions/{id}` |
| `REASON_MODE` | `all` | `all`: reasons of every matched rule; `final`: only rules with the final decision |
| `DUP_IGNORE_RECEIVED_AT` | `1` | ignore `received_at` when comparing duplicate payloads |

## Keep-alive (Render free tier)
`/health` is pinged every 10 minutes by: a GitHub Actions cron (`.github/workflows/keepalive.yml`, secret `RENDER_URL`), a Render cron job (`scripts/ping.py`, env `TARGET_URL`), cron-job.org, and an in-app self-ping (`app/keepalive.py`).

## Spec ambiguities

- **reason_codes with NONE.** Organiser clarification: "When there are multiple reason codes including NONE, there is no need to include NONE." We list every matched rule's reason in evaluation order, de-duplicated, and drop `NONE` when any other reason exists. Details in [docs/CLARIFICATIONS.md](docs/CLARIFICATIONS.md); tests in `tests/test_reason_codes.py`.

## AI disclosure
Built with the help of Claude Code (Anthropic), including ECC and gstack review agents. At runtime, LLMs (see Models used) translate the English rule texts into rule JSON. Only rule texts are sent to an LLM, never memos or event data.
