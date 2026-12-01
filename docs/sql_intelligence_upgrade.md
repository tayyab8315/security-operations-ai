# SQL intelligence upgrade

## Scope
- Five exact reviewed business-intent templates, admin only. No fuzzy matching or discarded user conditions. All SQL passes normal RBAC, schema, JOIN and execution validation. Other workflow stages can still need an LLM.
- "All" guard/customer lists preserve empty parents; unassigned means no recorded guard assignment, not no active deployment. Deployed means role 3, active user and deployed assignment. Review these interpretations with the business owner.
- General questions retain FK linking and generation with stronger anti-join, outer-join, filter and grain instructions. Optional separate planning, up to three candidates ranked by static validation and plan/table agreement, and fail-closed semantic review for queries linked to three or more tables. Critic acceptance is not a correctness proof. Every executed candidate goes through ordinary controls.
- Live schema drift check compares column names, primary keys and grouped foreign keys. No automatic approval of new tables, type checking or implicit relationship inference.
- Gemini and OpenRouter configured model fallback, per-gateway cooldown and serving model provenance. Availability is not guaranteed. Existing .env values override defaults.
- Admin query inspector on new responses shows tables, model, attempts and verification scope. History persists SQL only.
- Result checks cover shape, aggregation, aliases and truncation; three approved intents also compare alternate reference-query results (two separate reads; concurrent changes may trigger a safe failure). Direct parent SUM/AVG fan-out is rejected conservatively using FK uniqueness; arbitrary multihop lineage and ground-truth completeness remain unsupported. Targeted adversarial regression tests are not independent production accuracy benchmarks. A 1,000-question held-out benchmark remains outstanding.

## Configuration
Optional additional model calls and schema gate are disabled by default to avoid extra latency and quota failures. Enable in .env when providers are stable:
```dotenv
SQL_SCHEMA_DRIFT_CHECK=true
SQL_INDEPENDENT_PLANNING_ENABLED=true
SQL_SEMANTIC_REVIEW_ENABLED=true
SQL_CANDIDATE_COUNT=2
```
Set GEMINI_FALLBACK_MODELS and OPENROUTER_FALLBACK_MODELS to comma-separated model IDs. Restart backend.

## Tests
```sh
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_approved_queries.py backend/tests/test_sql_correctness.py backend/tests/test_gateway_providers.py backend/tests/test_sql_validator.py -q
PYTHONPATH=backend .venv/bin/python -m app.schema_catalog.drift
cd frontend && npm ci && npm run build
```
Live evaluation: PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_text_to_sql_eval.py -q.
Original database dump and secrets unchanged.
