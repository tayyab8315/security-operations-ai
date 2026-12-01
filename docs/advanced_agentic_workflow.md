# Advanced agentic workflow — development branch

This branch introduces a conservative security hardening pass and bounded
native tool use for hybrid requests. Simple database/document routes retain
the existing handlers. The gateway sends optional native function schemas
to the configured planning model. A maximum of three planning rounds and
four model-requested tool invocations is allowed; missing tools fall back
to the existing trusted handlers. A denied result is not retried.

Answer generation checks numerical claims and citation markers and requests
an independent structured semantic review, with at most one revision. If
review is unavailable or rejects both drafts, a deterministic evidence
summary/excerpt is returned. The critic is not a proof of factual correctness.

The SQL validator now resolves physical sources by scope, rejects projection
wildcards and external schema references, and the guard scope check requires
a mandatory WHERE restriction for every personal-record alias. Complex
nested personal-record queries are intentionally denied until proven safe.
The SQL reference date uses the server's current calendar date.

## Validation status

New offline regression cases are included; the development environment
could not clone GitHub due to DNS restrictions and lacks SQLGlot, so neither
the full test suite nor live provider/database integration has been run.
Do not merge/deploy without running the tests in the configured project
environment. The original database is unchanged.

## Remaining work

- Database-enforced row/tenant-level security for all roles and sensitive
  data export controls; confirm business access rules with the owner.
- Multilingual normalization, semantic schema retrieval and adaptive RAG.
- Semantic SQL-plan verification and robust cross-source reasoning.
- Test provider-specific native tool support, quotas and fallback behavior.
- Independent evaluation against a representative labelled benchmark.
