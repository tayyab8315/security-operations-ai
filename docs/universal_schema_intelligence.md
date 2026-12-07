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
