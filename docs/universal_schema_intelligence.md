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
