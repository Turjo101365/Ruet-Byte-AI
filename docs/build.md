# Night Watch — Build & Deploy Guide

## 1. Stack
Python 3.12 · FastAPI · uvicorn (1 worker) · httpx · in-memory state · Render (free web service).

## 2. Repo layout
```
nightwatch/
├─ app/
│  ├─ main.py  validate.py  session.py  pipeline.py
│  ├─ features.py        # done: keyword table, operators, evaluator
│  ├─ compiler.py  prompt.md
│  └─ keepalive.py       # self-ping (§6)
├─ tests/  replay.py  night0.json  nights/*.json
├─ docs/   plan.md architecture.md security.md build.md TRAPS.md
├─ .github/workflows/keepalive.yml
├─ requirements.txt  render.yaml  README.md  .gitignore
└─ frontend/             # teammate's dashboard → separate Render static site
```

`requirements.txt`
```
fastapi==0.115.*
uvicorn[standard]==0.32.*
httpx==0.27.*
```

## 3. Build order (each step has a test before moving on)
1. `/health` + `/decide` returning ACK → **deploy to Render immediately**.
2. `validate.py`: every 400 code. Test one bad event per code.
3. `session.py`: sequencer + buffer + gap watcher + duplicates. Test: send seq 1,2,4,3; send dupes; drop one seq.
4. `pipeline.py`: steps 1–7, verdicts, freeze, hold capacity. Test: balances reconcile.
5. Wire in `features.py` + the evaluator. Test the Night 0 seq 6 facts: `{mins_since_sim_swap:15, is_new:true, out_count_10m:0, failed_logins_45m:2}`.
6. `compiler.py` + `prompt.md`. Test: Night 0 R-1 and R-2 texts → exactly the JSON on Rule Language p.8.
7. `tests/replay.py` on Night 0 → 0 diffs. Then the trap nights.

## 4. Claude Code prompts (use in order)
1. *"Read docs/*.md and the 2 PDFs in /docs. Implement app/validate.py and app/session.py per architecture.md §3–4. Write pytest tests."*
2. *"Implement app/pipeline.py per Problem Statement §10 and architecture.md §5. Use app/features.py for facts. Tests for each trap in docs/TRAPS.md."*
3. *"Write app/prompt.md (full §1 language, §1.7 conventions, the whole §2 keyword table, the Night 0 example) and app/compiler.py per architecture.md §6."*
4. *"Write tests/replay.py: load a night JSON, send its deliveries to BASE_URL, sending 'ooo' waves concurrently in their listed order with ≤100 ms stagger, and diff status + every body field except explanation. Print a per-dimension summary."*

## 5. Local run
```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...        # or OPENAI_API_KEY (+ OPENAI_BASE_URL)
uvicorn app.main:app --port 8000 --workers 1
python tests/replay.py tests/night0.json http://localhost:8000
```

## 6. Render deployment + keep-alive (free tier)

### 6.1 Why keep-alive matters
A Render free web service **sleeps after 15 min with no inbound traffic**. Waking it takes ~50 s. That is fine for the first `/health` (90 s allowed), but the instance can also restart, and **a restart wipes every in-memory night**. We ping `/health` **every 10 minutes from three independent sources**, so one failure never puts it to sleep.

> If anyone on the team can spend $7, switch to the **Starter** plan for 10–14 Dec. It never sleeps and is the safest option. Free still works with the setup below.

### 6.2 `render.yaml`
```yaml
services:
  - type: web
    name: nightwatch
    runtime: python
    plan: free
    region: singapore            # closest to Bangladesh
    buildCommand: pip install -r requirements.txt
    startCommand: uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --timeout-keep-alive 75
    healthCheckPath: /health
    autoDeploy: true             # set to false right after submission
    envVars:
      - key: ANTHROPIC_API_KEY
        sync: false
      - key: PYTHON_VERSION
        value: 3.12.7
```

### 6.3 Layer 1: GitHub Actions cron (every 10 min)
`.github/workflows/keepalive.yml`, plus a repo secret `RENDER_URL` = `https://nightwatch-xxxx.onrender.com`.
GitHub can delay scheduled runs by several minutes, so this is a backup, not the only source.
See the file shipped alongside this doc.

### 6.4 Layer 2: cron-job.org (primary, most punctual)
1. Sign up free at cron-job.org → **Create cronjob**.
2. URL: `https://nightwatch-xxxx.onrender.com/health`, schedule **every 10 minutes** (or 5 for extra safety).
3. Enable "notify on failure" → you get an email if the service goes down.
(UptimeRobot, a free 5-min HTTP monitor, works the same way and adds an uptime dashboard.)

### 6.5 Layer 3: in-app self-ping (`app/keepalive.py`)
While the app is awake, it pings its own public URL every 10 min. Render sets `RENDER_EXTERNAL_URL` automatically.
See `keepalive.py` shipped alongside. Wire it in `main.py`:
```python
from contextlib import asynccontextmanager
from .keepalive import start_keepalive

@asynccontextmanager
async def lifespan(app):
    task = start_keepalive()
    yield
    task.cancel()

app = FastAPI(lifespan=lifespan)

@app.get("/health")
async def health():
    return {"status": "ok"}
```

### 6.6 Deploy steps
1. Push the repo → Render **New → Blueprint** (uses render.yaml), or **New → Web Service**.
2. Set `ANTHROPIC_API_KEY` in Environment.
3. Check `curl https://<app>.onrender.com/health`.
4. Add the `RENDER_URL` secret in GitHub → run the workflow once manually (**Actions → keepalive → Run workflow**).
5. Create the cron-job.org job.
6. Replay Night 0 against the public URL.

### 6.7 After 9:50 PM submission
- Render → Settings → **Auto-Deploy: Off**. No pushes until 14 Dec 10 PM.
- Keep all three keep-alive layers running until **14 Dec 10 PM**.
- Check the cron-job.org history and Render logs a few times a day.

## 7. Frontend (teammate)
- Deploy as a **Render Static Site** (free, never sleeps, separate from the API).
- Use: replay Night 0 visually for the video (timeline, decisions, balances).
- **No login screen.** Opens straight into the demo.
- Calls `/decide` with a fresh test `session_id` (e.g. `DEMO-<random>`) to replay Night 0 live, and reads open `GET /demo/sessions/{id}` for balances/history (security.md §4).
- Set the backend URL via env `VITE_API_URL` / `NEXT_PUBLIC_API_URL`.

## 8. Video (2–3 min, record at 9:35)
1. Problem in 15 s. 2. Architecture diagram. 3. Rule compiler: English → JSON live. 4. Replay Night 0, 0 diffs. 5. Out-of-order + duplicates demo. 6. Reliability: single worker, locks, keep-alive.
