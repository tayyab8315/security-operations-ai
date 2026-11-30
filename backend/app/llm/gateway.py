"""OpenRouter gateway (spec §10).

Centralized, configuration-driven access to OpenRouter:
- one configurable model per task (routing/planning/sql/rag/verification/response)
- provider allowlist enforced on every request
- timeouts + bounded retries with backoff
- structured-output helper (JSON response format)
- NO fake completions: when OPENROUTER_API_KEY is absent, every call raises
  NotConfiguredError and config_check() reports the gap without any
  network traffic.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import AppError, NotConfiguredError
from app.core.logging import get_logger

log = get_logger("llm.gateway")

TASKS = ("routing", "planning", "sql", "rag", "verification", "response")


@dataclass
class GatewayStatus:
    configured: bool
    reason: str
    models: dict[str, str]
    allowed_providers: list[str]


class OpenRouterGateway:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    # -- configuration ---------------------------------------------------
    def config_check(self) -> GatewayStatus:
        """Report gateway readiness. Makes NO network call when unconfigured."""
        models = {task: self.settings.model_for(task) for task in TASKS}
        if not self.settings.openrouter_api_key:
            return GatewayStatus(
                configured=False,
                reason="OPENROUTER_API_KEY is not set",
                models=models,
                allowed_providers=self.settings.allowed_providers,
            )
        return GatewayStatus(
            configured=True,
            reason="API key present",
            models=models,
            allowed_providers=self.settings.allowed_providers,
        )

    def ping(self) -> GatewayStatus:
        """Alias of config_check kept for health endpoints (no network I/O)."""
        return self.config_check()

    # -- calls -------------------------------------------------------------
    def _require_configured(self) -> None:
        if not self.settings.openrouter_api_key:
            raise NotConfiguredError(
                "OpenRouter gateway is not configured: OPENROUTER_API_KEY is missing"
            )

    def chat(
        self,
        *,
        task: str,
        messages: list[dict],
        structured: bool = False,
        temperature: float = 0.0,
    ) -> dict:
        """One chat completion via OpenRouter. Returns the decoded JSON body.

        Raises NotConfiguredError when no key is configured, AppError on
        provider/HTTP failure after bounded retries.
        """
        self._require_configured()
        model = self.settings.model_for(task)
        payload: dict = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "provider": {"only": self.settings.allowed_providers},
        }
        if structured:
            payload["response_format"] = {"type": "json_object"}
        headers = {
            "Authorization": f"Bearer {self.settings.openrouter_api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.settings.openrouter_base_url.rstrip('/')}/chat/completions"
        # Environment note: this VM reaches the internet only through the
        # egress proxy in HTTPS_PROXY, and its NO_PROXY value contains
        # bracketed IPv6 entries (e.g. "[::1]") that httpx cannot parse —
        # client construction crashes on them. Sanitize NO_PROXY in-process
        # to the plain loopback entries before creating the client.
        for var in ("NO_PROXY", "no_proxy"):
            value = os.environ.get(var, "")
            if "[" in value:
                os.environ[var] = "localhost,127.0.0.1"
        last_exc: Exception | None = None
        for attempt in range(self.settings.openrouter_max_retries + 1):
            try:
                with httpx.Client(timeout=self.settings.openrouter_timeout_seconds) as client:
                    resp = client.post(url, json=payload, headers=headers)
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise AppError(f"OpenRouter transient error: HTTP {resp.status_code}")
                if resp.status_code >= 400:
                    raise AppError(f"OpenRouter error: HTTP {resp.status_code}")
                return resp.json()
            except AppError as exc:
                last_exc = exc
                if attempt < self.settings.openrouter_max_retries:
                    time.sleep(2**attempt)
            except httpx.HTTPError as exc:
                last_exc = AppError(f"OpenRouter transport error: {type(exc).__name__}")
                if attempt < self.settings.openrouter_max_retries:
                    time.sleep(2**attempt)
        assert last_exc is not None
        raise last_exc

    def chat_structured(self, *, task: str, messages: list[dict]) -> dict:
        """Chat with JSON structured output enforced at the API level."""
        return self.chat(task=task, messages=messages, structured=True)
