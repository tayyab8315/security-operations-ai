# Gemini LLM Provider — Design, Configuration, Activation

**Status:** Implemented (code + mocked tests). Activation is pending the
owner placing `GEMINI_API_KEY` in the project `.env` (see *Activation
steps*). Until then the default behaviour is unchanged: OpenRouter is
the primary provider.

## Why

OpenRouter's free tier allows 50 requests/day account-wide, which
repeatedly blocked Phase 5/6 live testing. Google Gemini's free tier for
`gemini-2.5-flash` is ~1,500 requests/day (verified 2026-12-01; limits
are Google's and may change). The owner chose Gemini as the additional
provider, with OpenRouter kept as failover.

## Design

Both providers expose an **OpenAI-compatible** chat-completions API, so
`backend/app/llm/gateway.py` uses ONE shared call path
(`_call_provider`) for both; only the endpoint, key, model resolution
and payload extras differ:

| Aspect | OpenRouter | Gemini |
|---|---|---|
| Base URL | `OPENROUTER_BASE_URL` (default `https://openrouter.ai/api/v1`) | `GEMINI_BASE_URL` (default `https://generativelanguage.googleapis.com/v1beta/openai`) |
| Auth | `Authorization: Bearer <OPENROUTER_API_KEY>` | `Authorization: Bearer <GEMINI_API_KEY>` |
| Model per task | `OPENROUTER_MODEL_<TASK>` | `GEMINI_MODEL_<TASK>`, falling back to `GEMINI_MODEL` (default `gemini-2.5-flash`) |
| Extra payload | `provider.only` allowlist (`OPENROUTER_ALLOWED_PROVIDERS`) | `max_tokens` floor (see below); NO OpenRouter routing field is sent |
| Timeout / retries | `OPENROUTER_TIMEOUT_SECONDS` / `OPENROUTER_MAX_RETRIES` | `GEMINI_TIMEOUT_SECONDS` / `GEMINI_MAX_RETRIES` |

The historical class name `OpenRouterGateway` is kept for callers
(`LLMGateway` is an alias). The gateway's public interface
(`chat`, `chat_structured`, `config_check`, `ping`) is unchanged, so the
Text-to-SQL engine, RAG service and LangGraph workflow needed no edits.

### Provider annotation

Every successful response body is annotated with the provider that
served the call: `body["provider"]` and `body["usage"]["provider"]`
(`"openrouter"` or `"gemini"`). Failovers are also logged at WARNING
level by the gateway logger.

## Configuration

All variables live in `.env` (see `.env.example`); defaults are in
`backend/app/core/config.py`.

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PRIMARY_PROVIDER` | `openrouter` | Provider tried first: `openrouter` or `gemini` (anything else normalises to `openrouter`) |
| `GEMINI_API_KEY` | *(empty)* | Gemini API key; empty = provider not configured, never called |
| `GEMINI_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai` | OpenAI-compatible Gemini endpoint |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Default Gemini model for all tasks |
| `GEMINI_MODEL_ROUTING` / `_PLANNING` / `_SQL` / `_RAG` / `_VERIFICATION` / `_RESPONSE` | *(empty)* | Per-task overrides; empty = use `GEMINI_MODEL` |
| `GEMINI_TIMEOUT_SECONDS` | `60` | Per-attempt HTTP timeout |
| `GEMINI_MAX_RETRIES` | `2` | Bounded retries (exponential backoff) on transient errors before failover |
| `GEMINI_MAX_TOKENS` | `2048` | Minimum `max_tokens` budget on Gemini calls (see below) |

## Failover rules

1. Providers are tried in order: primary first, then the other — each
   ONLY if its API key is configured. If no key is configured at all,
   calls raise `NotConfiguredError` and `config_check()` reports the gap
   (no network traffic), exactly as before.
2. Within a provider, transient failures (HTTP 429, HTTP 5xx, transport
   errors/timeouts) are retried with the provider's existing bounded
   backoff (`*_MAX_RETRIES`).
3. If the primary still fails transiently, the SAME request is retried
   ONCE on the other provider (which applies its own bounded retries).
4. HTTP 400/401/403 and other non-transient 4xx are configuration/auth
   errors: they raise immediately — **no retry, no failover** — so a bad
   key or bad request is never masked. (This also tightens the previous
   OpenRouter-only behaviour, which retried even 4xx within the same
   provider before surfacing them.)
5. Caller semantics are untouched: the Text-to-SQL engine's
   self-correction, the workflow's verification, etc. see the same
   `chat()` contract as before.

## Gemini thinking-token floor

`gemini-2.5-flash` spends output tokens on internal "thinking" before
emitting visible text. If `max_tokens` is small, the whole budget can be
consumed by thinking and the visible completion comes back empty.
Gemini calls therefore always carry `max_tokens = max(caller_value,
GEMINI_MAX_TOKENS)` with a default floor of **2048** (comfortably above
the 1024 minimum). OpenRouter calls are unchanged: `max_tokens` is sent
only when a caller explicitly passes the new optional `chat(...,
max_tokens=...)` argument.

## Activation steps (owner / parent agent)

1. Add the key to the project `.env` (it is git-ignored; never commit
   it):
   ```
   GEMINI_API_KEY=<the key>
   ```
2. Make Gemini primary:
   ```
   LLM_PRIMARY_PROVIDER=gemini
   ```
   (Optional: set any `GEMINI_MODEL_<TASK>` overrides.)
3. Restart the backend so settings reload.
4. Verify: `GET /ready` / health — the `llm_gateway` check reports
   configured with reason `API key present (gemini)`; the next chat /
   query response body carries `"provider": "gemini"` in its usage.

Rollback is the reverse: set `LLM_PRIMARY_PROVIDER=openrouter` (or
remove it) and restart. Removing `GEMINI_API_KEY` disables Gemini
entirely, including as a failover target.

## Tests

`backend/tests/test_gateway_providers.py` — 11 tests, all HTTP mocked by
monkeypatching `httpx.Client` (zero live calls):

- Gemini primary success: exact URL
  (`…/v1beta/openai/chat/completions`), `Bearer` key, per-task model
  override, `max_tokens` floor ≥ 1024, no OpenRouter routing field,
  `provider` present in body + usage.
- Gemini default model (`gemini-2.5-flash`) and 2048 floor.
- Gemini 429 → failover to OpenRouter (allowlist payload intact,
  `provider: openrouter`).
- Gemini timeout (`httpx.ConnectTimeout`) → failover to OpenRouter.
- Gemini 401 → error surfaces, exactly ONE HTTP call (no failover).
- Gemini 400 → same, no failover.
- OpenRouter primary (default, `LLM_PRIMARY_PROVIDER` unset): behaviour
  unchanged — single OpenRouter call, no `max_tokens` injected.
- OpenRouter 429 → failover to Gemini.
- No keys configured → `config_check` unconfigured + `NotConfiguredError`,
  zero HTTP calls.
- `config_check` reports Gemini primary + per-provider configuration.
- `gemini_model_for` fallback/override + unknown-task error.

Result (2026-12-01): **11/11 new tests pass**; together with
`tests/test_config.py`, **15/15 pass**. Routine backend suite: see the
run summary in the delivery report — the only failures are the known
live-LLM tests failing on OpenRouter 429 quota, unchanged by this work.

## Privacy note

The Gemini free tier's terms allow Google to use free-tier prompts for
model improvement (flagged to the owner at selection time). The existing
ground rules are unchanged: sensitive columns (passwords, tokens, bank
details) are never sent to any LLM provider, and company document text
is never stored in this repository.
