# Text-to-SQL correctness hardening

Adds grouped composite-FK metadata, preserved bridge paths, broader retrieval on retry,
role-validated examples, physical relationship checks, independent rules for a small
set of confirmed counts, grouped aggregation support, plan/result alias checks,
duplicate-column rejection, and strict held-out row comparisons.

## Verification
From the existing Codespaces virtual environment:
```bash
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_sql_validator.py backend/tests/test_sql_correctness.py backend/tests/test_retrieval_ranking.py -q
```
Run live evaluation separately with configured keys and the reviewed database. No
test result or accuracy percentage is asserted by this commit.

## Additional checks

- Live metadata audit: `PYTHONPATH=backend .venv/bin/python -m app.schema_catalog.drift`.
  Set `SQL_SCHEMA_DRIFT_CHECK=true` to fail closed at runtime on column, PK or FK
  drift. This never auto-authorizes newly discovered metadata and does not yet
  compare types, nullability or index changes.
- Set `SQL_SEMANTIC_REVIEW_ENABLED=true` for an additional provider verification
  call before execution. This increases provider usage; failures block execution.
  The reviewer is not an independent ground-truth oracle.
- Parent SUM/AVG across direct nonunique FK child joins is rejected conservatively.
  Derived relationships, composite unique indexes and multi-hop cardinality need
  further analysis; false positives are possible.
- `.devcontainer/test.sh` now includes the offline correctness regressions.

## Outstanding
Automatic reviewed schema refresh, approved implicit relationships,
weighted paths, derived/CTE lineage, generalized fan-out verification, local entity
resolution, typed business/date rules, approved tenant row policies, cost/pagination,
fractional Decimal precision, comprehensive multilingual/role evaluation and
1,000+ independently reviewed benchmark cases. Physical FK-only checks may reject
legitimate undeclared joins; use reviewed metadata rather than guessing. Count rules
cover only listed exact questions and are not a universal semantic oracle.
