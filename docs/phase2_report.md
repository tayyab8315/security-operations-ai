# Phase 2 Report — Core Infrastructure

**Project:** Enterprise Security Company AI Assistant
**Date:** 2026-11-30
**Status:** Complete against the Phase 2 exit criteria (spec §20), with two honestly declared gaps: no OpenRouter API key is provisioned yet, and Qdrant runs as a user-level binary (not a system service) in this VM.

All services run **natively** (no Docker), per spec §19.

## 1. What was installed

| Component | Version | Method |
|---|---|---|
| MariaDB (business DB, from Phase 1) | 10.11.14 | apt `mariadb-server` |
| PostgreSQL (application DB) | 16.15 | apt `postgresql` |
| Redis | 7.0.15 | apt `redis-server` |
| Qdrant | 1.12.5 | official static binary from GitHub releases, installed at `~/bin/qdrant`, storage at `~/qdrant_storage` |
| Python | 3.12.3 | system, project venv at `.venv/` |
| FastAPI / Uvicorn | 0.165.0 / 0.55.0 | pip (pinned in `backend/requirements.txt`) |
| SQLAlchemy / Alembic | 2.1.9 / 1.20.1 | pip |
| PyMySQL (MariaDB driver) | 1.2.4 | pip |
| psycopg (PostgreSQL driver) | 3.3.9 | pip |
| PyJWT / bcrypt | 2.15.1 / 5.0.0 | pip |
| pytest | 9.2.0 | pip |

Full pinned dependency list: `backend/requirements.txt` (pip freeze of the project venv, 40 packages).

## 2. Services — running and verified

Verified live at the end of Phase 2 (real server smoke test, `GET /ready`):

```json
{"status":"ready","checks":{
  "app_db":{"status":"up"},
  "business_db":{"status":"up","version":"10.11.14-MariaDB","tables":101},
  "redis":{"status":"up"},
  "qdrant":{"status":"up","version":"1.12.5"},
  "llm_gateway":{"status":"not_configured","reason":"OPENROUTER_API_KEY is not set"}}}
```

- **Business DB:** MariaDB database `a_ashfaque_dev` (isolated restore of the original dump, Phase 1). The application connects as **`secapp_ro`** (see §3).
- **Application DB:** PostgreSQL database `security_assistant_app`, user `secapp_app`. Alembic migration `0001_phase2_initial` applied; tables: `users_app`, `role_permissions_app`, `audit_log` (+ `alembic_version`). Seeded: 1 admin user, 44 role→permission rows (admin 1 wildcard, dispatcher 24, guard 12, client 7).
- **Redis:** running (PING → PONG). Note: the packaged systemd unit fails in this VM (`status 217/USER`); Redis is started daemonized as the `redis` user — the exact working command is in `scripts/start_services.sh`.
- **Qdrant:** running, `/healthz` passes, REST on 6333 / gRPC on 6334. It is a user-level process in this VM, not a systemd service; restart command is in the script below.

## 3. Read-only proof (business database)

Grants for the application account are exactly:

```
GRANT USAGE ON *.* TO 'secapp_ro'@'localhost'
GRANT SELECT ON `a_ashfaque_dev`.* TO 'secapp_ro'@'localhost'
```

Verified against the real server (and continuously by `backend/tests/test_business_db_readonly.py`):

- `SELECT COUNT(*) FROM users` → **7** (works)
- `INSERT` → `ERROR 1142 (42000): INSERT command denied to user 'secapp_ro'@'localhost'`
- `UPDATE` → `ERROR 1142: UPDATE command denied`
- `DELETE` → `ERROR 1142: DELETE command denied`
- `CREATE TABLE` → `ERROR 1142: CREATE command denied`
- `DROP` / `ALTER` → denied (covered by tests)

## 4. Backend (spec §18 structure)

`backend/app/` contains all §18 packages. Real, working Phase 2 code:

- `core/` — pydantic-settings config (env-driven, no secret defaults), JSON structured logging, typed errors, Redis client, Qdrant health client (proxy-bypassing: internal services never use the egress proxy).
- `database/` — app-DB ORM models + session wiring; business-DB adapter (MariaDB via SQLAlchemy + PyMySQL, tested adapter; other dialects explicitly not yet implemented).
- `auth/` — bcrypt password hashing, JWT issue/verify, login router (`POST /api/auth/login`), current-user + `require_role` dependencies, and the permission model: RBAC table groups per role (admin/dispatcher/guard/client) **plus** catalog-driven column rules from `docs/schema_catalog.json` — credential/token columns are hard-denied for **all** roles including admin; catalog-sensitive columns are admin-only; unknown tables/roles fail closed.
- `monitoring/` — audit service writing `audit_log` rows for login success/failure and every denied permission check.
- `llm/` — OpenRouter gateway: per-task configurable models (routing/planning/sql/rag/verification/response), provider allowlist, timeout + bounded retry, structured-output helper, and a config check that reports a missing key **without any network call and without fake completions**.
- `main.py` — app factory, `/health`, `/ready`, `/api/auth/me`, uniform error envelope.

Future-phase packages (`workflows`, `schema_catalog`, `semantic_layer`, `text_to_sql`, `execution`, `ingestion`, `rag`, `analysis`, `memory`, `admin`) exist with docstrings stating their phase — no fake functionality.

Secrets live only in `.env` (chmod 600) and `.local_admin_credentials.txt` (chmod 600); a scan verified none of the four secrets (business-DB password, app-DB password, JWT secret, admin password) appears in any committable file, and `.gitignore` covers `.env`, `.venv/`, `*.local*`, and the credentials file.

## 5. Tests — actual results

```
26 passed in ~2s   (backend/tests/, pytest 9.2.0)
```

Coverage: config loading + per-task models, gateway missing-key behaviour, `/health` + `/ready` against real services, login success/failure/unknown user, JWT-guarded `/me`, permission matrix (hard-deny credential columns for every role, sensitive admin-only, role table groups, unknown-table denial, column filtering), business-DB read-only enforcement (SELECT works; INSERT/UPDATE/DELETE/CREATE/DROP/ALTER all denied by grants), audit rows for denied checks and failed logins.

A real Uvicorn smoke test was also run: `/health` ok, `/ready` ready, login issued a JWT.

## 6. Honest gaps

1. **OpenRouter API key: NOT provisioned.** The gateway is fully implemented but reports `not_configured`; no LLM call can be made until an approved key is placed in `.env` (`OPENROUTER_API_KEY`). No key was invented and no response was faked.
2. **Qdrant** runs as a user-level binary in this VM (downloaded from the official GitHub release). It is healthy and persistent on disk, but it is not managed by systemd; production deployment should install it as a proper service.
3. **Redis** systemd unit fails in this VM; the daemonized start in the script is the verified method here.
4. **Row-level scoping** (e.g. a guard seeing only their own rows) is not part of Phase 2's table/column boundary enforcement; it belongs to the Phase 3 execution layer and is noted as such in `app/auth/permissions.py`.
5. The admin account exists for development/testing; production identity should integrate the company's IdP per spec §3 (OAuth2/OIDC) in a later phase.

## 7. Restart procedure (after VM restart)

```bash
bash scripts/start_services.sh          # MariaDB, PostgreSQL, Redis, Qdrant + status
cd backend && ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
# verify: curl http://127.0.0.1:8000/ready
# tests:  cd backend && ../.venv/bin/python -m pytest tests/ -q
```

Migrations (app DB only): `cd backend && ../.venv/bin/alembic upgrade head`
Seed (idempotent): `../.venv/bin/python ../scripts/seed_admin.py`
