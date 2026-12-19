#!/bin/bash
# Starts the hub (if not already running) and opens it in the browser.
DIR="$(cd "$(dirname "$0")" && pwd)"
if ! /usr/bin/curl -s -m 2 http://127.0.0.1:8765/api/ping >/dev/null; then
  PY=/opt/homebrew/bin/python3; [ -x "$PY" ] || PY=/usr/local/bin/python3
  nohup "$PY" "$DIR/hub.py" >"$DIR/hub.log" 2>&1 &
  for i in $(seq 1 20); do /usr/bin/curl -s -m 1 http://127.0.0.1:8765/api/ping >/dev/null && break; sleep 0.3; done
fi
/usr/bin/open http://127.0.0.1:8765/
