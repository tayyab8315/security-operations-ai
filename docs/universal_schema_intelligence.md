# Universal schema intelligence — increment 1

This increment adds a read-only complete structural inventory and a batched,
review-only table/column semantic proposal generator for the current company.
It works on the existing reviewed schema catalog, not a hardcoded list of
business tables. Existing runtime authorization and SQL generation remain
unchanged.

## Operator commands

From the repository root, using the configured application environment:

```bash
PYTHONPATH=backend python -m app.onboarding.table_intelligence
PYTHONPATH=backend python -m app.onboarding.table_intelligence --propose --allow-metadata-to-provider
```

The first command is local and does not call an LLM. The second explicitly
permits the configured provider to receive approved, non-sensitive schema
identifiers and types; it does not read or send rows, comments, defaults or
credentials. Do not run the second command without company data governance
approval. Both write private, exclusive-create JSON artifacts under
storage/private/table_intelligence/<company-id>/, bound to a structural
digest and profile version. No existing file is overwritten.

All physical tables are accounted for, including composite-key and keyless
tables. Tables without approved non-sensitive columns are explicitly marked
excluded_from_provider. Proposals are not approved business facts, permission
grants, executable SQL, or runtime configuration. The structural fingerprint
changes when modeled types, columns, keys or relationships change; it is not
a full live schema drift detector.

## Remaining increments

- Versioned semantic registry, existing-company review/activation and rollback.
- Live drift discovery, approved profiling and incremental proposals.
- Runtime generic query contracts and semantic proof/recovery; do not require
  a hand-written business entity for an ordinary physical-table query.
- All-table benchmark coverage with varied nonempty fixtures and security gates.

The new module deliberately does not change active production behavior until
its metadata lifecycle and runtime consumers are implemented and tested.


## Increment 2: reviewed revisions and generic grouping

Apply the application database migration (not the business database):
```bash
cd backend
alembic upgrade head
cd ..
```

Prepare a review from the private proposal created in increment 1:
```bash
PYTHONPATH=backend python -m app.onboarding.table_review status
PYTHONPATH=backend python -m app.onboarding.table_review prepare --proposal PRIVATE_PROPOSAL.json --output PRIVATE_REVIEW.json
```

Use actual private paths. A trusted operator reviews every included table and
column description, edits or removes entries as needed, and sets confirmed
to true only after checking the entire publication. Do not include sensitive
values, credentials, or instructions in descriptions. Then publish:
```bash
PYTHONPATH=backend python -m app.onboarding.table_review publish --proposal PRIVATE_PROPOSAL.json --review PRIVATE_REVIEW.json --actor OPERATOR
```

Each publication replaces the active descriptive snapshot with the explicitly
reviewed entries. History is append-only in the application service. Rollback
creates another revision, requires the current expected revision, and cannot
restore a stale company/profile/schema/scope. The registry is deliberately
admin-only and opt-in: SEMANTIC_TABLE_REGISTRY_ENABLED=true enables its
reviewed descriptions in authorized schema selection. Existing permissions,
approved business filters and SQL checks remain authoritative. If the catalog
or permission binding changes, descriptions are not loaded. No UI or automatic
activation is included in this increment. Recreate earlier proposals if they
lack a scope digest.

The symbolic compiler now also accepts root_grouped mode with group_by over
authorized root columns and ordinary root aggregates. It does not need an
entity ID for an ordinary physical table. Complex arithmetic, multi-table
grouping and unsupported shapes still use the existing dynamic SQL path,
with independent review. The semantic requirements proof/recovery upgrade
remains a separate increment; this change alone does not establish accuracy.


## Increment 3: conservative semantic proof and fault-specific recovery

Independent requirements extraction receives the authorized schema. The
validator now proves positive existence using a complete FK-connected inner
join path as well as correlated EXISTS, and recognizes zero/NULL-fallback CASE
percentage units. These proofs do not establish arbitrary query equivalence,
root grain or denominator correctness. A filtered LEFT JOIN to a parent
lookup cannot establish eligibility of a bare SUM/AVG on a prior child;
isolate independent aggregates or use a governed measure instead. This
conservative check can require rewriting otherwise valid mixed-purpose SQL.

A failed replacement contract can receive one independent, structured
reconciliation against the original question, with fresh deterministic proof
and preservation of individually proven obligations. Distinct candidate
conflicts are bounded; repeated identical conflicts do not call the reviewer
again. Security checks, approved filters and row scope remain mandatory.
The factory-pilot application table allowlist includes the metadata migration.

Generic typed physical-table obligations, full lineage and grain proof, richer
benchmark coverage and live accuracy verification remain future increments.


## Increment 4: physical obligations and incremental schema review

Ordinary tables no longer require a registered entity ID for a typed plain
COUNT/SUM/AVG/MIN/MAX obligation or explicit physical grouping dimensions.
The interpreter receives role-authorized column names and complete visible
primary keys. The AST checker verifies the requested direct aggregate input,
distinctness, non-multiplication for COUNT/SUM/AVG and exact physical GROUP BY
dimensions. Composite distinct counts and keyless physical row counts are
supported in these restricted shapes. Arithmetic across aggregates,
conditional complex expressions, general CTE grain proof, distinct
identities through arbitrary joins, and complete business-filter proof are
not claimed. Independent semantic review remains required.

To enable automatic schema checking before SQL requests, set
SQL_SCHEMA_DRIFT_CHECK=true. Optional SQL_SCHEMA_DETAILED_DRIFT_CHECK=true
also compares modeled column types/nullability, indexes and unique
constraints. Verify the detailed comparison against the actual MariaDB
driver/catalog representation before enabling it in production; the gate
fails closed on differences. Successful checks are cached for 60 seconds.
The detailed gate does not poll in the background or modify the database.

Create a private, inactive candidate containing the live structural changes:

```bash
PYTHONPATH=backend python -m app.onboarding.schema_refresh
```

The command uses the configured read-only business connection and discovers
metadata only. Added/changed tables and columns are reported, with no
automatic authorization or activation. An operator must review sensitivity,
catalog, grants, and business metadata before deployment of a changed catalog.

After that review, incremental descriptive proposal generation can reuse
unconfirmed descriptions only for unchanged visible schema specifications:

```bash
PYTHONPATH=backend python -m app.onboarding.table_intelligence --propose --allow-metadata-to-provider --previous-catalog OLD_CATALOG.json --previous-proposal OLD_PROPOSAL.json
```

Use the exact previous catalog and proposal of the same company. A previous
scope mismatch requires fresh generation; a matching previous proposal is
still unconfirmed, never automatically published. Live database tests and
full all-table benchmark validation are separate gates.


## Increment 5: authorized relationship graph and administrative review

Schema selection uses complete visible FK groups and expands only unique
shortest table paths; multiple equal-length paths are not silently chosen.
The model still sees the full authorized compact catalog and must select the
business-correct relationship. Optional SEMANTIC_SCHEMA_RANK_ENABLED=true
adds local embedding-ranked hints, including approved descriptions, without
excluding tables or depending on a fixed synonym map.

Enable SEMANTIC_TABLE_REVIEW_UI_ENABLED=true after applying the application
database migration. The Admin portal's Database Intelligence section loads
the current operator-generated proposal, permits per-table editing and
explicit confirmation, publishes immutable revisions with audit records,
and rolls back only to the current schema/scope. Publication replaces the
descriptive snapshot with the selected tables. The operator still generates
proposals and approves schema/grants separately; this UI cannot alter either.
SEMANTIC_TABLE_REGISTRY_ENABLED=true separately enables admin runtime hints.


Run an offline structural coverage report for the reviewed benchmark:
```bash
PYTHONPATH=backend python -m app.evaluation.coverage
```
It reports missing catalog tables, physical table frequency and invalid
reference case IDs, not answer accuracy. Expanded reviewed all-table cases,
independent result fixtures, and end-to-end model execution remain required.


## Increment 6: aggregate grain and structural benchmark

The qualified AST checker tracks direct column origins through derived
projections and proves at-most-one matches using complete physical keys
or projected derived grouping keys. This is a cardinality upper bound,
not a guarantee that every expected root row is present. It detects a
direct sibling-child fanout shape, while preserving distinct counts and
isolated preaggregations. General CTE equivalence, arbitrary joins,
complex conditional filters and full row-population proof remain outside
this limited checker.

The previous schema-selection prompt syntax error is corrected.

Inspect catalog-derived structural cases without executing business SQL:

```bash
PYTHONPATH=backend python -m app.evaluation.structural_suite
```

For a dedicated test deployment, BENCHMARK_STRUCTURAL_SUITE_ENABLED=true
adds a separate structural_smoke category to the existing benchmark API.
Each authorized table receives a record count and a non-NULL column count
when the ordinary SQL validator approves the reference. The reviewed 100
business questions remain unchanged and the default setting is off.
Report structural and business accuracy separately (the existing combined
headline score is not a business-only score when this flag is enabled).
Use varied fixtures with nonempty, NULL and unequal populations; these
generated cases are not a substitute for independently reviewed business
semantics. No actual live model run or result accuracy is asserted.

Explicit projected row-key tuples can additionally be checked against returned
rows for duplicate keys. Empty results do not establish grain, and observed
uniqueness does not prove all expected rows were returned. The live benchmark
CLI reports first-attempt accuracy by category in addition to the overall
score. A nonempty independent fixture demonstrates sibling fanout errors.


## Increment 7: bounded stage-specific recovery and measurement

The engine only requests full schema reselection for an explicit missing
physical requirement or an authorized candidate outside the selected scope.
One reselection is allowed per request, never for a locked confirmed metric.
Independent review uses a strict boolean decision with one bounded format
repair. A valid rejection is not retried as a format error. Exact identical
negative review inputs are remembered only inside the current request; no
approval, SQL result, or authorization is cached. Every candidate still runs
mandatory validation and row scope checks. Verification diagnostics include
task-level call counts, token totals, provider-call elapsed time and errors,
retry stages and avoided duplicate negative reviews. This instrumentation
does not measure server-wide latency or provider-internal retry counts.
The redundant re-rendered SQL AST was removed from reviewer prompts; actual
SQL and the authorized schema remain.

Eight additional independently authored business-shaped reference questions
are stored in backend/app/evaluation/business_expansion.draft.json. They
cover patrols, incidents, documents and site snapshots, including zero-match
counts, distinct independent measures, anti-joins and multilingual questions.
They are draft evaluation artifacts, not approved business definitions or
runtime examples. Do not merge into the scored manifest before independent
semantic review and nonempty reference execution on a disposable fixture.
The original reviewed 100-case manifest and release gate remain unchanged.
No measured live latency or accuracy improvement is claimed.


## Increment 8: final integration and operator acceptance

The implementation is not evidence of 99% live accuracy. Keep the original
database unchanged and use a disposable restored copy with read-only business
credentials. Back up the application database before applying its migration.
Run all commands from the project root in the configured Python environment;
no Docker is required for an existing local MariaDB/PostgreSQL/Redis/Qdrant
installation. Do not commit local secrets or generated metadata/reports.

1. Run the offline suite and frontend build. Confirm the factory-pilot CI
   also passes. Review the PR before any deployment.
2. Configure the local environment from .env.example. Use approved LLM
   credentials and strong JWT secret; do not share them in chat or GitHub.
3. Apply the application migration (not the business database):
   `cd backend && alembic upgrade head`, then return to the project root.
4. Run configuration and live read-only preflight:

```bash
PYTHONPATH=backend python -m app.evaluation.readiness
PYTHONPATH=backend python -m app.evaluation.readiness --live
```

   This checks structural inventory, metadata eligibility, benchmark coverage,
   configuration, business DB identity/SELECT-only grants and catalog
   matching, application DB identity/migration head, and published metadata
   count. It does not contact the LLM or prove every dependency is healthy.
   Check /ready and application logs separately. Live checks are optional and
   require configured services. Set SQL_SCHEMA_DRIFT_CHECK=true before the
   acceptance run. Enable detailed drift only after driver normalization
   has been verified.
5. Generate private proposals after authorizing metadata transmission:

```bash
PYTHONPATH=backend python -m app.onboarding.table_intelligence
PYTHONPATH=backend python -m app.onboarding.table_intelligence --propose --allow-metadata-to-provider
```

   Not all physical metadata is provider-eligible: sensitive and
   credential-like identifiers are intentionally omitted. Review the draft
   via the opt-in admin UI or the operator CLI. Confirm all appropriate
   descriptions and publish; verify the current binding and coverage.
   Enable SEMANTIC_TABLE_REGISTRY_ENABLED=true only after review, restart the
   application, and verify runtime behavior. Semantic ranking is optional.
6. Run the original reviewed benchmark against the same controlled database
   snapshot and model configuration as the baseline, keeping reports private:

```bash
python scripts/acceptance/live_benchmark.py --email ADMIN_EMAIL --output storage/private/acceptance/after-reviewed.json --suite reviewed --confirm-live-model-calls
```

   For structural coverage, enable BENCHMARK_STRUCTURAL_SUITE_ENABLED=true,
   restart and use --suite structural with a different output path.
   The original 100-case suite stays separate from generated structural
   smoke cases. Draft business expansion questions need independent review.
7. Compare the original and new reviewed reports:

```bash
PYTHONPATH=backend python -m app.evaluation.compare_runs --before storage/private/acceptance/before-reviewed.json --after storage/private/acceptance/after-reviewed.json
```

   Only identical IDs, questions and categories are compared; reference
   hashes are checked and missing legacy evidence is flagged. Results use
   first attempts, not best-of-retry. Latency and call samples are reported
   separately. The comparison cannot itself establish the same fixture,
   provider or configuration, so record those externally.
8. Obtain independent human SQL semantic reviews bound to each executed
   first-attempt SQL hash and apply the existing release gate:

```bash
PYTHONPATH=backend python -m app.evaluation.release_gate --manifest backend/app/evaluation/questions.json --report storage/private/acceptance/after-reviewed.json --reviews storage/private/acceptance/independent-reviews.json --target 99 --minimum-cases 100
```

   A gate pass is not a production approval. Require a separate security and
   operational review, rollback plan, and coverage assessment. Missing
   evidence is not accuracy, and structural counts do not replace business
   validation. On failure, retain the report, diagnose failing stages, fix
   generically, and rerun on independent fixtures; never tune to case IDs.

Rollback: revert the deployment to its prior tested revision and compatible
configuration. Turn off descriptive runtime hints and ranking independently
if needed; preserve the registry history. Do not run a destructive migration
downgrade on a populated application database without a reviewed backup and
recovery plan.


### Final verification checks

The offline CI now exercises the full readiness report on the bundled
security-company catalog, rather than just testing configuration booleans.
The disposable factory pilot additionally runs the live read-only readiness
checks against its MariaDB and PostgreSQL services. CI deliberately has no
LLM credentials and must never be interpreted as live model accuracy.
Metadata readiness counts both eligible tables and eligible columns;
publishing only some column descriptions is not full review coverage.
The comparison utility supports the actual chat export's separate
workflow_llm_calls and engine_llm_calls counters, counts only complete
usage samples, and reports their sum without double counting. The live
benchmark remains an explicit operator task.


### Generic semantic proof completion increment

Typed physical obligations now include explicitly requested literal root
predicates and plain direct-FK presence/absence for ordinary unregistered
tables. The checker recognizes mandatory conjunctive WHERE comparisons,
positive inner FK joins and simple correlated EXISTS/NOT EXISTS. OR,
conditional aggregate predicates, indirect relationships, derived root
filters and arbitrary equivalent formulations remain outside these proof
shapes and require independent review or rewriting. A row count can use a
non-null key rather than COUNT(*) where no fanout or outer-null extension
is possible. Cardinality uses complete declared unique keys, not a column
KEY flag. Replacement contracts are checked against the authorized catalog
as well as the candidate SQL; no permission or business definition changes.


The offline suite now exercises proposal generation across the complete
bundled catalog with a scripted provider, checking exact allowed schema
coverage and scope binding. Synthetic fixture descriptions are never
published, shipped as business metadata, or interpreted as live AI accuracy.
Plain direct existence proofs reject extra child restrictions: absence of
a filtered subset does not imply absence of all related records.


### SQL boundary and derived relationship audit

Reject MySQL/MariaDB executable comment markers and optimizer hints before
parsing, as well as session variables, assignment expressions, locking
reads and additional stateful/session functions. Special comment markers
are conservatively forbidden even inside string literals. Ordinary comments
remain supported. Read-only database grants and session enforcement remain
independent controls. This is not a formal security proof of every server
extension or stored function.

Plain physical COUNT obligations no longer treat a conditional COUNT(CASE)
as an unconditional count. Traceable derived join columns must match a
complete declared physical relationship; joins on expressions whose physical
origins cannot be resolved still need independent semantic review. The
parent-aggregate check now uses declared complete unique keys rather than
column KEY flags. These checks cover supported shapes, not arbitrary SQL
equivalence.

The scripted LangGraph regression also covers an English request followed by a Spanish projection change and a Roman Urdu date correction. It checks the preserved site/date constraints and current language routing, not live language-model understanding or translation quality.


## Consolidated release candidate: RAG, hybrid and relationship coverage

Document ingestion validates filenames before filesystem operations, caps upload
reads and query retrieval limits, and defaults new non-admin uploads to an
owner-only audience unless explicitly shared with their own role. Existing
documents and audiences are not migrated or modified automatically. Existing
same-owner duplicate uploads preserve the original record and audience.
Application DB status and ACLs are rechecked after Qdrant candidate retrieval
and before any provider receives passages. Deleted, failed, stale or mismatched
points are rejected. Vector writes and deletes wait for acknowledgment.
The direct document answer API now requires an independent grounding verdict;
an in-range citation alone does not establish relevance or support.

The LangGraph supervisor's hybrid source questions are executed once each,
without a second model rewriting filters or retrying denied queries. The
original agent-tool utility remains available but is not on this hybrid path.
Unverified database outcomes are not usable evidence; rejected document drafts
are not replaced with unrelated raw passages. Partial answers clearly identify
missing evidence. This trades speculative replanning for bounded predictable
execution and preserves existing authorization controls.

A separate optional catalog-derived relationship smoke suite tests positive
and negative existence for complete authorized FK groups, including composite
and self references. It is distinct from the 202 single-table structural
cases and 100 reviewed business cases. Inspect without LLM calls:

```bash
PYTHONPATH=backend python -m app.evaluation.relationship_suite
```

Enable BENCHMARK_RELATIONSHIP_SUITE_ENABLED=true only for a dedicated
evaluation deployment and use --suite relationships in the live benchmark
CLI. References must pass the existing SQL validator; excluded shapes are
reported. Actual business questions, reference fixtures and independent
semantic review remain necessary for accuracy acceptance.

Physical measure proof now recognizes non-null child-key counts on LEFT
JOINs, complete non-null DISTINCT identities and simple row-preserving
derived projections; grouped outputs can be traced through direct derived
projection wrappers. It rejects deduplicated or arithmetic-transformed
source measures in these restricted proofs. SQL equivalence across all
possible queries is not claimed.

Offline acceptance includes document authorization, grounding, hybrid
branch preservation and response-format tests. Factory acceptance exercises
real PostgreSQL/Qdrant permissions and deletion with deterministic test
vectors, not actual embedding-model or LLM quality. The original security
company data and active deployment are untouched. The implementation can
be handed over as a release candidate only after CI passes; real metadata
publication, actual live benchmark, human semantic review and deployment
approval are operational acceptance steps, not automated guarantees.
