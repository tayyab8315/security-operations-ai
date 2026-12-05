# Generic entity rule enforcement — increment 3

Company profile v2 adds typed entity rules (physical table, single primary key,
confirmed equality filters, explicitly unrestricted columns, optional one
declared child FK). The security profile includes guard, active/former guard,
employee, active/former employee, deployed guard and active customer. The same
compiler accepts a registered entity ID at the root or relationship step.
Legacy person contracts map to registry entries. The independent requirement
interpreter now extracts entity_counts and entity_population using approved IDs;
legacy guard requirements map to the same generic AST enforcement.

The validator proves required predicates in the relevant count or population
scope, including derived projections, correlated scalar subqueries, conditional
counts, declared foreign keys with different column names, and eligible nullable
keys. A related-entity rule needs a nonnullable matching child join or a
mandatory simple correlated EXISTS. Unknown entity IDs trigger structured
decision recovery. Metadata is not authorization: existing role/column checks
and the existing SQL reviewer still apply.

This is intentionally restricted, not general SQL equivalence. Compound entity
keys, arbitrary predicates, mixed count expressions, deeper relationship paths
and complete population projection lineage are not proven by this increment.
Related entity compiler contracts require an explicit base/path or LLM fallback.
The legacy confirmed-metric compiler/validator and guard row authorization
remain in place; no new company can be activated yet. The textile-like fixture
uses a different table, key, FK and string state; its SQLite counterexample
tests are not live MariaDB benchmarks.

    PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_generic_entities.py backend/tests/test_semantic_requirements.py backend/tests/test_symbolic.py backend/tests/test_company_profile.py backend/tests/test_company_discovery.py backend/tests/test_sql_correctness.py backend/tests/test_benchmark.py -q
