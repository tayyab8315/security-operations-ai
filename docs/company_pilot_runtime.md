# Generic company runtime: restricted evaluation pilot (increment 6)

A prepared and explicitly enabled generic_pilot profile can serve the
existing company assistant in a SEPARATE deployment after live startup
checks. It is admin-only; ordinary user activation and arbitrary roles
remain unapproved. The original security_v1 profile remains the default.

This is not a completed production certification. The code has not been
run against the actual second-company database and infrastructure. A
trusted operator must provision separate databases/users, isolated
Redis/Qdrant services, document directory, secrets and network boundaries.
Use a separate checkout/container and fresh app database. Do not run the
security-specific .devcontainer/start.sh or scripts/start_services.sh to
provision a generic pilot: they target legacy development resources.

## 1. Prepare from the existing operator deployment

Complete discovery and review as in company_onboarding_review.md.
Optionally draft questions from reviewed schema and approved entity rules:

    PYTHONPATH=backend .venv/bin/python -m app.onboarding.benchmark_draft \
      --company-id textile_demo --count 100 --allow-metadata-to-provider

The opt-in sends authorized structural metadata and confirmed entity rules
to the configured LLM provider. No business rows. Generated questions
contain EMPTY reference_sql, and cannot be loaded into the benchmark.
Review answerability, expected projections, business meaning and edge
cases. Supply independently written SELECT reference SQL in a private
reviewed JSON file with id, category, question, reference_sql per item.
At least 10 cases required for a pilot; 100+ recommended before acceptance.
Reference SQL is never supplied to SQL generation. Execution equality on
one database state is not a general semantic-equivalence proof.

Prepare the separate deployment plan following company_activation_preflight.md.
Then run:

    PYTHONPATH=backend .venv/bin/python -m app.onboarding.prepare_pilot \
      --company-id textile_demo \
      --plan-file storage/private/deployment-plan.json \
      --benchmark-file storage/private/reviewed-benchmark.json \
      --confirm-reviewed-references

This writes private pilot_profile.json and pilot_benchmark.json in the
candidate folder, binds catalog/benchmark content hashes and assigns a
deployment ID. It does not start any services. The bundle trusts the local
operator and filesystem; content hashes are not digital signatures.

## 2. Provision and configure a separate environment

Copy the reviewed bundle and catalog to the separate deployment. Preserve
absolute paths referenced by the profile. Use private files, not Git.
Set COMPANY_PROFILE_PATH to the pilot profile, SCHEMA_CATALOG_PATH to the
reviewed draft catalog, COMPANY_PILOT_ENABLED=true and
COMPANY_ONBOARDING_UI_ENABLED=false. Set BUSINESS_DB_* and APP_DB_* to
the dedicated resources in the reviewed plan; set REDIS_URL, QDRANT_URL,
QDRANT_DOCUMENTS_COLLECTION and DOCUMENT_STORAGE_DIR to the plan.
Set a fresh, independently generated JWT_SECRET (32+ characters), separate
DB passwords, SQL_SEMANTIC_REVIEW_ENABLED=true and
SQL_SEMANTIC_REQUIREMENTS_ENABLED=true. Never reuse legacy credentials.
MariaDB account must have direct SELECT grants on its reviewed DB only
(no roles, broad privileges, EXECUTE or FILE). PostgreSQL search path must
resolve only public. Use dedicated Redis DB 0 and a fresh Qdrant instance.
Network/service ownership and TLS must be verified separately by operator.

Install the project's dependencies in the new environment. Run the existing
Alembic migrations against the fresh application DB (never the business DB).
From the separate checkout root:

    cd backend
    ../.venv/bin/alembic upgrade head
    cd ..
    PYTHONPATH=backend .venv/bin/python -m app.company.pilot_live --bind-fresh-resources
    PYTHONPATH=backend .venv/bin/python scripts/seed_admin.py
    cd frontend
    npm run build
    cd ..
    PYTHONPATH=backend .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

Use a private admin-only access path. The seed command writes a new local
credential file; do not share it. Bootstrap refuses nonempty unbound
application stores, Redis, Qdrant or document directories, and refuses
legacy deployment. If interrupted, investigate; never delete conflicting
markers or data to force activation.

## 3. Runtime verification

Startup verifies catalog and benchmark hashes, exact configured resource
names, business database identity, direct read-only grants, column/PK/FK
drift, reference SQL authorization, and deployment ownership markers in
the separate app database, Redis, Qdrant and document storage. Markers
are written only by the explicit bootstrap to fresh application resources;
the business database is never modified. Markers do not prove network
isolation or defend against a malicious infrastructure administrator.
Pilot startup fails if required bindings or checkpointer are unavailable.
SQL drift checks remain mandatory for pilot questions. The pilot's OCR
cache is inside its own document directory. JWTs include deployment/company
identity and non-admin authenticated access is rejected.

Run the reviewed benchmark through the frontend. Test multilingual prompts,
follow-up context, RAG, role denials, credential exclusions, invalid SQL
and attempts to substitute resources. Record actual execution and semantic
accuracy; do not approve broader deployment based only on a passing
startup check. The benchmark loader supports variable suite sizes, while
the legacy security benchmark remains exactly 100 cases.

Offline regression:

    PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_pilot_runtime.py backend/tests/test_company_binding.py backend/tests/test_company_preflight.py backend/tests/test_company_profile.py backend/tests/test_explicit_column_grants.py backend/tests/test_row_policy.py backend/tests/test_benchmark.py -q

Remaining: execute the actual integration suite with a second MariaDB
database and independent reference answers, verify deployment isolation
and performance in real infrastructure, add full identity/role acceptance
and audited production approval. Do not treat pilot as a production
multi-tenant service. Profile/catalog/benchmark edits invalidate the
binding and need a separately reviewed re-provisioning procedure.
