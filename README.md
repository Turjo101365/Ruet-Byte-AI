<p align="center">
  <img src="docs/assets/night-watch-logo.png" width="380" alt="Night Watch logo: an owl inside a shield">
</p>

<h1 align="center">Night Watch</h1>

<p align="center">Real-time fraud rule engine: rules in English, decisions in milliseconds</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/tests-58%20passing-2ea44f" alt="58 tests passing">
  <img src="https://img.shields.io/badge/Night%200%20replay-PASS-2ea44f" alt="Night 0 replay PASS">
  <img src="https://img.shields.io/badge/workers-1-informational" alt="single worker">
  <img src="https://img.shields.io/badge/auth-none-lightgrey" alt="no auth">
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license">
</p>

Built for Byte City Bank at the RUET CSE Fest 2K27 AI Hackathon.

## Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Request lifecycle](#request-lifecycle)
- [Decision pipeline](#decision-pipeline)
- [Rule compiler](#rule-compiler)
- [Scoring focus](#scoring-focus)
- [Results](#results)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Reliability](#reliability)
- [Spec ambiguities and clarifications](#spec-ambiguities-and-clarifications)
- [Security and privacy](#security-and-privacy)
- [AI disclosure](#ai-disclosure)
- [Credits](#credits)
- [Team](#team)

## Overview

The bank's risk desk writes its fraud rules in plain English and changes them in the middle of the night. Events reach the service late, doubled and out of order, and every decision moves real Taka. Night Watch is one HTTP service that compiles each English rule into exact rule JSON once. It then puts every session's events back in order and answers each `POST /decide` with a decision, reason codes, matched rules, actions, the balance after and the facts it used.

### Key features

- Language models translate each English rule into exact JSON once, with voting, validation and a cache.
- Each session keeps strict order: a reorder buffer, a gap timeout, stored replies for duplicates and 409 for conflicts.
- Money events follow the official 7 steps: money in, frozen, funds, rules, hold capacity, freeze, apply.
- Every keyword in the Rule Language §2 table works, with strict operators.
- One lock per session, so there is no overspend and no leak between sessions.
- Every `/decide` answers within 7.5 s with a safe fallback, never a 500.
- At boot the service replays Night 0 from cached rules as a self-test.
- The LLM layer is plain `httpx` over 8 providers with circuit breakers, no SDKs.

### Endpoints

| Method and path | Purpose |
|---|---|
| `GET /health` | `{"status":"ok"}` |
| `POST /decide` | One event in, one decision out |
| `GET /demo/sessions`, `GET /demo/sessions/{id}` | Read-only snapshots for the demo dashboard (`balances`, `frozen`, `open_holds`, `history` with `matched_rules`). Only with `ENABLE_DEMO=1`. |
| `POST /guide` | Watchman guide for the dashboard: only the visitor's question goes to a model; returns 503 when no model answers |

There is no authentication on any endpoint, because the grader sends no credentials. All data is synthetic.

## Architecture

```mermaid
flowchart LR
    G[Grader] --> D["POST /decide"]
    D --> V{Validator}
    V -- invalid --> E400["400 error code"]
    V -- valid --> S["Sequencer (per session)"]
    S -- duplicate --> SR["Stored response"]
    S -- "same seq, other payload / stale" --> E409["409"]
    S -- "early seq" --> B["Reorder buffer + gap timeout"]
    B --> T{Event type}
    S -- "next seq" --> T
    T -- "SESSION_START / RULES_UPDATE" --> C["LLM rule compiler (votes + cache)"]
    C --> R1["ACK or 422"]
    T -- ANALYST_VERDICT --> AV["Release / capture / mark payee"]
    T -- money --> P["7-step pipeline"]
    P --> H[("Night history")]
    AV --> H
    H --> F["Facts and features"]
    F --> P
```

| File | Responsibility |
|---|---|
| `app/main.py` | Routes, body cap, 7.5 s safety net, startup self-test, CORS |
| `app/validate.py` | 400 codes: MALFORMED_JSON, MISSING_FIELD, INVALID_FIELD, UNKNOWN_TYPE, UNKNOWN_SESSION, UNKNOWN_ACCOUNT. A 400 changes no state and does not take the seq's turn. |
| `app/session.py` | One `Session` per `session_id` with its own `asyncio.Lock`; strict `seq` order, reorder buffer, gap give-up, stored replies, 409 PAYLOAD_MISMATCH / STALE_SEQ |
| `app/pipeline.py` | Money pipeline (Problem Statement §10.2) and analyst verdicts (release / capture / confirmed-fraud payee) |
| `app/features.py` | Every keyword of the Rule Language §2 table; a missing value is false, booleans are not numbers, NFC + lower-case `contains_any` |
| `app/compiler.py`, `app/prompt.md` | Turns English rule text into validated rule JSON: voting, fact-name guard, cache |
| `app/llm.py` | Raw `httpx` provider calls, breakers, one log line per call |
| `app/rule_cache.json` | Compiled-rule cache, committed, pre-seeded with Night 0 |
| `app/keepalive.py` | In-app self-ping for the Render free tier |
| `app/guide.py` | Watchman guide answers for the dashboard |

## Request lifecycle

Out-of-order wave and a duplicate, in one session:

```mermaid
sequenceDiagram
    participant G as Grader
    participant S as Sequencer
    participant P as Pipeline
    Note over S: next expected seq = 3
    G->>S: seq 4 (arrives first)
    S-->>S: hold seq 4 in the buffer
    G->>S: seq 3
    S->>P: process seq 3
    P-->>S: answer 3 (stored)
    S-->>G: response for seq 3
    S->>P: release and process seq 4
    P-->>S: answer 4 (stored)
    S-->>G: response for seq 4
    G->>S: seq 3 again (duplicate)
    S-->>G: stored response for seq 3, no new effect
```

## Decision pipeline

Every valid, new money event goes through these steps in order (Problem Statement §10.2). The first step that produces a response ends the pipeline, except that steps 5 to 7 always follow step 4.

| # | Step | What it checks | Response if it fires |
|---|---|---|---|
| 1 | Money coming in | Credit event | Credit the amount; APPROVE, `["NONE"]`, no rules |
| 2 | Frozen account | `account_id` is frozen | DECLINE, `["ACCOUNT_FROZEN"]` |
| 3 | Funds | Available balance lower than amount | DECLINE, `["INSUFFICIENT_FUNDS"]` |
| 4 | Rule engine | Live ruleset (Rule Language §1) | Decision, reasons and matched rules from the rules, or the default |
| 5 | Hold capacity | Decision is HOLD and this hour's capacity is used up | APPROVE, `["HOLD_CAPACITY_EXCEEDED"]`, `matched_rules` unchanged |
| 6 | Freeze | Final DECLINE and a matched DECLINE rule has `freeze: true` | `actions: [FREEZE]`, account frozen for the rest of the night |
| 7 | Apply and store | Always | Money effect applied, `balance_after` set, response stored under its seq |

Non-money events skip all steps and get `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`.

## Rule compiler

```mermaid
flowchart TD
    A["Rule text"] --> B{"Cache hit? (SHA-256 of text)"}
    B -- yes --> Z["Rule JSON"]
    B -- no --> C["Parallel votes across providers (COMPILE_VOTES = 3, temperature 0)"]
    C --> D{"2 identical? (COMPILE_EARLY_AGREE)"}
    D -- yes --> V
    D -- no --> E{Majority?}
    E -- yes --> V
    E -- no --> F{"Single valid vote?"}
    F -- yes --> V
    F -- no --> G["Retry with the next voters"]
    G --> V["Schema validation + fact-name guard (unknown fact: one re-ask)"]
    V -- valid --> H["Write to cache"]
    H --> Z
    V -- "no valid vote" --> X["422 COMPILATION_FAILED"]
```

AI translates each rule text once; every decision after that is deterministic code.

- All rules of a ruleset compile in parallel, with a deadline of 6.5 s.
- Output is schema-validated, never executed.
- Agreed answers are cached by SHA-256 of the text in `app/rule_cache.json`, which is committed and pre-seeded with Night 0.
- Providers: Anthropic, OpenAI, Gemini, Groq, OpenRouter, DeepSeek, NVIDIA, XPL (Experiential Labs).
  - A provider is used only if its key and `<PROVIDER>_MODELS` are set.
  - XPL calls always carry the `:free` suffix, so a paid model can never be billed.
  - A model that fails 3 times in a row is skipped for 60 s.
  - Logs hold one line per call (provider, model, ms, ok/error), never keys or prompts.

## Scoring focus

```mermaid
pie showData
    title Marks by dimension (Problem Statement §11)
    "Facts & features" : 18
    "Rule engine" : 14
    "Concurrency" : 12
    "Out-of-order" : 12
    "Consequences (Taka)" : 12
    "Ledger" : 10
    "Idempotency" : 9
    "Validation" : 7
    "Isolation" : 6
```

| Dimension | How we handle it | Covered by |
|---|---|---|
| Facts & features | Every keyword table entry, strict operators, `null` for missing | `tests/test_core.py` (`test_facts_stop_disabled_missing`, `test_operators`) |
| Rule engine | Voted, validated, cached compile; priority order, `stop`, disabled rules, reasons per the clarification | `tests/test_llm.py`, `tests/test_reason_codes.py`, `tests/test_core.py` |
| Concurrency | One lock per session; parallel compile that never stalls other sessions | `tests/test_core.py` (`test_concurrent_no_overspend`), `tests/test_regressions.py` |
| Out-of-order | Reorder buffer, gap timeout, give-up, STALE_SEQ | `tests/test_core.py` (`test_out_of_order_and_gap`), `tests/test_regressions.py` |
| Consequences (Taka) | Rules applied exactly as written; holds, declines and freezes as the desk says | `tests/test_core.py` (`test_hold_fraud_legit_and_payee`, `test_freeze`) |
| Ledger | Available balance, holds, release and capture, internal transfers | `tests/test_core.py` (`test_hold_capacity`, `test_hold_fraud_legit_and_payee`) |
| Idempotency | Stored reply for duplicates; 409 PAYLOAD_MISMATCH | `tests/test_core.py` (`test_duplicates_and_mismatch`) |
| Validation | Six 400 codes, body cap, no state change on 400 | `tests/test_core.py` (`test_validation_codes`), `tests/test_traps.py` |
| Isolation | Separate session state; self-test leaves no sessions behind | `tests/test_core.py` (`test_isolation`), `tests/test_regressions.py` |

## Results

Run locally on Python 3.14 against `uvicorn app.main:app --port 8000 --workers 1`:

| Check | Command | Result |
|---|---|---|
| Unit and integration tests | `python -m pytest -q` | 58 passed, 1 skipped without a provider key |
| Night 0 replay | `python tests/replay.py tests/night0.json http://localhost:8000 --fresh` | 7/7 deliveries match, PASS |
| Load test | `python tests/load_test.py http://localhost:8000` | PASS: 30-transfer burst spent 100000 of 100000 (no overspend); 5 parallel Night 0 replays PASS (no cross-session leak) |
| Fuzz | `python tests/fuzz.py http://localhost:8000 5` | PASS: 5 nights, 123 events (random ooo waves, duplicates, dropped seq) |
| Startup self-test | server log | `SELFTEST PASS` |

The models were chosen by `tools/check_models.py`: each scored 6/6 exact on the Night 0 rules, with p95 under 4 s.

| Provider | Model | p95 |
|---|---|---|
| NVIDIA | `nvidia/nemotron-3.5-bolt-e4b` | 2.2 s |
| NVIDIA | `thinkingmachines/inkling-2-mini` | 3.2 s |
| XPL (free tier only) | `gpt-6-luna` | 3.4 s |

```mermaid
xychart-beta
    title "Rule compile latency, p95 (seconds)"
    x-axis ["nemotron-3.5-bolt-e4b", "inkling-2-mini", "gpt-6-luna"]
    y-axis "seconds" 0 --> 8
    bar [2.2, 3.2, 3.4]
```

The per-request limit is 8 s and the compile deadline is 6.5 s.

## Quick start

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

### Deploy on Render

1. Create a Blueprint from `render.yaml`. It runs one free web service in Singapore with `--workers 1` and health check `/health`.
2. Set the provider keys and `*_MODELS` in the Render dashboard. Every key is declared with `sync: false`; never commit them.
3. Check `https://<your-service>.onrender.com/health` returns `{"status":"ok"}`.
4. Run `python tests/replay.py tests/night0.json https://<your-service>.onrender.com --fresh` and expect PASS.

## Configuration

See `.env.example`; every key is declared in `render.yaml` with `sync: false`. The main ones:

| Var | Default | Meaning |
|---|---|---|
| `<PROVIDER>_API_KEY`, `<PROVIDER>_MODELS` | none | provider key and comma list of models, best first |
| `LLM_TIMEOUT_S` / `LLM_MAX_CONCURRENCY` | `6` / `16` | per-call timeout, global concurrency |
| `COMPILE_VOTES` / `COMPILE_EARLY_AGREE` / `COMPILE_DEADLINE_S` | `3` / `2` / `6.5` | voting |
| `RULE_CACHE` | `app/rule_cache.json` | compiled-rule cache file |
| `SESSION_TTL_HOURS` | `6` | idle sessions dropped after this |
| `ENABLE_DEMO` | `0` | `1` opens read-only `GET /demo/sessions` and `/demo/sessions/{id}` |
| `REASON_MODE` | `all` | `all`: reasons of every matched rule; `final`: only rules with the final decision |
| `DUP_IGNORE_RECEIVED_AT` | `1` | ignore `received_at` when comparing duplicate payloads |

## Reliability

| Layer | What it does |
|---|---|
| Safety net (`app/main.py`) | Every `/decide` answers within 7.5 s and never returns 500. On any internal failure it returns ACK (non-money) or APPROVE with the current `balance_after` (money). |
| Startup self-test | On boot, Night 0 is replayed in-process from cached rules (no LLM); the log shows `SELFTEST PASS`. |
| Limits | Body at most 256 KB, 50 rules per ruleset, 4000 characters per rule text, 16 concurrent LLM calls, 2000 sessions (idle over 6 h dropped) and condition depth 8. All state in memory, one process (`--workers 1`). |
| Keep-alive (Render free tier) | `/health` is pinged every 10 minutes by a GitHub Actions cron (`.github/workflows/keepalive.yml`, secret `RENDER_URL`), a Render cron job (`scripts/ping.py`, env `TARGET_URL`), cron-job.org, and an in-app self-ping (`app/keepalive.py`). |

## Spec ambiguities and clarifications

- **reason_codes with NONE.** Organiser clarification: "When there are multiple reason codes including NONE, there is no need to include NONE." We list every matched rule's reason in evaluation order, de-duplicated, and drop `NONE` when any other reason exists. Details in [docs/CLARIFICATIONS.md](docs/CLARIFICATIONS.md); tests in `tests/test_reason_codes.py`.
- **Duplicates and `received_at`.** `DUP_IGNORE_RECEIVED_AT=1` by default. A redelivery that differs only in `received_at` counts as the same payload and gets the stored reply.
- **Gap policy.** If the next seq has not arrived after `gap_timeout_ms`, every missing seq below the lowest buffered one is given up and processing continues from there. A given-up seq that arrives later gets 409 STALE_SEQ.

## Security and privacy

- There is no authentication, because the grader calls the service without credentials.
- Only rule texts go to language models. Memos, event data and session data are never sent. `POST /guide` sends only the visitor's question.
- Keys live only in environment variables. They are never logged or committed, and the logs never contain prompts.
- Demo endpoints are off by default. `/demo/*` needs `ENABLE_DEMO=1` and is read-only.

## AI disclosure

Built with the help of Claude Code (Anthropic), including ECC and gstack review agents. At runtime, LLMs (see [Results](#results)) translate the English rule texts into rule JSON. Only rule texts are sent to an LLM, never memos or event data.

## Credits

- Logo made in Canva.
- Problem statement, rule language and Night 0 files: RUET CSE Fest 2K27 AI Hackathon organisers.
- License: [MIT](LICENSE).

## Team

Team: Last Call

## Docker

GitHub Actions (`.github/workflows/docker-publish.yml`) builds two images on every push and pushes them to Docker Hub from `main` and from `v*` tags:

| Image | What it runs | Port |
|---|---|---|
| `<dockerhub-user>/nightwatch-api` | the FastAPI service in `app/` | 8000 |
| `<dockerhub-user>/nightwatch-web` | the demo site in `frontend/`, served by nginx | 8080 |

```bash
docker compose up --build                                   # both together; keys come from .env if present
docker run -p 8000:8000 --env-file .env <dockerhub-user>/nightwatch-api
docker run -p 8080:8080 -e API_URL=https://your-api.onrender.com <dockerhub-user>/nightwatch-web
```

The web container forwards `/api/*` to `API_URL` (default `http://api:8000`, the compose service). Model keys (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and the rest) are passed at run time and never copied into the image.
