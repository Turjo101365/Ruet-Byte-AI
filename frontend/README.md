# Night Watch — demo dashboard

Frontend for the demo video only. It is never on the grading path (the grader calls the backend's `/decide` directly).

- **Overview**: what the service does and the request path.
- **Live replay**: sends `tests/night0.json` to the real backend with a fresh `DEMO-…` session (out-of-order wave included) and checks every graded field.
- **Inspector**: reads `GET /demo/sessions/{id}` (balances, open holds, freezes, history).

## Run locally
```bash
# terminal 1 (repo root)
pip install -r requirements.txt
uvicorn app.main:app --port 8000 --workers 1
# terminal 2
cd frontend && npm install && npm run dev   # http://localhost:5173
```
In development `/api/*` is proxied to `http://localhost:8000` (override with `BACKEND_URL`).
For a deployed build set `VITE_API_URL` to the backend URL.
