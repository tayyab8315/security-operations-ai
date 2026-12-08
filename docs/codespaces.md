# GitHub Codespaces setup

This is a development/testing deployment, not a permanent production host.
Choose a Linux x86-64 Codespace (4 cores or more recommended for local
embeddings). The devcontainer uses Python 3.12, Node 24, native MariaDB,
PostgreSQL, Redis and Qdrant 1.17.0, plus Tesseract/Poppler. No additional
Docker daemon or Compose stack is needed. Exact Python/Node dependencies
come from the repository lock files. Qdrant server/client compatibility
and dependency availability must still be verified in the live Codespace.

## Start

1. Create a Codespace from this branch or from main after merging.
   Existing Codespaces need to pull changes and **Codespaces: Rebuild Container**.
2. Open the generated root .env file (setup creates it from .env.example
   with random local database passwords and JWT secret). Set OPENROUTER_API_KEY
   and/or GEMINI_API_KEY directly in this file, select LLM_PRIMARY_PROVIDER
   and approved task models. Codespaces Secrets are not required. Explicit
   .env entries override process environment values; omitted fields retain
   environment fallback and defaults. Never commit .env. Existing .env files
   are preserved; add missing entries manually. Restart the backend after edits.
3. Once dependency setup finishes, upload the exact original, reviewed
   a_ashfaque.sql to storage/private/a_ashfaque.sql using the VS Code explorer.
   This directory is ignored by Git. Do not commit database files or company
   documents. The import is restricted to the documented SHA-256 and
   an isolated local database; it never overwrites a nonempty database.
4. Run:
   `bash .devcontainer/start.sh`
5. Open port 8000 in the Ports tab (keep visibility Private).
   The generated administrator credentials are in
   .local_admin_credentials.txt. Do not share them.
6. Upload approved documents using the authenticated Documents UI.
   Document files are not included in this repository.

## Verification

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
bash .devcontainer/test.sh
bash .devcontainer/test.sh --full
```

The default test command selects SQL validation, provider and retrieval unit
tests. Full tests require running services, source data and model access;
live calls may incur costs or rate limits. Inspect .codespaces-data/backend.log
and .codespaces-data/qdrant.log for startup problems. If the original data
counts do not reconcile, investigate rather than dropping or overwriting
an existing database. A container rebuild can erase native MariaDB/PostgreSQL
state; securely back up app data, documents and credentials before rebuilding.
If the app DB is recreated while old document/vector storage survives, reindex
from approved documents before using RAG. Never make database ports public.

## Status

Configuration and scripts have been authored for Codespaces; no Codespace
has been launched or live-tested by the author. The owner must launch/rebuild
it, supply the reviewed dump and configure provider keys. The application
uses a read-only database account, but independent security and accuracy
validation is still required before any real company data or production use.
