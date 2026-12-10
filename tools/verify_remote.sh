#!/usr/bin/env bash
# usage: tools/verify_remote.sh BASE_URL   -> runs every end-to-end check, prints REMOTE OK or what failed
set -u
BASE="${1:?usage: tools/verify_remote.sh BASE_URL}"
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"; [ -x .venv/Scripts/python ] && PY=.venv/Scripts/python; [ -x .venv/bin/python ] && PY=.venv/bin/python
FAILED=()
run() { local name="$1"; shift; echo "== $name"; if "$@"; then echo "   ok"; else echo "   FAILED"; FAILED+=("$name"); fi; }

run health  sh -c "curl -sf --max-time 90 '$BASE/health' | grep -q '\"ok\"'"
for n in tests/night0.json tests/night_custom1.json; do
  [ -f "$n" ] && run "replay $(basename "$n")" "$PY" tests/replay.py "$n" "$BASE" --fresh
done
run load  "$PY" tests/load_test.py "$BASE"
run fuzz  "$PY" tests/fuzz.py "$BASE" 3

if [ ${#FAILED[@]} -eq 0 ]; then echo "REMOTE OK"; else echo "REMOTE FAILED: ${FAILED[*]}"; exit 1; fi
