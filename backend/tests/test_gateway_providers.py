"""LLM gateway provider selection + failover (mocked HTTP, NO live calls).

Covers: Gemini as primary (URL / Authorization / model / max_tokens floor),
429 -> failover to OpenRouter, timeout -> failover, 401 -> NO failover,
OpenRouter-primary behaviour unchanged, and the `provider` annotation in
the returned body/usage. HTTP is faked by monkeypatching httpx.Client.
"""
from __future__ import annotations

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import AppError, NotConfiguredError
from app.llm import gateway as gateway_module
from app.llm.gateway import OpenRouterGateway

OK_BODY = {
    "choices": [{"message": {"role": "assistant", "content": "ok"}}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 2},
}


class FakeResponse:
    def __init__(self, status_code: int, body: dict | None = None) -> None:
        self.status_code = status_code
        self._body = body or {}

    def json(self) -> dict:
        return dict(self._body)


class FakeClient:
    """Scripted stand-in for httpx.Client (class-level script + call log)."""

    script: list = []
    calls: list = []

    def __init__(self, *args, **kwargs) -> None:
        pass

    def __enter__(self) -> "FakeClient":
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def post(self, url, json=None, headers=None):
        FakeClient.calls.append({"url": url, "json": json, "headers": headers})
        item = FakeClient.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture()
def fake_http(monkeypatch):
    FakeClient.script = []
    FakeClient.calls = []
    monkeypatch.setattr(httpx, "Client", FakeClient)
    monkeypatch.setattr(gateway_module.time, "sleep", lambda _s: None)
    return FakeClient


class _IsolatedSettings(Settings):
    """Mocked gateway tests must not inherit real deployment configuration."""

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings,
                                   env_settings, dotenv_settings, file_secret_settings):
        return (init_settings,)


def _settings(**overrides) -> Settings:
    base = dict(
        openrouter_api_key="or-test-key",
        gemini_api_key="gm-test-key",
        openrouter_max_retries=0,
        gemini_max_retries=0,
        gemini_fallback_models='',
        openrouter_fallback_models='',
    )
    base.update(overrides)
    return _IsolatedSettings(**base)


def test_gemini_primary_success_path(fake_http):
    fake_http.script = [FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(
        _settings(llm_primary_provider="gemini", gemini_model_sql="gemini-sql-x")
    )
    body = gateway.chat(task="sql", messages=[{"role": "user", "content": "hi"}])

    assert len(fake_http.calls) == 1
    call = fake_http.calls[0]
    assert call["url"] == (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )
    assert call["headers"]["Authorization"] == "Bearer gm-test-key"
    # Per-task override GEMINI_MODEL_SQL wins over GEMINI_MODEL.
    assert call["json"]["model"] == "gemini-sql-x"
    # Thinking-token floor: budget must be >= 1024 so visible output survives.
    assert call["json"]["max_tokens"] >= 1024
    # No OpenRouter-specific routing field leaks into Gemini requests.
    assert "provider" not in call["json"]
    assert body["provider"] == "gemini"
    assert body["usage"]["provider"] == "gemini"
    assert body["choices"][0]["message"]["content"] == "ok"


def test_gemini_default_model_and_max_tokens_floor(fake_http):
    fake_http.script = [FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(llm_primary_provider="gemini"))
    gateway.chat(task="response", messages=[{"role": "user", "content": "hi"}])
    call = fake_http.calls[0]
    assert call["json"]["model"] == "gemini-3.1-flash-lite"
    assert call["json"]["max_tokens"] == 2048


def test_gemini_429_fails_over_to_openrouter(fake_http):
    fake_http.script = [FakeResponse(429), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(llm_primary_provider="gemini"))
    body = gateway.chat(task="routing", messages=[{"role": "user", "content": "hi"}])

    assert len(fake_http.calls) == 2
    assert "generativelanguage.googleapis.com" in fake_http.calls[0]["url"]
    second = fake_http.calls[1]
    assert second["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert second["headers"]["Authorization"] == "Bearer or-test-key"
    # OpenRouter request keeps its provider allowlist routing field.
    assert second["json"]["provider"] == {
        "only": gateway.settings.allowed_providers
    }
    assert body["provider"] == "openrouter"
    assert body["usage"]["provider"] == "openrouter"


def test_gemini_timeout_fails_over_to_openrouter(fake_http):
    fake_http.script = [httpx.ConnectTimeout("boom"), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(llm_primary_provider="gemini"))
    body = gateway.chat(task="rag", messages=[{"role": "user", "content": "hi"}])
    assert len(fake_http.calls) == 2
    assert body["provider"] == "openrouter"


def test_gemini_401_no_failover_error_surfaces(fake_http):
    fake_http.script = [FakeResponse(401), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(llm_primary_provider="gemini"))
    with pytest.raises(AppError):
        gateway.chat(task="routing", messages=[{"role": "user", "content": "hi"}])
    # Exactly ONE call: auth errors are never retried on the other provider.
    assert len(fake_http.calls) == 1


def test_gemini_400_no_failover(fake_http):
    fake_http.script = [FakeResponse(400), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(llm_primary_provider="gemini"))
    with pytest.raises(AppError):
        gateway.chat(task="routing", messages=[{"role": "user", "content": "hi"}])
    assert len(fake_http.calls) == 1


def test_openrouter_primary_unchanged(fake_http):
    # LLM_PRIMARY_PROVIDER unset -> OpenRouter first, exactly as before:
    # no max_tokens injected, allowlist present, Gemini never called.
    fake_http.script = [FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings())
    body = gateway.chat(task="routing", messages=[{"role": "user", "content": "hi"}])

    assert len(fake_http.calls) == 1
    call = fake_http.calls[0]
    assert call["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer or-test-key"
    assert "max_tokens" not in call["json"]
    assert body["provider"] == "openrouter"


def test_openrouter_429_fails_over_to_gemini(fake_http):
    fake_http.script = [FakeResponse(429), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings())
    body = gateway.chat(task="routing", messages=[{"role": "user", "content": "hi"}])
    assert len(fake_http.calls) == 2
    assert "generativelanguage.googleapis.com" in fake_http.calls[1]["url"]
    assert body["provider"] == "gemini"
    assert body["usage"]["provider"] == "gemini"


def test_no_provider_configured(fake_http):
    gateway = OpenRouterGateway(
        _settings(openrouter_api_key="", gemini_api_key="")
    )
    status = gateway.config_check()
    assert status.configured is False
    with pytest.raises(NotConfiguredError):
        gateway.chat(task="routing", messages=[{"role": "user", "content": "hi"}])
    assert fake_http.calls == []


def test_config_check_reports_gemini_primary(fake_http):
    gateway = OpenRouterGateway(_settings(llm_primary_provider="gemini"))
    status = gateway.config_check()
    assert status.configured is True
    assert status.primary_provider == "gemini"
    assert status.provider_configured == {"openrouter": True, "gemini": True}
    assert status.models["sql"] == "gemini-3.1-flash-lite"


def test_gemini_model_for_fallback_and_override():
    s = _settings(gemini_model="base-model", gemini_model_rag="rag-model")
    assert s.gemini_model_for("rag") == "rag-model"
    assert s.gemini_model_for("sql") == "base-model"
    with pytest.raises(ValueError):
        s.gemini_model_for("nonexistent-task")

def test_model_fallback_cooldown(fake_http):
    fake_http.script = [FakeResponse(503), FakeResponse(200, OK_BODY), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(llm_primary_provider="gemini",
        gemini_model="model-a", gemini_fallback_models="model-b"))
    assert gateway.chat(task="sql", messages=[])["model"] == "model-b"
    assert gateway.chat(task="sql", messages=[])["model"] == "model-b"
    assert [c["json"]["model"] for c in fake_http.calls] == ["model-a", "model-b", "model-b"]


def test_model_404_fallback(fake_http):
    fake_http.script = [FakeResponse(404), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(llm_primary_provider="gemini",
        gemini_model="old", gemini_fallback_models="new"))
    assert gateway.chat(task="sql", messages=[])["model"] == "new"


def test_mock_settings_ignore_deployment_environment(monkeypatch):
    monkeypatch.setenv("LLM_PRIMARY_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_MODEL_SQL", "unexpected-deployment-model")
    monkeypatch.setenv("GEMINI_MAX_TOKENS", "9999")
    s = _settings(gemini_model="unit-test-model")
    assert s.primary_provider == "openrouter"
    assert s.gemini_model_for("sql") == "unit-test-model"
    assert s.gemini_max_tokens == 2048


def test_explicit_dotenv_llm_settings_override_codespace_secrets(tmp_path, monkeypatch):
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "GEMINI_API_KEY=file-test-key\n"
        "OPENROUTER_API_KEY=\n"
        "LLM_PRIMARY_PROVIDER=gemini\n"
        "GEMINI_MODEL=file-model\n"
        "GEMINI_MODEL_SQL=file-sql-model\n"
        "GEMINI_FALLBACK_MODELS=\n"
        "BUSINESS_DB_PASSWORD=file-db-fixture\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GEMINI_API_KEY", "injected-test-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "injected-openrouter-test-key")
    monkeypatch.setenv("LLM_PRIMARY_PROVIDER", "openrouter")
    monkeypatch.setenv("GEMINI_MODEL", "injected-model")
    monkeypatch.setenv("GEMINI_MODEL_SQL", "injected-sql-model")
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "injected-fallback")
    monkeypatch.setenv("BUSINESS_DB_PASSWORD", "injected-db-fixture")
    s = Settings(_env_file=dotenv)
    assert s.gemini_api_key == "file-test-key"
    assert s.openrouter_api_key == ""
    assert s.primary_provider == "gemini"
    assert s.gemini_model == "file-model"
    assert s.gemini_model_for("sql") == "file-sql-model"
    assert s.gemini_fallback_models == ""
    assert s.business_db_password == "injected-db-fixture"
    assert Settings(_env_file=dotenv, gemini_api_key="constructor-fixture").gemini_api_key == "constructor-fixture"


def test_missing_dotenv_llm_value_can_use_environment(tmp_path, monkeypatch):
    dotenv = tmp_path / ".env"
    dotenv.write_text("LLM_PRIMARY_PROVIDER=gemini\n", encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "environment-fixture")
    assert Settings(_env_file=dotenv).gemini_api_key == "environment-fixture"
    assert Settings(_env_file=None).gemini_api_key == "environment-fixture"


def test_input_budget_rejects_before_any_provider_call(fake_http):
    from app.llm.prompt_budget import PromptBudgetExceeded
    gateway = OpenRouterGateway(_settings(llm_input_budget_bytes=100))
    with pytest.raises(PromptBudgetExceeded) as exc:
        gateway.chat(task="routing", messages=[{"role": "user", "content": "x" * 200}])
    assert exc.value.code == "prompt_budget_exceeded"
    assert fake_http.calls == []


def test_input_budget_counts_utf8_and_tool_schema():
    from app.llm.prompt_budget import measure_prompt, check_prompt_budget, PromptBudgetExceeded
    messages = [{"role": "user", "content": "سلام"}]
    tools = [{"type": "function", "function": {"name": "search", "parameters": {"type": "object"}}}]
    measured = measure_prompt(messages, tools)
    assert measured.message_bytes > measure_prompt([{"role": "user", "content": "abcd"}]).message_bytes
    assert measured.tool_bytes > 0
    assert check_prompt_budget(messages, tools, limit=measured.total_bytes) == measured
    with pytest.raises(PromptBudgetExceeded):
        check_prompt_budget(messages, tools, limit=measured.total_bytes - 1)
    assert check_prompt_budget(messages, tools, limit=0) == measured


def test_input_budget_preserves_complete_messages_on_success(fake_http):
    from app.llm.prompt_budget import measure_prompt
    messages = [{"role": "system", "content": "Keep all constraints."},
                {"role": "user", "content": "Original question"}]
    fake_http.script = [FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(llm_input_budget_bytes=measure_prompt(messages).total_bytes))
    gateway.chat(task="planning", messages=messages)
    assert fake_http.calls[0]["json"]["messages"] == messages


def test_shared_runtime_reuses_client_and_scopes_cooldown(monkeypatch):
    from app.llm import runtime as runtime_module
    instances, calls = [], []
    class Client:
        def __init__(self, **kwargs):
            instances.append(self)
            self.closed = False
        def post(self, url, *, json, headers, timeout):
            calls.append((self, json["model"], headers["Authorization"], timeout))
            return FakeResponse(503 if json["model"] == "model-a" and headers["Authorization"] == "Bearer gm-test-key" else 200, OK_BODY)
        def close(self):
            self.closed = True
    monkeypatch.setattr(httpx, "Client", Client)
    shared = runtime_module.GatewayRuntime()
    monkeypatch.setattr(runtime_module, "runtime", shared)
    settings = _settings(llm_shared_runtime_enabled=True, llm_primary_provider="gemini",
                         gemini_model="model-a", gemini_fallback_models="model-b")
    try:
        assert OpenRouterGateway(settings).chat(task="sql", messages=[])["model"] == "model-b"
        assert OpenRouterGateway(settings).chat(task="sql", messages=[])["model"] == "model-b"
        assert len(instances) == 1
        assert [c[1] for c in calls] == ["model-a", "model-b", "model-b"]
        other = settings.model_copy(update={"gemini_api_key": "other-key"})
        assert OpenRouterGateway(other).chat(task="sql", messages=[])["model"] == "model-a"
        assert len(instances) == 2
        assert calls[-1][0] is not calls[0][0]
        assert all(c[3] > 0 for c in calls)
    finally:
        shared.close()
    assert all(c.closed for c in instances)


def test_shared_runtime_cooldown_expiry_and_disabled_duration(monkeypatch):
    from app.llm import runtime as runtime_module
    clock = [100.0]
    monkeypatch.setattr(runtime_module.time, "monotonic", lambda: clock[0])
    shared = runtime_module.GatewayRuntime()
    key = (*shared.scope("gemini", "https://example.test", "fixture"), "model")
    shared.failed(key, 10)
    assert shared.cooling(key)
    clock[0] += 11
    assert not shared.cooling(key)
    shared.failed(key, 0)
    assert not shared.cooling(key)
    assert "fixture" not in repr(key)


def test_http_attempt_budget_spans_retries_and_model_fallbacks(fake_http):
    from app.llm.retry_policy import AttemptBudgetExceeded
    fake_http.script = [FakeResponse(503), FakeResponse(503), FakeResponse(503), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(llm_http_attempt_limit=3,
        openrouter_max_retries=1, openrouter_fallback_models="another-model"))
    with pytest.raises(AttemptBudgetExceeded):
        gateway.chat(task="routing", messages=[])
    assert len(fake_http.calls) == 3


def test_retry_after_long_delay_skips_retry_and_preserves_model_cooldown(fake_http, monkeypatch):
    failure = FakeResponse(429)
    failure.headers = httpx.Headers({"Retry-After": "120"})
    fake_http.script = [failure, FakeResponse(200, OK_BODY), FakeResponse(200, OK_BODY)]
    monkeypatch.setattr(gateway_module.time, "sleep", lambda _: pytest.fail("Long wait must be skipped"))
    gateway = OpenRouterGateway(_settings(openrouter_max_retries=2,
        llm_model_cooldown_seconds=1, llm_retry_max_wait_seconds=5))
    assert gateway.chat(task="routing", messages=[])["usage"]["http_attempts"] == 2
    assert gateway.chat(task="routing", messages=[])["provider"] == "gemini"
    assert len(fake_http.calls) == 3


def test_retry_after_short_delay_is_honored(fake_http, monkeypatch):
    failure = FakeResponse(429)
    failure.headers = httpx.Headers({"Retry-After": "3"})
    fake_http.script = [failure, FakeResponse(200, OK_BODY)]
    waits = []
    monkeypatch.setattr(gateway_module.time, "sleep", waits.append)
    result = OpenRouterGateway(_settings(openrouter_max_retries=1)).chat(task="routing", messages=[])
    assert waits == [3.0]
    assert result["usage"]["http_attempts"] == 2


def test_retry_after_parser_and_delay_bounds():
    from datetime import datetime, timezone
    from app.llm.retry_policy import retry_after_seconds, retry_delay
    now = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
    assert retry_after_seconds({"Retry-After": "Tue, 08 Dec 2026 12:00:10 GMT"}, now=now) == 10
    assert retry_after_seconds({"Retry-After": "Tue, 08 Dec 2026 11:00:00 GMT"}, now=now) == 0
    for invalid in ("-1", "NaN", "1.5", "nonsense", "9"*129):
        assert retry_after_seconds({"Retry-After": invalid}) is None
    assert retry_delay(0, 3, max_wait=5) == 3
    assert retry_delay(0, 10, max_wait=5) is None


def test_task_policy_blocks_unapproved_provider_and_model_fallback(fake_http):
    fake_http.script = [FakeResponse(503), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(
        gemini_model="approved", gemini_fallback_models="unapproved",
        llm_task_policies={"sql": {"providers": ["gemini"], "gemini_models": ["approved"]}}))
    with pytest.raises(AppError):
        gateway.chat(task="sql", messages=[])
    assert len(fake_http.calls) == 1
    assert fake_http.calls[0]["json"]["model"] == "approved"
    # Independent task still inherits the deployment routing configuration.
    assert gateway.chat(task="response", messages=[])["provider"] == "openrouter"


def test_task_policy_order_and_configured_model_intersection(fake_http):
    fake_http.script = [FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(gemini_model="primary",
        gemini_fallback_models="approved-fallback",
        llm_task_policies={"planning": {"providers": ["gemini", "openrouter"],
                                      "gemini_models": ["approved-fallback", "not-configured"]}}))
    result = gateway.chat(task="planning", messages=[])
    assert result["provider"] == "gemini"
    assert fake_http.calls[0]["json"]["model"] == "approved-fallback"
    assert gateway.config_check().models["planning"] == "approved-fallback"


def test_task_policy_no_eligible_route_fails_closed(fake_http):
    gateway = OpenRouterGateway(_settings(gemini_api_key="",
        llm_task_policies={"sql": {"providers": ["gemini"]}}))
    assert not gateway.config_check().configured
    assert gateway.config_check().task_configured["sql"] is False
    with pytest.raises(NotConfiguredError):
        gateway.chat(task="sql", messages=[])
    assert fake_http.calls == []


def test_task_budgets_only_tighten_global_limits(fake_http):
    from app.llm.task_policy import resolve_task_policy
    from app.llm.prompt_budget import PromptBudgetExceeded
    settings = _settings(llm_http_attempt_limit=3, llm_input_budget_bytes=500,
        llm_task_policies={"sql": {"http_attempt_limit": 10, "input_budget_bytes": 100},
                           "rag": {"http_attempt_limit": 1, "input_budget_bytes": 1000}})
    assert resolve_task_policy(settings, "sql").http_attempt_limit == 3
    assert resolve_task_policy(settings, "rag").input_budget_bytes == 500
    with pytest.raises(PromptBudgetExceeded):
        OpenRouterGateway(settings).chat(task="sql", messages=[{"role":"user","content":"x"*200}])
    assert fake_http.calls == []
    fake_http.script = [FakeResponse(503), FakeResponse(200, OK_BODY)]
    with pytest.raises(AppError):
        OpenRouterGateway(settings).chat(task="rag", messages=[])
    assert len(fake_http.calls) == 1


@pytest.mark.parametrize("policies", [
    {"unknown": {}}, {"sql": {"providers": []}}, {"sql": {"providers": ["invalid"]}},
    {"sql": {"gemini_models": ["a", "a"]}}, {"sql": {"http_attempt_limit": 0}},
    {"sql": {"http_attempt_limit": "2"}}, {"sql": {"unknown": True}},
])
def test_invalid_task_policy_configuration_rejected(policies):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        _settings(llm_task_policies=policies)


def test_turn_budget_shared_across_tasks_and_nested_contexts(fake_http):
    from app.llm.budget import turn_budget, TurnResourceExceeded
    fake_http.script = [FakeResponse(200, OK_BODY) for _ in range(4)]
    gateway = OpenRouterGateway(_settings())
    with turn_budget(30, attempt_limit=2) as resources:
        gateway.chat(task="routing", messages=[])
        with turn_budget(20, attempt_limit=100) as nested:
            assert nested is resources
            gateway.chat(task="sql", messages=[])
        with pytest.raises(TurnResourceExceeded):
            gateway.chat(task="response", messages=[])
        assert resources.snapshot()["http_attempts"] == 2
        assert resources.snapshot()["reported_prompt_tokens"] == 6
    with turn_budget(30, attempt_limit=1) as fresh:
        gateway.chat(task="response", messages=[])
        assert fresh.snapshot()["http_attempts"] == 1
    assert len(fake_http.calls) == 3


def test_turn_budget_counts_failed_http_attempts(fake_http):
    from app.llm.budget import turn_budget, TurnResourceExceeded
    fake_http.script = [FakeResponse(503), FakeResponse(200, OK_BODY)]
    gateway = OpenRouterGateway(_settings(openrouter_max_retries=1))
    with turn_budget(30, attempt_limit=1) as resources:
        with pytest.raises(TurnResourceExceeded):
            gateway.chat(task="sql", messages=[])
        assert resources.snapshot()["http_attempts"] == 1
        assert resources.snapshot()["successful_http_responses"] == 0
    assert len(fake_http.calls) == 1


def test_reported_token_budget_stops_subsequent_calls(fake_http):
    from app.llm.budget import turn_budget, TurnResourceExceeded
    fake_http.script = [FakeResponse(200, OK_BODY)]
    with turn_budget(30, token_limit=4) as resources:
        gateway = OpenRouterGateway(_settings())
        gateway.chat(task="routing", messages=[])
        with pytest.raises(TurnResourceExceeded):
            gateway.chat(task="planning", messages=[])
        snapshot = resources.snapshot()
        assert snapshot["reported_prompt_tokens"] == 3
        assert snapshot["reported_completion_tokens"] == 2
        assert snapshot["blocked_attempts"] == 1
    assert len(fake_http.calls) == 1


def test_parallel_copied_contexts_share_atomic_attempt_counter():
    from contextvars import copy_context
    from concurrent.futures import ThreadPoolExecutor
    from app.llm.budget import turn_budget, claim_turn_attempt, TurnResourceExceeded
    def work():
        try:
            claim_turn_attempt()
            return True
        except TurnResourceExceeded:
            return False
    with turn_budget(30, attempt_limit=3) as resources:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(copy_context().run, work) for _ in range(20)]
            assert sum(f.result() for f in futures) == 3
        assert resources.snapshot()["http_attempts"] == 3
        assert resources.snapshot()["blocked_attempts"] == 17


def test_missing_provider_usage_is_not_treated_as_complete_accounting(fake_http):
    from app.llm.budget import turn_budget
    fake_http.script = [FakeResponse(200, {"choices": OK_BODY["choices"]})]
    with turn_budget(30) as resources:
        OpenRouterGateway(_settings()).chat(task="response", messages=[])
        assert resources.snapshot()["responses_with_missing_usage"] == 1
