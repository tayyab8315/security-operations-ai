# Universal company assistant — increment 1

The security company is now an explicit versioned company profile at
company_profiles/security_company/profile.json. Existing definitions, confirmed
metrics, observed vocabularies, synthetic statuses, legacy schema synonyms,
role table groups, identity, localized capabilities, and selected domain
prompt rules were extracted. Compatibility exports keep the existing SQL,
routing, RAG, and permission interfaces.

Deployment setting: COMPANY_PROFILE_PATH=company_profiles/security_company/profile.json.
One profile per process; restart required. Credentials stay in .env and
private storage. The approved profile selects SQL examples and benchmark
manifest; the existing schema catalog setting is retained for compatibility.

This is not yet a universal runtime. In this increment only the reviewed
security_v1 policy is permitted; a draft or unrelated company profile fails
closed. Existing guard-specific AST obligations, symbolic person semantics,
role enum, row scope and MariaDB implementation are deliberately retained.
The loader checks separately configured profiles against the bundled migration.
The bundled configuration itself is trusted deployment code and must not
be edited to bypass the gate. Deployment-level data isolation for another
company is not yet automated. Do not point the current deployment at
another company's database or reuse its app database, documents, caches
or credentials for another company.

Next increments: generic entity/metric registry
and AST obligations, generic row policies, reviewed approval gates, isolated
deployment provisioning, company-specific evaluation and second-domain
regression tests. Re-run the existing benchmark on identical data/model
configuration before assessing any accuracy change.

Offline regression:
    PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_company_profile.py backend/tests/test_company_scope.py backend/tests/test_semantic_requirements.py backend/tests/test_symbolic.py backend/tests/test_permissions.py backend/tests/test_benchmark.py -q


## Read-only discovery for a second company

Provision a **separate SELECT-only MariaDB account** on the candidate database.
Set ONBOARD_DB_HOST, ONBOARD_DB_NAME, ONBOARD_DB_USER, ONBOARD_DB_PASSWORD and
optionally ONBOARD_DB_PORT in the process environment through your secret
manager or shell. These are not the active BUSINESS_DB_* settings. Never
put real credentials on the command line or in Git.

    PYTHONPATH=backend .venv/bin/python -m app.onboarding.discovery \
      --company-id textile_demo --name "Textile Demo" --industry manufacturing

The CLI creates a new private directory under
storage/private/company_drafts/<company-id>/ containing schema_catalog.draft.json
and profile.draft.json. Existing folders cannot be overwritten. It reads only
structural metadata: tables, columns, PKs, composite FK groups, unique
constraints and indexes. No business rows or sample values are read, no
LLM is called, and no database import, DDL or activation takes place.
Unknown column sensitivity is blocked pending approval. Unresolved external
FKs are counted but not adopted. Status meanings, entities, role access and
metrics are deliberately empty; schema inspection cannot prove them.

The new profile cannot serve chat requests yet. A second-domain fixture tests
draft creation, blocked columns and the activation gate. This is not a live
test against a second company's database.

    PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_company_discovery.py backend/tests/test_company_profile.py -q
