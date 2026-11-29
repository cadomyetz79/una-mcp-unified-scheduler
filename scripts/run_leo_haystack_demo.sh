#!/usr/bin/env bash
# One-command, read-only, synthetic Leo + protected MCP + Haystack lab.
# Starts an isolated local Haystack service, then the existing Leo gateway.
# Does not modify the RAGFlow lab, enroll a student, or change Git branches.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SERVICE="$ROOT/research/haystack_lab"
GATEWAY_PY="$ROOT/.venv/bin/python"
HAYSTACK_VENV="$HOME/leo-research-evaluations/haystack-service-venv"
HOST="127.0.0.1"
PORT="18087"

if [[ ! -x "$GATEWAY_PY" ]]; then
  echo "Missing existing Leo .venv Python in $ROOT" >&2
  exit 1
fi
if [[ ! -f "$SERVICE/main.py" ]]; then
  echo "Missing synthetic Haystack lab service files." >&2
  exit 1
fi

mkdir -p "$(dirname "$HAYSTACK_VENV")"
if [[ ! -x "$HAYSTACK_VENV/bin/python" ]]; then
  python3.12 -m venv "$HAYSTACK_VENV"
fi
if ! "$HAYSTACK_VENV/bin/python" -c \
  'from importlib.metadata import version; assert version("haystack-ai") == "3.2.0"; import uvicorn, fastapi' \
  >/dev/null 2>&1; then
  echo "Installing isolated, pinned synthetic Haystack service dependencies..."
  "$HAYSTACK_VENV/bin/python" -m pip install \
    -r "$SERVICE/requirements.txt"
fi

echo "Starting opt-in localhost-only Haystack service on $HOST:$PORT"
(
  export UNA_SYNTHETIC_ACADEMIC_DEMO=1
  export UNA_SYNTHETIC_TENANT=11111111-1111-4111-8111-111111111111
  exec "$HAYSTACK_VENV/bin/python" -m uvicorn \
    main:app \
    --app-dir "$SERVICE" \
    --host "$HOST" \
    --port "$PORT" \
    --no-access-log
) &
SERVICE_PID=$!

cleanup() {
  kill "$SERVICE_PID" 2>/dev/null || true
  wait "$SERVICE_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

HEALTHY=0
for _ in $(seq 1 60); do
  if ! kill -0 "$SERVICE_PID" 2>/dev/null; then
    echo "Haystack service exited during startup." >&2
    exit 1
  fi
  if curl -fsS --max-time 2 "http://$HOST:$PORT/health" 2>/dev/null \
    | grep -q '"synthetic_only":true'; then
    HEALTHY=1
    break
  fi
  sleep 1
done
if [[ "$HEALTHY" != 1 ]]; then
  echo "Haystack service did not report a healthy synthetic endpoint." >&2
  exit 1
fi

echo "Haystack service is ready. Leo will perform live public/ACL canaries."
echo "The RAGFlow demo is not modified or required by this opt-in run."
cd "$ROOT"
"$GATEWAY_PY" scripts/leo_live_ragflow_manual_demo.py \
  --policy-backend haystack \
  --haystack-url "http://$HOST:$PORT"
