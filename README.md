# Enterprise Security Company AI Assistant

Production-oriented AI assistant for a security services company: dynamic
Text-to-SQL over the company's relational database, hybrid RAG over company
documents, deterministic spreadsheet/data analysis, persistent conversation
memory, and multilingual responses — orchestrated with LangGraph, with LLMs
accessed via OpenRouter.

**Specification:** `security_assistant_muse_requirements.md`
(implementation specification supplied by the project owner; a copy is kept with
the owner's supplied files, outside this repository).

## Status

- **Phase 1 — Requirements & original database analysis: COMPLETE**
  (attachment inspected and preserved, isolated restore done and reconciled,
  schema catalogued, business-metadata draft awaiting owner approval of the
  inferred items).
- **Phase 2 — Core infrastructure: COMPLETE** (native MariaDB/PostgreSQL/
  Redis/Qdrant, JWT auth + RBAC, audit log, read-only business access).
- **Phase 3 — Text-to-SQL engine: COMPLETE** (dynamic generation, SQLGlot
  validation, read-only execution, guard row-scoping; 15/15 dev eval).
- **Phase 4 — Document RAG + spreadsheet analysis: COMPLETE** (OCR of the
  real policy corpus, hybrid Qdrant retrieval with in-query permission
  filtering, cited grounded answers; real-corpus retrieval 10/10).
- **Phase 5 — Agentic orchestration: COMPLETE** (LangGraph supervisor,
  PostgreSQL conversation memory, multilingual incl. Roman Urdu retrieval
  fix; live suite 9/10 with the one failure proven flaky on re-run).
- **Phase 6 — Frontend + administration: COMPLETE** (React/TypeScript UI
  in `frontend/` — chat, documents, spreadsheet analysis — plus an admin
  portal and admin APIs; production build is served by FastAPI itself.
  See `frontend/README.md` and `docs/phase6_report.md`.)
- Phase 7 — Testing & optimization: not started.
- Phase 8 — Production delivery: not started.

## LLM providers

The LLM gateway (`backend/app/llm/gateway.py`) supports two
OpenAI-compatible providers: **OpenRouter** (default) and **Google
Gemini**. `LLM_PRIMARY_PROVIDER` in `.env` selects which is tried first;
on transient errors (HTTP 429 / 5xx / timeout) a request fails over once
to the other provider when its key is configured, while 400/401/403
surface immediately. To activate Gemini once `GEMINI_API_KEY` has been
placed in `.env`, set `LLM_PRIMARY_PROVIDER=gemini` and restart the
backend — no code change. Full design, configuration table and failover
rules: [`docs/gemini_provider.md`](docs/gemini_provider.md).

## Phase 1 documents

| Document | Contents |
|---|---|
| [`docs/phase1_database_report.md`](docs/phase1_database_report.md) | Attachment identity & checksum, pre-execution safety review, restore status, reconciliation results, honest data-character note, blockers/open questions |
| [`docs/schema_catalog.json`](docs/schema_catalog.json) | Machine-readable catalog of all 101 tables: columns, primary keys, foreign keys, indexes, exact row counts, sensitive-column flags |
| [`docs/schema_inventory.md`](docs/schema_inventory.md) | Human-readable inventory: tables grouped by business module with row counts and purposes |
| [`docs/business_metadata_draft.md`](docs/business_metadata_draft.md) | Owner-confirmed rules, actual status values for every status column, candidate business definitions (marked INFERRED-UNAPPROVED), and open questions |

Key facts: source database `a_ashfaque` (MariaDB, phpMyAdmin dump,
SHA-256 `788996ce…6238d`), restored to the isolated dev copy `a_ashfaque_dev`;
101 tables, 160 foreign keys, 1,357 rows — reconciliation exact.
The supplied data is a **test/demo dataset** (owner-confirmed as the project's
test database); it is not real company data and must not be cited as real-data
validation.

## Repository workflow

Development proceeds module by module (spec §20 phases). **After each module is
completed and verified locally, it is pushed to this repository** — one push per
module, so the repo history mirrors the phased plan.

## Ground rules (from the specification)

- Dynamic Text-to-SQL is the primary database retrieval mechanism — no
  hardcoded question-to-query mapping, no mock/placeholder functionality.
- No Oracle 26ai / Oracle Select AI.
- The original database file is the source of truth and is never modified;
  development runs against an isolated copy with read-only access.
- Sensitive columns (passwords, passport numbers, bank details, tokens) are
  blocked/masked and never sent to an LLM.
- Accuracy targets (99%) are targets to be measured and reported honestly,
  never claimed without independently validated evidence.

## GitHub Codespaces (development/testing)

Use the [Codespaces setup guide](docs/codespaces.md). The dev container installs Python, Node, native MariaDB, PostgreSQL, Redis, Qdrant and OCR dependencies. Supply the reviewed SQL dump under gitignored `storage/private/` and LLM keys in the gitignored root `.env` file. The application starts on private port 8000; the original dump is never committed or modified.

### Universal schema intelligence and acceptance

See [operator runbook and architecture increments](docs/universal_schema_intelligence.md) for structural discovery, reviewed metadata, schema drift, independent validation, benchmark comparison and production acceptance. Live model accuracy is an explicit verification gate, not a guarantee.
