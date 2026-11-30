"""Configuration loading and OpenRouter gateway configuration behaviour."""
from __future__ import annotations

import pytest

from app.core.config import Settings, get_settings
from app.core.errors import NotConfiguredError
from app.llm.gateway import TASKS, OpenRouterGateway


def test_settings_load_from_env():
    s = get_settings()
    assert s.jwt_secret, "JWT secret must be configured via .env"
    assert s.business_db_user == "secapp_ro"
    assert s.app_db_name == "security_assistant_app"
    assert s.catalog_file.exists(), "schema catalog must exist (Phase 1 deliverable)"


def test_models_configurable_per_task():
    s = get_settings()
    models = {task: s.model_for(task) for task in TASKS}
    assert set(models) == set(TASKS)
    assert all(models.values())
    with pytest.raises(ValueError):
        s.model_for("nonexistent-task")


def test_gateway_reports_missing_key_without_network():
    gateway = OpenRouterGateway(Settings(openrouter_api_key=""))
    status = gateway.config_check()
    assert status.configured is False
    assert "OPENROUTER_API_KEY" in status.reason
    with pytest.raises(NotConfiguredError):
        gateway.chat(task="routing", messages=[{"role": "user", "content": "hi"}])


def test_gateway_allowlist_from_settings():
    # The allowlist is configuration-driven (Phase 3 uses the free-tier
    # providers); assert parsing behaviour, not a specific provider name.
    s = Settings(openrouter_allowed_providers="Nvidia, Google ,Meta")
    assert s.allowed_providers == ["Nvidia", "Google", "Meta"]
    assert get_settings().allowed_providers  # env-configured list is non-empty
