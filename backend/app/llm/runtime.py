"""Process-local bounded HTTP pool and credential-scoped cooldown registry.

No request content, bearer headers or raw API keys are retained here.
The caller owns authorization and per-attempt deadlines.
"""
from __future__ import annotations

import hashlib
import threading
import time

import httpx


class GatewayRuntime:
    def __init__(self):
        self._lock = threading.RLock()
        self._clients = {}
        self._cooldowns = {}

    @staticmethod
    def scope(provider, base_url, api_key):
        return (provider, base_url.rstrip("/"), hashlib.sha256(api_key.encode()).hexdigest())

    def client(self, scope):
        with self._lock:
            client = self._clients.get(scope)
            if client is None:
                # Do not share cookie jars between different credentials or
                # endpoints. No auth headers are configured on the client.
                if len(self._clients) >= 32:
                    return None
                client = httpx.Client(limits=httpx.Limits(max_connections=20,
                    max_keepalive_connections=10, keepalive_expiry=30))
                self._clients[scope] = client
            return client

    def cooling(self, key):
        with self._lock:
            now = time.monotonic()
            for expired in [k for k, until in self._cooldowns.items() if until <= now]:
                self._cooldowns.pop(expired, None)
            return self._cooldowns.get(key, 0) > now

    def failed(self, key, seconds):
        with self._lock:
            if seconds <= 0:
                return
            if key not in self._cooldowns and len(self._cooldowns) >= 1024:
                # Bound process state; eviction only affects availability.
                self._cooldowns.pop(min(self._cooldowns, key=self._cooldowns.get))
            self._cooldowns[key] = max(self._cooldowns.get(key, 0),
                                       time.monotonic() + seconds)

    def close(self):
        # Application shutdown must occur after request workers drain.
        with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
            self._cooldowns.clear()
        for client in clients:
            client.close()


runtime = GatewayRuntime()
