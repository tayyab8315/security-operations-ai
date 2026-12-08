# Canonical intelligence refactor: first guarded increment

Baseline: 492b5abc6a9ccbb39aa9b94ce932071caf9316dc. The current business database and permissions are unchanged.

- Independently review contextual retrieval even when the proposal labels it new. A same-route replacement needs a fresh review; unresolved disagreement becomes clarification.
- Remove the text-equality proxy for semantic completeness.
- Supply reference history to independent SQL review and metric confirmation separately from planning context.
- Reject unrequested subtype-discriminating predicates in direct nonconditional scalar counts of registered entities. Derive columns from approved entity metadata; tests include an unrelated domain. Explicit typed restrictions must match the actual predicate.
- Retain deterministic SQL authorization and existing row scope checks.

Limits: the context review adds calls for retrieval with prior substantive context. The scalar guard does not prove arbitrary query equivalence or correct a wrongly established entity contract. Full canonical intent, prompt registry consolidation, RAG, provider resilience and multi-tenant refactoring remain. Scripted tests prove code behavior, not live model interpretation. Do not merge before reviewed live acceptance.
