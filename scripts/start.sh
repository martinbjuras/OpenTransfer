#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -d ".venv" ]; then
  echo "Creating Python virtual environment..."
  python3 -m venv .venv
  .venv/bin/pip install -e .
fi

if [ ! -f "backend/opentransfer/static/index.html" ]; then
  echo "Building frontend..."
  npm --prefix frontend install
  npm --prefix frontend run build
fi

exec .venv/bin/opentransfer "$@"
