# Frontend — Enterprise Security Company AI Assistant (Phase 6)

React 19 + TypeScript + Vite 6, TanStack Query 5 for API state. Plain CSS
(light/dark via `prefers-color-scheme`); no component library is bundled —
the UI is an internal enterprise tool and stays dependency-lean.

## Pages

- **Login** — JWT login; the token is kept in `sessionStorage` (and in
  memory via the auth context). All other views are route-guarded.
- **Chat** — conversation sidebar (list, new chat, reopen with history),
  message thread, composer. Assistant answers show a route badge
  (database / documents / hybrid / general), a citations list (document
  name + section + page) for document and hybrid answers, and a data
  table when the response carries database rows. Long answers show a
  loading state (10–30 s is normal); failures show an error with retry.
- **Documents** — document Q&A (`POST /api/documents/query`, answer +
  citations, explicit “insufficient evidence” state), upload with
  allowed-roles selection (admins), list of visible documents with
  status/chunk counts, delete with confirmation.
- **Spreadsheet analysis** — CSV/XLSX upload + structured operation
  picker (describe / filter / group & aggregate / pivot / sort & limit)
  matching `POST /api/analysis/spreadsheet`; results as tables.
- **Admin** (admin role only) — user management (list, create, change
  role, activate/deactivate), role-permissions editor, audit-log viewer
  (filter by action/actor, paginated), and document management (the
  Documents page embedded).

Chat works in English, Roman Urdu and Urdu — language handling lives in
the backend workflow; UI labels are English.

## Run — development

```bash
# backend first (from project root): bash scripts/start_services.sh
# then: cd backend && ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to :8000
```

## Run — production (single process)

```bash
cd frontend
npm install
npm run build      # emits dist/
# FastAPI serves dist/ itself (SPA fallback; API routes take precedence):
cd ../backend && ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
# UI + API both on http://127.0.0.1:8000
```

## Notes / limitations

- Conversation history messages are stored server-side as text + route;
  citations and data tables are shown for answers received in the
  current session (the history API does not persist them).
- No streaming/SSE: the backend chat endpoint is request/response, so
  the UI shows a loading state instead.
