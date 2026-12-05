# Company onboarding UI and deployment preflight — increment 5

The existing single-company runtime is unchanged in activation scope.
Explicit column grants now flow through the shared permission checker used
by schema visibility and SQL validation. Legacy security grants remain
unchanged. New candidates retain their reviewed explicit grants in the
profile, but the runtime activation gate still rejects generic_pending
profiles. This is not yet a supported second-company chat deployment.

## Admin review interface

Opt in only if administrators of this deployment are authorized to inspect
candidate company metadata:

    COMPANY_ONBOARDING_UI_ENABLED=true

Restart backend and rebuild frontend. Company setup appears for administrators.
Use the discovery CLI and optionally the consent-gated semantic proposal CLI
to create private candidates. Select a candidate, inspect schema and proposals,
edit the reviewed JSON, explicitly list role/table/column permissions, verify
business meanings and identity mapping, and save the inactive review.
The API derives reviewer identity from authenticated admin session and records
the action in the app audit log. Local files use exclusive creation. Existing
reviews are not overwritten. There is no credential upload or switch button.

## Offline isolation configuration

Create a private JSON file conforming to DeploymentPlan in
app/onboarding/preflight.py. Use the actual candidate catalog SHA256 and
reviewed_candidate.json SHA256 (sha256sum), separate company-prefixed DB
names/users and collection, dedicated Redis/Qdrant endpoints, an empty
absolute company-specific document directory outside active document storage,
and explicit operator confirmations of isolation and distinct JWT secret.
Service URLs in this plan must not contain credentials.

    PYTHONPATH=backend .venv/bin/python -m app.onboarding.preflight \
      --company-id textile_demo --plan-file storage/private/deployment-plan.json

The check is offline only. It rejects obvious active resource reuse, stale
reviews, invalid namespaces and missing operator confirmations. It neither
provisions resources nor verifies network isolation, credentials, database
grants, actual database contents, or service ownership. Its report explicitly
states activation_allowed=false and live_isolation_verified=false. Do not
point the current deployment at another company's database or reuse its
application DB, document collection, Redis, JWT key or uploaded documents.

## Remaining activation gates

Startup now rejects a configured catalog path or database name that differs
from the active reviewed profile. This is not proof of physical server identity.
Provision isolated resources, verify read-only business grants and reviewed
live schema, validate identities and role policy, strengthen live deployment binding,
remove remaining domain assumptions and validate all routes
including RAG, memory and benchmark. A separate deployment (not hot-switch
or multi-tenancy) is the intended first supported mode. Require integration
and regression tests and independently reviewed benchmarks before enabling
new-company chat. No business database mutations are performed here.

    PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_explicit_column_grants.py backend/tests/test_company_preflight.py backend/tests/test_company_profile.py backend/tests/test_semantic_onboarding.py backend/tests/test_row_policy.py backend/tests/test_permissions.py backend/tests/test_sql_validator.py -q

Startup binding regression: `PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_company_binding.py -q`.

## Subsequent increment

A restricted admin-only generic pilot preparation and live binding workflow is now available; see [Generic company pilot runtime](company_pilot_runtime.md). This does not certify a new company for production.
