# Native LangGraph contextual memory

The existing graph uses MessagesState/add_messages and the existing
PostgresSaver. Each conversation thread maintains bounded user/assistant
messages, the previous resolved intent, a bounded last verified result
sample, and an outstanding clarification containing the original request.
The existing routing call semantically classifies the relationship
(new, follow_up, clarification_answer); it receives the same historical
context on its existing scope-review path. No follow-up keywords,
question-specific SQL templates, or new mandatory model calls.

Only a genuine follow-up passes history into database requirement
extraction, selection, generation, independent review, and answer
interpretation. A clarification answer inherits the original requested
operation and conditions. Historical values are reference context only.
Fresh authorized SQL/RAG retrieval and current evidence checks remain
mandatory; no previous result is copied as a current result.

Active memory is bounded to eight turns and a limited sample of five
verified result rows. Message pruning limits active state, not the
retention of historical Postgres checkpoints. The chat message log remains
unchanged. New state is bound to authenticated user, role, business
identity and company profile/deployment. A mismatch clears contextual
memory. Pre-upgrade checkpoints lacking that binding start with fresh
context (their visible chat history is not deleted). This avoids blindly
importing potentially privileged historical answers. Existing authorization,
scope review and SQL validators still apply.

Offline tests use InMemorySaver and scripted routing decisions across
multiple workflow instances and threads. They test state propagation,
clarification lifecycle, fresh retrieval, bounded context and role/thread
isolation, not model semantic accuracy. Run real multilingual multi-turn
conversations after deployment to measure model performance.

No migration, new dependency, frontend change, or environment variable is
required. Existing checkpoints remain readable; new fields are additive.
