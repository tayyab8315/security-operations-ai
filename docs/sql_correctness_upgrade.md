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

## Outstanding
Live schema refresh with sensitivity review, approved implicit relationships,
weighted paths, derived/CTE lineage, generalized fan-out verification, local entity
resolution, typed business/date rules, approved tenant row policies, cost/pagination,
fractional Decimal precision, comprehensive multilingual/role evaluation and
1,000+ independently reviewed benchmark cases. Physical FK-only checks may reject
legitimate undeclared joins; use reviewed metadata rather than guessing. Count rules
cover only listed exact questions and are not a universal semantic oracle.
