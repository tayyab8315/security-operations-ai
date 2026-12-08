# Task-specific model routing and provider authorization

LLM_TASK_POLICIES is an operator-defined JSON map keyed by routing, planning, sql, rag, verification or response. Example:
```dotenv
LLM_TASK_POLICIES='{"sql":{"providers":["gemini"],"gemini_models":["gemini-3.1-flash-lite"],"http_attempt_limit":2},"rag":{"providers":["openrouter"],"input_budget_bytes":20000}}'
```
This is illustrative; use the actual deployment-approved model inventory. Omitted tasks retain configured global routing. Explicit provider order controls the eligible provider sequence. Model lists restrict the existing configured primary/fallback inventory, retaining its order; they cannot introduce a new model. An unavailable authorized route fails closed before network I/O rather than falling back outside the policy. Task-specific positive limits tighten global input-byte and HTTP-attempt budgets, never loosen them. Global zero limits remain supported. Invalid tasks, duplicate/empty lists, unknown providers, extra keys and invalid limits fail validation.

The gateway resolves a frozen routing snapshot at the start of each logical completion. Existing cooldowns, rate-limit handling, authentication error behavior and OpenRouter upstream provider allowlist remain unchanged. config_check reports per-task route availability and the first eligible model without network calls. No user or LLM content can supply a routing policy through the chat interface.

Five new regression test functions (including seven invalid-configuration cases) exercise restricted fallback, provider ordering, model intersection, unavailable authorized routes and task budget enforcement.

Limitations: this is deployment-wide task policy, not tenant-specific egress authorization. OpenRouter upstream actual serving model/provider attestations are not independently verified. It does not implement task-specific time deadlines, output token budgets or a global turn HTTP-count budget. Default empty policy preserves existing behavior; operators must explicitly restrict the sensitive tasks. No live latency or accuracy claim. Keep PR #14 draft pending acceptance.
