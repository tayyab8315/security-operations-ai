#!/usr/bin/env bash
# Start all Phase 2 native services after a VM/host restart (no Docker).
# Run as root:  bash scripts/start_services.sh
set -u

echo "== MariaDB (business DB) =="
service mariadb start || true

echo "== PostgreSQL (app DB) =="
service postgresql start || pg_ctlcluster 16 main start || true

echo "== Redis =="
# The packaged systemd unit fails in this VM (status 217/USER); the daemonized
# start below is the verified working method.
redis-cli ping >/dev/null 2>&1 || runuser -u redis -- /usr/bin/redis-server /etc/redis/redis.conf || true

echo "== Qdrant =="
curl -s http://127.0.0.1:6333/healthz >/dev/null 2>&1 || {
  mkdir -p /home/hatch/qdrant_storage
  (cd /home/hatch/qdrant_storage && \
   QDRANT__STORAGE__STORAGE_PATH=/home/hatch/qdrant_storage \
   nohup /home/hatch/bin/qdrant > /home/hatch/qdrant_storage/qdrant.log 2>&1 &)
}

sleep 3
echo "== Status =="
mysqladmin status >/dev/null 2>&1 && echo "MariaDB: up" || echo "MariaDB: DOWN"
pg_lsclusters | grep -q online && echo "PostgreSQL: up" || echo "PostgreSQL: DOWN"
redis-cli ping 2>/dev/null | grep -q PONG && echo "Redis: up" || echo "Redis: DOWN"
curl -s http://127.0.0.1:6333/healthz | grep -q passed && echo "Qdrant: up" || echo "Qdrant: DOWN"

echo
echo "Backend:  cd backend && ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000"
echo "Tests:    cd backend && ../.venv/bin/python -m pytest tests/ -q"
