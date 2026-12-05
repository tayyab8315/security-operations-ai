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

Next increments: read-only discovery drafts, generic entity/metric registry
and AST obligations, generic row policies, reviewed approval gates, isolated
deployment provisioning, company-specific evaluation and second-domain
regression tests. Re-run the existing benchmark on identical data/model
configuration before assessing any accuracy change.

Offline regression:
    PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_company_profile.py backend/tests/test_company_scope.py backend/tests/test_semantic_requirements.py backend/tests/test_symbolic.py backend/tests/test_permissions.py backend/tests/test_benchmark.py -q
