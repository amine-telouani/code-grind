#!/usr/bin/env bash
# Starts CodeGrind inside a GitHub Codespace. .devcontainer runs this every time
# the codespace opens; it keeps running in that terminal (Ctrl+C stops it).
set -e
cd "$(dirname "$0")/.."

if python3 -c "import socket, sys; s = socket.socket(); s.settimeout(0.5); sys.exit(0 if s.connect_ex(('127.0.0.1', 5173)) == 0 else 1)"; then
  echo "CodeGrind is already running on port 5173 (see the Ports tab)."
  exit 0
fi

echo "Starting CodeGrind... it opens in a new browser tab. If it doesn't, open the Ports tab and click the globe next to 5173."
exec python3 server.py --no-browser
