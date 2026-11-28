#!/usr/bin/env bash
# One command: backend on :8000, dashboard on :5173. Ctrl-C stops both.
#   ./run.sh          real data (needs .env and a Robinhood sign-in)
#   ./run.sh --demo   scripted sample data, no accounts
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$ROOT/backend/.venv/bin/python"
URL="http://localhost:5173"

if [ ! -x "$PY" ] || [ ! -d "$ROOT/frontend/node_modules" ]; then
  echo "Not set up yet. Run:" >&2
  echo "  python3 -m venv backend/.venv && backend/.venv/bin/pip install -e 'backend[dev]' && (cd frontend && npm install)" >&2
  exit 1
fi

for port in 8000 5173; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is already in use. Stop whatever is using it and try again." >&2
    exit 1
  fi
done

pids=()
cleanup() {
  trap '' INT TERM EXIT
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null; done
  for pid in "${pids[@]}"; do wait "$pid" 2>/dev/null; done
}
trap 'exit 130' INT
trap 'exit 143' TERM
trap cleanup EXIT

(cd "$ROOT/backend" && exec "$PY" -m mytrader "$@") &
pids+=($!)
(cd "$ROOT/frontend" && exec ./node_modules/.bin/vite --strictPort) &
pids+=($!)

echo "myTrader: $URL   (Ctrl-C to stop)"

# Stop if either process exits.
while kill -0 "${pids[0]}" 2>/dev/null && kill -0 "${pids[1]}" 2>/dev/null; do
  sleep 1
done
echo "A process exited; stopping." >&2
exit 1
