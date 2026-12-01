#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p storage/private .codespaces-data
python -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r backend/requirements.txt
(cd frontend && npm ci && npm run build)
.venv/bin/python .devcontainer/provision.py env
echo "Dependencies installed. See docs/codespaces.md for the database and secrets."
