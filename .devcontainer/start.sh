#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p .codespaces-data storage/private
if [ ! -x .venv/bin/python ] || [ ! -f frontend/dist/index.html ]; then
  bash .devcontainer/setup.sh
fi
.venv/bin/python .devcontainer/provision.py env
sudo service mariadb start
sudo service postgresql start
sudo service redis-server start
if ! curl -fsS http://127.0.0.1:6333/healthz >/dev/null 2>&1; then
  mkdir -p .codespaces-data/qdrant
  QDRANT__SERVICE__HOST=127.0.0.1 \
  QDRANT__STORAGE__STORAGE_PATH="$PWD/.codespaces-data/qdrant" \
  QDRANT__STORAGE__SNAPSHOTS_PATH="$PWD/.codespaces-data/qdrant-snapshots" \
  nohup qdrant >.codespaces-data/qdrant.log 2>&1 </dev/null &
fi
for i in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:6333/healthz >/dev/null 2>&1; then break; fi
  sleep 1
done
curl -fsS http://127.0.0.1:6333/healthz >/dev/null
redis-cli ping | grep -qx PONG
# Do not launch against an empty or partially restored database.
if [ ! -f storage/private/a_ashfaque.sql ]; then
  echo "Upload the reviewed a_ashfaque.sql into storage/private/ (never commit it)."
  echo "Then run: bash .devcontainer/start.sh"
  exit 0
fi
.venv/bin/python .devcontainer/provision.py databases
(cd backend && ../.venv/bin/alembic upgrade head)
.venv/bin/python scripts/seed_admin.py
if curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1; then
  echo "An application is already responding on port 8000. Restart it after code changes."
else
  (cd backend && nohup ../.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 \
    >../.codespaces-data/backend.log 2>&1 </dev/null &)
fi
for i in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1; then break; fi
  sleep 1
done
curl -fsS http://127.0.0.1:8000/health
echo
curl -fsS http://127.0.0.1:8000/ready
echo
echo "Open private port 8000 in the Codespaces Ports tab."
echo "Login credentials: .local_admin_credentials.txt (do not share or commit)."
