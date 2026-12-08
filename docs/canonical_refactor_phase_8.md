# Prompt input budget — initial gateway guard

All logical gateway calls now measure the UTF-8 serialized message and tool-schema size before provider selection. The optional LLM_INPUT_BUDGET_BYTES setting (default 0, disabled) rejects oversized requests before any provider call when configured. The guard does not truncate questions, history, schema, tool definitions or evidence; dropping a constraint to fit a budget would invalidate the fixed intent. Logs contain only byte counts and task labels, never message content. The error carries a safe public message and a stable prompt_budget_exceeded code.

Tests cover pre-provider rejection, multilingual byte measurement, tool schema inclusion, exact boundary acceptance, disabled enforcement and unchanged successful message transmission.

This is a byte-size limit, not a model-specific tokenizer, context-window guarantee, output budget or cost estimate. It excludes provider-specific envelope fields. Deployment operators must choose limits based on measured authorized workloads; no default rejection threshold is assumed before live evaluation. Per-task/provider token budgets, progressive authorized schema retrieval, evidence selection, precise composition attribution and redundant prompt analysis are still pending. Existing authorization and provider failover behavior are unchanged for requests within the limit. No live accuracy claim is made.

The branch already contained the third registry migration at 2436803 (24 base prompts and seven fragments) when this increment began. No prior changes were overwritten. Keep PR #14 in draft until acceptance gates pass.
