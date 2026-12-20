#!/usr/bin/env bash
# Starts CodeGrind inside a GitHub Codespace.
#   --background  start it detached (used by postStartCommand, so the app runs as soon as
#                 the codespace starts, even with no editor open, e.g. from the desktop shortcut)
#   (no flag)     used when an editor attaches: shows status and the server log
cd "$(dirname "$0")/.."
LOG=/tmp/codegrind.log

running() {
  python3 -c "import socket, sys; s = socket.socket(); s.settimeout(0.5); sys.exit(0 if s.connect_ex(('127.0.0.1', 5173)) == 0 else 1)"
}

if [ "$1" = "--background" ]; then
  if running; then echo "CodeGrind is already running."; exit 0; fi
  setsid nohup python3 server.py --no-browser >> "$LOG" 2>&1 < /dev/null &
  for _ in $(seq 1 20); do running && { echo "CodeGrind started on port 5173."; exit 0; }; sleep 0.5; done
  echo "CodeGrind did not start; see $LOG"; exit 1
fi

if ! running; then
  echo "Starting CodeGrind..."
  setsid nohup python3 server.py --no-browser >> "$LOG" 2>&1 < /dev/null &
  sleep 1
fi
echo "CodeGrind is running. It opens in a new browser tab; if it doesn't, open the Ports tab and click the globe next to 5173."
echo "Server log ($LOG), Ctrl+C to close this view (the app keeps running):"
exec tail -n 20 -f "$LOG"
