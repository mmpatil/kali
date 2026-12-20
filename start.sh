#!/usr/bin/env bash
# Starts the backend (port 8000) and the frontend (port 3000).
# The first run installs dependencies; later runs start straight away.
# Stop both with Ctrl+C.
set -euo pipefail
cd "$(dirname "$0")"

command -v python3 >/dev/null || { echo "Python 3.9+ is required (python3 not found)."; exit 1; }
command -v npm >/dev/null || { echo "Node 20+ is required (npm not found)."; exit 1; }

echo "==> Backend"
cd api
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
[ -f .env ] || { cp .env.example .env; echo "Created api/.env (placeholder AI). Edit it to use a real provider."; }
.venv/bin/uvicorn app.main:app --port 8000 --env-file .env &
API_PID=$!
trap 'kill "$API_PID" 2>/dev/null || true' EXIT

echo "==> Frontend"
cd ../web
[ -d node_modules ] || npm install
[ -f .env.local ] || cp .env.example .env.local
echo "==> Open http://localhost:3000"
npm run dev
