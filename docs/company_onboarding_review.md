# AI semantic discovery and operator review — increment 4

A new company is still inactive. The structural discovery CLI creates a
private draft. The next CLI submits a bounded, redacted structural schema
to the configured provider only after explicit operator consent:

    PYTHONPATH=backend .venv/bin/python -m app.onboarding.semantic_discovery \
      --company-id textile_demo --allow-metadata-to-provider

No data rows, comments, credentials, SQL statements or defaults are sent.
Known secret-like names are excluded. Schema names/types themselves may
be confidential; obtain company permission before using an external provider.
The model proposes entities, scalar-count metrics and questions for review;
it cannot grant access or change runtime settings. Unknown status meanings
must be confirmed independently. No automatic claims of correctness.

The operator creates a private review JSON matching the Review model in
app/onboarding/review.py. It includes the catalog_sha256 in the proposal,
reviewer, explicit true confirmations of business meanings, permissions and
identity mapping, business_domains, entity_rules, metric_entities,
column_grants (role -> table -> explicit column list), and optional
row_policies (role -> table -> integer identity column). Use the actual
candidate schema and verified business meanings. Never copy hypothetical
status codes into a production profile.

    PYTHONPATH=backend .venv/bin/python -m app.onboarding.review \
      --company-id textile_demo --review-file storage/private/review.json

The reviewed_candidate.json is bound to the draft catalog hash; unknown
keys, credential-like grants, unsupported roles and invalid FK/identity
columns are rejected. It remains draft/generic_pending and is not a
runtime authorization source. A local trusted operator performs review;
there is no authenticated web approval UI or digital signature yet.

Runtime row restrictions now use profile metadata (role, table, column)
and the authenticated integer business_user_id. Legacy guard restrictions
are preserved. Every restricted alias needs a mandatory WHERE equality;
nested/union queries remain denied. General column-grant enforcement for
reviewed candidates, deployment isolation, role/identity migration, approval
UI, activation and live cross-company evaluation remain pending. Do not
change the active BUSINESS_DB_* settings to a candidate database.

Offline checks:

    PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_row_policy.py backend/tests/test_semantic_onboarding.py backend/tests/test_company_profile.py backend/tests/test_generic_entities.py backend/tests/test_permissions.py -q
