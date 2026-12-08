"""LLM gateway (spec §10) — multi-provider, configuration-driven.

Providers (both expose an OpenAI-compatible chat-completions API, so one
shared call path serves both):

- **OpenRouter** (original provider): per-task models via
  OPENROUTER_MODEL_<TASK>, provider allowlist enforced on every request.
- **Google Gemini**: via https://generativelanguage.googleapis.com/v1beta/openai
  with per-task models via GEMINI_MODEL_<TASK> (falling back to GEMINI_MODEL).

Provider selection & failover:

- LLM_PRIMARY_PROVIDER (``openrouter`` | ``gemini``, default ``openrouter``)
  picks the provider tried first.
- On a TRANSIENT failure of the primary (HTTP 429, HTTP 5xx, or a
  transport error/timeout) after its bounded retries, the SAME request is
  retried once on the other provider — but only when that provider's key
  is configured.
- HTTP 400/401/403 (and other non-transient 4xx) are configuration/auth
  errors: they surface immediately, with NO retry and NO failover.
- The decoded response body is annotated with the provider that served
  the call: ``body["provider"]`` and ``body["usage"]["provider"]``.
- NO fake completions: when no provider key is configured, every call
  raises NotConfiguredError and config_check() reports the gap without
  any network traffic.

Gemini thinking-token note: gemini-2.5-flash spends output tokens on
internal thinking, so Gemini requests always carry a max_tokens budget of
at least Settings.gemini_max_tokens (default 2048) to avoid empty visible
output; see docs/gemini_provider.md.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import AppError, NotConfiguredError
from app.llm.budget import bounded_timeout, remaining_seconds, record_turn_usage
from app.llm.retry_policy import AttemptBudget, retry_after_seconds, retry_delay
from app.core.logging import get_logger

log = get_logger("llm.gateway")

from app.llm.task_policy import TASKS, PROVIDERS, resolve_task_policy


class _ModelUnavailableError(AppError):
    pass


class _TransientError(AppError):
    """Retryable provider failure (HTTP 429 / 5xx / transport / timeout)."""

    def __init__(self, message, *, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


@dataclass
class GatewayStatus:
    configured: bool
    reason: str
    models: dict[str, str]
    allowed_providers: list[str]
    primary_provider: str = "openrouter"
    provider_configured: dict[str, bool] = field(default_factory=dict)
    task_configured: dict[str, bool] = field(default_factory=dict)


@dataclass(frozen=True)
class _ProviderEndpoint:
    name: str
    base_url: str
    api_key: str
    timeout_seconds: float
    max_retries: int


class OpenRouterGateway:
    """Historical class name kept for callers; now serves both providers."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._cooldowns: dict[tuple[str, str], float] = {}
        from app.llm.runtime import runtime
        self._runtime = runtime if self.settings.llm_shared_runtime_enabled else None

    # -- configuration ---------------------------------------------------
    def _endpoint(self, provider: str) -> _ProviderEndpoint:
        s = self.settings
        if provider == "gemini":
            return _ProviderEndpoint(
                name="gemini",
                base_url=s.gemini_base_url,
                api_key=s.gemini_api_key,
                timeout_seconds=s.gemini_timeout_seconds,
                max_retries=s.gemini_max_retries,
            )
        return _ProviderEndpoint(
            name="openrouter",
            base_url=s.openrouter_base_url,
            api_key=s.openrouter_api_key,
            timeout_seconds=s.openrouter_timeout_seconds,
            max_retries=s.openrouter_max_retries,
        )

    def _providers_in_order(self) -> list[str]:
        """Configured providers, primary first (failover order)."""
        primary = self.settings.primary_provider
        ordered = [primary] + [p for p in PROVIDERS if p != primary]
        return [p for p in ordered if self.settings.provider_configured(p)]

    def config_check(self) -> GatewayStatus:
        """Report gateway readiness. Makes NO network call."""
        configured_map = {p: self.settings.provider_configured(p) for p in PROVIDERS}
        primary = self.settings.primary_provider
        in_order = self._providers_in_order()
        if not in_order:
            return GatewayStatus(
                configured=False,
                reason="No LLM provider configured: OPENROUTER_API_KEY and GEMINI_API_KEY are not set",
                models={task: self.settings.model_for_provider(primary, task) for task in TASKS},
                allowed_providers=self.settings.allowed_providers,
                primary_provider=primary,
                provider_configured=configured_map,
                task_configured={task: False for task in TASKS},
            )
        serving = in_order[0]
        policies = {task: resolve_task_policy(self.settings, task) for task in TASKS}
        task_configured = {task: bool(policy.routes) for task, policy in policies.items()}
        models = {task: policy.routes[0][1][0] if policy.routes else ""
                  for task, policy in policies.items()}
        if serving == primary:
            reason = f"API key present ({primary})"
        else:
            reason = f"Primary provider {primary} not configured; serving via {serving}"
        if not all(task_configured.values()):
            reason = "One or more LLM tasks have no authorized configured route"
        return GatewayStatus(
            configured=all(task_configured.values()),
            reason=reason,
            models=models,
            allowed_providers=self.settings.allowed_providers,
            primary_provider=primary,
            provider_configured=configured_map,
            task_configured=task_configured,
        )

    def ping(self) -> GatewayStatus:
        """Alias of config_check kept for health endpoints (no network I/O)."""
        return self.config_check()

    # -- calls -------------------------------------------------------------
    def _require_configured(self) -> list[str]:
        in_order = self._providers_in_order()
        if not in_order:
            raise NotConfiguredError(
                "LLM gateway is not configured: OPENROUTER_API_KEY and GEMINI_API_KEY are missing"
            )
        return in_order

    @staticmethod
    def _sanitize_no_proxy() -> None:
        # Environment note: this VM reaches the internet only through the
        # egress proxy in HTTPS_PROXY, and its NO_PROXY value contains
        # bracketed IPv6 entries (e.g. "[::1]") that httpx cannot parse —
        # client construction crashes on them. Sanitize NO_PROXY in-process
        # to the plain loopback entries before creating the client.
        for var in ("NO_PROXY", "no_proxy"):
            value = os.environ.get(var, "")
            if "[" in value:
                os.environ[var] = "localhost,127.0.0.1"

    def _build_payload(
        self,
        provider: str,
        *,
        task: str,
        messages: list[dict],
        structured: bool,
        temperature: float,
        max_tokens: int | None,
        tools: list[dict] | None = None,
        model: str | None = None,
    ) -> dict:
        payload: dict = {
            "model": model or self.settings.model_for_provider(provider, task),
            "messages": messages,
            "temperature": temperature,
        }
        if provider == "openrouter":
            # OpenRouter-specific provider routing allowlist.
            payload["provider"] = {"only": self.settings.allowed_providers}
            if max_tokens is not None:
                payload["max_tokens"] = max_tokens
        else:  # gemini
            # gemini-2.5-flash burns output tokens on internal thinking;
            # enforce the configured floor so visible output is not empty.
            payload["max_tokens"] = max(
                max_tokens or 0, self.settings.gemini_max_tokens
            )
        if tools:
            if structured:
                raise ValueError("structured output and native tools are separate modes")
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if structured:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def _call_provider(
        self,
        provider: str,
        *,
        task: str,
        messages: list[dict],
        structured: bool,
        temperature: float,
        max_tokens: int | None,
        tools: list[dict] | None = None,
        model: str | None = None,
        attempts: AttemptBudget | None = None,
    ) -> dict:
        """One provider's bounded-retry call sequence (shared call path).

        Raises _TransientError after retries on 429/5xx/transport errors,
        AppError immediately on non-transient HTTP errors (400/401/403...).
        """
        endpoint = self._endpoint(provider)
        payload = self._build_payload(
            provider,
            task=task,
            messages=messages,
            structured=structured,
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools,
            model=model,
        )
        headers = {
            "Authorization": f"Bearer {endpoint.api_key}",
            "Content-Type": "application/json",
        }
        url = f"{endpoint.base_url.rstrip('/')}/chat/completions"
        self._sanitize_no_proxy()
        last_exc: Exception | None = None
        attempts = attempts if attempts is not None else AttemptBudget(self.settings.llm_http_attempt_limit)
        for attempt in range(max(0, endpoint.max_retries) + 1):
            started = time.perf_counter()
            try:
                attempts.claim()
                timeout = bounded_timeout(endpoint.timeout_seconds)
                pooled = (self._runtime.client(self._runtime.scope(provider, endpoint.base_url, endpoint.api_key))
                          if self._runtime is not None else None)
                if pooled is not None:
                    resp = pooled.post(url, json=payload, headers=headers,
                                       timeout=bounded_timeout(endpoint.timeout_seconds))
                else:
                    with httpx.Client(timeout=timeout) as client:
                        resp = client.post(url, json=payload, headers=headers)
                log.info("llm_attempt task=%s provider=%s model=%s attempt=%d http_status=%d elapsed_ms=%d",
                         task, provider, payload["model"], attempt+1, resp.status_code,
                         round((time.perf_counter()-started)*1000))
                remaining_seconds()
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise _TransientError(
                        f"{provider} transient error: HTTP {resp.status_code}",
                        retry_after=retry_after_seconds(getattr(resp, "headers", None)),
                    )
                if resp.status_code == 404:
                    raise _ModelUnavailableError(f"{provider} model unavailable: HTTP 404")
                if resp.status_code >= 400:
                    # Config/auth errors must surface: no retry, no failover.
                    raise AppError(f"{provider} error: HTTP {resp.status_code}")
                body = resp.json()
                body["provider"] = provider
                body["model"] = body.get("model") or payload["model"]
                usage = body.get("usage")
                if not isinstance(usage, dict):
                    usage = {}
                    body["usage"] = usage
                usage["provider"] = provider
                record_turn_usage(usage)
                return body
            except _TransientError as exc:
                last_exc = exc
                if attempt >= endpoint.max_retries or not attempts.available():
                    break
                delay = retry_delay(attempt, exc.retry_after, max_wait=self.settings.llm_retry_max_wait_seconds)
                if delay is None:
                    break
                time.sleep(delay)
            except httpx.HTTPError as exc:
                log.warning("llm_transport_failure task=%s provider=%s model=%s attempt=%d error=%s elapsed_ms=%d",
                            task, provider, payload["model"], attempt+1, type(exc).__name__,
                            round((time.perf_counter()-started)*1000))
                last_exc = _TransientError(
                    f"{provider} transport error: {type(exc).__name__}"
                )
                if attempt >= endpoint.max_retries or not attempts.available():
                    break
                delay = retry_delay(attempt, None, max_wait=self.settings.llm_retry_max_wait_seconds)
                if delay is None:
                    break
                time.sleep(delay)
        assert last_exc is not None
        raise last_exc

    def chat(
        self,
        *,
        task: str,
        messages: list[dict],
        structured: bool = False,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        tools: list[dict] | None = None,
    ) -> dict:
        """One chat completion. Returns the decoded JSON body, annotated
        with the serving provider (``body["provider"]``).

        Tries the primary provider first; on transient failure fails over
        ONCE to the other provider when it is configured. Raises
        NotConfiguredError when no provider key is configured, AppError on
        provider/HTTP failure.
        """
        policy = resolve_task_policy(self.settings, task)
        if not policy.routes:
            raise NotConfiguredError("No authorized configured LLM route for this task")
        from app.llm.prompt_registry import identify_prompt
        prompt = identify_prompt(messages, task=task)
        if prompt is not None:
            log.info("llm_prompt task=%s prompt_id=%s prompt_version=%s template_sha256=%s",
                     task, prompt.prompt_id, prompt.version, prompt.template_sha256)
        else:
            log.info("llm_prompt task=%s prompt_id=unregistered", task)
        from app.llm.prompt_budget import check_prompt_budget
        measured = check_prompt_budget(messages, tools, limit=policy.input_budget_bytes)
        log.info("llm_input_size task=%s message_bytes=%s tool_bytes=%s",
                 task, measured.message_bytes, measured.tool_bytes)
        last_failure: AppError | None = None
        attempts = AttemptBudget(policy.http_attempt_limit)
        for provider, models in policy.routes:
            for model in models:
                remaining_seconds()
                if not attempts.available():
                    from app.llm.retry_policy import AttemptBudgetExceeded
                    raise AttemptBudgetExceeded()
                key = (provider, model)
                endpoint = self._endpoint(provider)
                shared_key = ((*self._runtime.scope(provider, endpoint.base_url, endpoint.api_key), model)
                              if self._runtime is not None else None)
                cooling = (self._runtime.cooling(shared_key) if self._runtime is not None
                           else self._cooldowns.get(key, 0) > time.monotonic())
                if cooling:
                    log.info("llm_cooldown_skip task=%s provider=%s model=%s", task, provider, model)
                    continue
                try:
                    body = self._call_provider(provider, task=task, messages=messages,
                        structured=structured, temperature=temperature, max_tokens=max_tokens,
                        tools=tools, model=model, attempts=attempts)
                    body["usage"]["http_attempts"] = attempts.used
                    self._cooldowns.pop(key, None)
                    # Shared cooldowns expire naturally. A concurrent success
                    # must not erase a newer failure recorded by another call.
                    log.info("llm_served task=%s provider=%s requested_model=%s actual_model=%s",
                             task, provider, model, body["model"])
                    return body
                except (_TransientError, _ModelUnavailableError) as exc:
                    last_failure = exc
                    hint = getattr(exc, "retry_after", None)
                    cooldown = max(0, self.settings.llm_model_cooldown_seconds,
                        min(hint or 0, self.settings.llm_retry_after_cooldown_cap_seconds))
                    if self._runtime is not None:
                        self._runtime.failed(shared_key, cooldown)
                    else:
                        self._cooldowns[key] = time.monotonic() + cooldown
                    log.warning("LLM model unavailable: %s/%s", provider, model)
        if last_failure is not None:
            raise last_failure
        raise _TransientError("All configured LLM models are temporarily in cooldown")

    def chat_structured(self, *, task: str, messages: list[dict]) -> dict:
        """Chat with JSON structured output enforced at the API level."""
        return self.chat(task=task, messages=messages, structured=True)


# Descriptive alias: the gateway is no longer OpenRouter-only.
LLMGateway = OpenRouterGateway
