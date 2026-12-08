# Provider reliability — bounded HTTP retries

The gateway now shares one attempt budget across every provider/model and retry in a single logical chat call. Default LLM_HTTP_ATTEMPT_LIMIT=8; zero disables the count cap but retains time and model limits. The count is consumed before an HTTP attempt and successful usage reports http_attempts. This is per logical completion, not an entire LangGraph turn. The existing cooperative turn deadline remains in force.

HTTP 429 and 5xx Retry-After headers accept delta seconds and HTTP dates. Exponential delays are bounded by LLM_RETRY_MAX_WAIT_SECONDS (default 8) and the remaining turn deadline. A longer required delay is declined rather than retrying prematurely within that model sequence. The failed model enters cooldown for the larger of the configured default and the provider hint capped by LLM_RETRY_AFTER_COOLDOWN_CAP_SECONDS (default 300). Cooldowns use the existing optional process-shared runtime or instance-local registry. Other configured models/providers remain eligible; this is not a provider-wide rate-limit guarantee. HTTP 400/401/403 still fail immediately without failover.

Four mocked regressions cover aggregate attempt cap, long delay skip and cooldown, short delay honor, and HTTP-date/invalid header parsing. No network calls are made by those tests.

Limitations: no global per-turn HTTP count, distributed circuit breaker, task-specific provider authorization, or hard wall-clock cancellation. Cooldown hints are bounded deliberately; quota scope is not inferred from provider responses. Default attempt and wait limits change behavior for deployments with many fallbacks; operators may tune them. No live performance or accuracy claim. Keep PR #14 draft.
