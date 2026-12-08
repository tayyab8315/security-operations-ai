# Canonical intent foundation and generic prompt contracts

Draft increment after contextual review. Active extraction, joint planning and reconciliation schemas now use GenericRequirements; the internal Requirements compatibility model remains for historical callers/tests. Runtime payloads no longer include empty legacy fields. Generic prompts replace specific business examples with entity/relationship semantics.

A new lock_intent graph node seals the routing interpretation, source subquestions, advisory structured intent, principal/conversation binding and reference context digest before any retrieval. Real retrieval calls validate the seal. SQL engine checks the same original question, branch question and advisory fields. The seal uses a deterministic SHA-256 fingerprint for accidental mutation detection, not a signature or authorization control.

Verified database turns retain bounded semantic obligations and initial/final digests, including explicit reconciliation status, as historical reference context. The LLM-facing reference is not current evidence. No database migration is required for the JSON checkpoint state.

Limits: the seal does not prove that routing or extracted semantics are correct. Fields remain advisory, and existing independently checked requirements reconciliation is still supported. Complete typed canonical business constraints, intent-only revalidation of revisions, prompt registry, full removal of internal legacy compatibility, dialect abstraction, RAG recovery, provider lifecycle, live accuracy/performance and multi-tenant support remain. Do not merge without live release evidence.
