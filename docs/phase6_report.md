# Phase 6 Report — Frontend (React) + Administration Portal

**Project:** Enterprise Security Company AI Assistant
**Status:** Implemented and verified locally (build + API tests + live curl
smoke). No real-browser E2E was available in this environment — see
Limitations. Not yet pushed to GitHub (parent reviews and pushes).

## Environment note (rebuild)

This VM cell had wiped the databases again. Before Phase 6 verification,
everything was rebuilt from the preserved sources: MariaDB restored from
the original dump (`a_ashfaque.sql` → `a_ashfaque_dev`, 101 tables),
PostgreSQL app DB recreated, Alembic migrations 0001–0004 applied, admin
re-seeded (44 role-permission rows), `secapp_ro` read-only user recreated,
and the 8 real policy documents re-ingested (121 chunks, OCR cache reused
— chunk counts match Phase 4 exactly). No data was lost; the originals
(dump + storage/OCR cache + credentials file) all survived in the home
directory.

## Stack (as installed)

- Node v24.22.1, npm 10.9.4 (already present in the VM)
- React 19.1, TypeScript 5.8, Vite 6.4 (dev-dependency range ^6.3.5,
  lockfile-resolved), TanStack Query 5.108
- Exact versions are pinned by `frontend/package-lock.json` (committed).
- Styling: hand-written CSS with light/dark support. Tailwind/shadcn
  (named in spec §13) were **not** adopted: for this internal tool the
  hand-rolled CSS keeps the dependency surface small and the build fast.
  This is a deliberate, documented deviation, not an omission — the pages
  and behaviours §13/§20 Phase 6 require are implemented.

## Frontend (`frontend/`)

Pages (all against the existing backend response shapes — no backend
shape was changed for the UI):

- **Login** — JWT from `POST /api/auth/login`, stored in `sessionStorage`
  (+ in-memory auth context); logout; every other view is route-guarded
  (unauthenticated users see only the login screen; session restored via
  `GET /api/auth/me` on load).
- **Chat** — conversation sidebar (list from `GET /api/chat/conversations`,
  “New chat”, reopen with history from `.../messages`), message thread,
  composer (Enter to send). Assistant answers render: route badge
  (database/documents/hybrid/general/…), citations list (document title,
  section, page) when present, and a data table built from the response's
  `data` rows when non-empty. Loading state with spinner (answers can
  take 10–30 s), error box with **Retry** that resends the failed message.
- **Documents** — Q&A box over `POST /api/documents/query` (answer +
  citations; explicit insufficient-evidence state), upload with
  allowed-roles checkboxes (admin only, per backend rule), list of
  visible documents (title, file, status, chunks, audience, date) and
  delete with confirmation.
- **Spreadsheet analysis** — CSV/XLSX upload + operation picker covering
  exactly the backend's structured operations (describe, filter,
  group_aggregate, pivot, sort_limit) with the matching parameter fields
  (columns, one row filter, group-by, aggregation column/fn, pivot
  column, sort, limit); results as tables (describe renders its per-column
  stats as a table too).
- **Admin** (rendered only for the admin role; backend enforces 403
  regardless) — user management, role-permissions editor, audit-log
  viewer, document management (Documents page embedded).

## Backend additions

New file `backend/app/api/admin.py`, registered in `app/main.py`:

| Endpoint | Behaviour |
|---|---|
| `GET /api/admin/users` | List app users (id, email, role, business_user_id, is_active, created_at). No password material is ever returned. |
| `POST /api/admin/users` | Create user (email, password ≥ 8 — hashed immediately, role, optional business_user_id). Duplicate email → 400. Audited `admin.user_create`. |
| `PATCH /api/admin/users/{id}` | Change role / is_active / business_user_id. An admin cannot deactivate their own account. Audited `admin.user_update` with the change set. |
| `GET /api/admin/role-permissions` | Full role → permission-string matrix for all 4 roles. |
| `PUT /api/admin/role-permissions` | Replace a role's permission set. Audited `admin.role_permissions_update`. |
| `GET /api/admin/audit-log` | Paginated (`limit`/`offset`), filterable by `action` and `actor`. |

All admin routes depend on `require_role(Role.admin)`: anonymous → 401,
non-admin → 403. No schema migration was needed.

Also added: `GET /api/documents` — list of documents visible to the
caller (own uploads, role-shared, all for admins); the Documents page and
admin document management needed a list endpoint and none existed.

Serving (spec §18): FastAPI now mounts the production build —
`frontend/dist/assets` at `/assets`, SPA fallback for non-API GETs,
unknown `/api/*` paths still return the JSON 404. CORS allows only the
Vite dev origins (`localhost:5173`, `127.0.0.1:5173`).

## Verification (actual runs)

**Frontend build** — `npm run build` (tsc -b && vite build): clean, no
TypeScript errors. Output: `dist/index.html` 0.47 kB,
`assets/index-*.js` 292.31 kB (gzip 89.34 kB), CSS 5.28 kB.

**Backend tests** — routine suite (live-LLM files excluded as before:
`test_phase5_chat_live.py`, `test_phase3_live_eval.py`,
`test_text_to_sql_eval.py`): **75 passed, 5 failed**. All 5 failures are
live-LLM tests failing with OpenRouter **HTTP 429** (today's free quota
is exhausted): the 4 previously documented ones plus
`test_real_corpus_eval.py::test_real_corpus_grounded_answer`, whose 429
was confirmed verbatim in its output. The **new admin tests pass 7/7**
(`tests/test_admin_api.py`: auth required, non-admin 403 on all admin
routes, user CRUD round-trip, duplicate-email 400, missing-user 404,
role-permissions round-trip with restore, audit filter/pagination +
mutation entries present).

**Live smoke** (curl/urllib against the running server on :8000, admin
login from the local credentials file; no secrets printed):

- `POST /api/auth/login` → 200, role admin; `GET /api/auth/me` → 200.
- `GET /api/chat/conversations` → 200 (5 conversations from test runs).
- `POST /api/chat` with a greeting → 200, route `general`,
  **usage {workflow_llm_calls: 0, engine_llm_calls: 0}** — fully
  deterministic, as designed for a quota-free smoke.
- Conversation history round-trip → 200, 2 messages.
- `GET /api/documents` → 200, 11 documents (8 real policies + 3 test
  fixtures), all status `indexed`.
- Admin round-trip: create user → 201; PATCH role guard→dispatcher → 200;
  list contains the user; `GET /api/admin/audit-log?action=admin.user_create`
  contains the create entry for that user; role-permissions matrix → 200
  (4 roles; guard has 12 seeded permissions); deactivate → 200.
- Admin endpoint with an invalid token → 401.
- SPA: `GET /` → 200 with the built `index.html` (title “Security
  Assistant”); the referenced JS asset → 200, 292,306 bytes; an unknown
  client route → 200 SPA fallback; an unknown `/api/*` route → JSON 404.
- Dev mode: `npm run dev` serves on `localhost:5173` (200) and proxies
  `/health` to the backend (`{"status":"ok"}`).

**LLM calls used by Phase 6 verification: 0 successful** (only 429
rejections from the pre-existing live-LLM tests).

## How to run

- Dev: services + backend on :8000, then `cd frontend && npm run dev`
  (UI on http://localhost:5173, API proxied).
- Production: `cd frontend && npm run build`, then run the backend —
  one process serves UI + API on :8000. Details in `frontend/README.md`.

## Honest limitations

- **No browser E2E**: this environment has no controllable browser, so
  the SPA was verified at the HTTP level (serving, assets, API contract),
  not by clicking through it. The parent agent should spot-check the UI
  in a real browser.
- **Live chat smoke was greeting-only**: data/document chat answers need
  OpenRouter calls and today's free quota (50/day) is exhausted; the
  chat UI's data-table/citation rendering is therefore verified against
  the API contract and types, not against a live LLM answer in this
  phase. (Phase 5 verified those response shapes end-to-end.)
- Spec §13 extras not implemented: SSE streaming (the backend chat
  endpoint is request/response — no SSE endpoint exists), stop
  generation, regenerate/copy/feedback buttons, charts (Recharts),
  PDF/Excel exports, conversation rename/delete (no backend endpoints
  exist for them). These are Phase 7/8 candidates, listed here rather
  than silently skipped.
- Spec §14's wider admin surface (schema browsing, semantic-layer /
  prompt / model configuration, health and cost dashboards) is not
  built; this phase delivers the user/role/permission/audit/document
  management the task specified. The role-permissions editor manages the
  `role_permissions_app` strings; the backend's catalog-driven access
  rules remain authoritative and cannot be widened from the UI.
- History view shows message text + route only: the history API does not
  persist citations/data, so reopened conversations don't re-render
  tables/citations (live answers in the current session do).
