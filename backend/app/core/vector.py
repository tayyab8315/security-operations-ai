"""Qdrant vector-store client wiring.

Phase 2 provides connectivity + an honest health check only; collections,
ingestion and retrieval are Phase 4 (see app.rag).
"""
from __future__ import annotations

import httpx

from app.core.config import get_settings


def qdrant_health() -> dict:
    url = get_settings().qdrant_url.rstrip("/")
    try:
        # trust_env=False: internal services must never go through an egress
        # proxy (and this VM's no_proxy value breaks httpx proxy parsing).
        with httpx.Client(timeout=5.0, trust_env=False) as client:
            resp = client.get(f"{url}/healthz")
            if resp.status_code == 200:
                root = client.get(f"{url}/")
                version = root.json().get("version") if root.status_code == 200 else None
                return {"status": "up", "version": version}
            return {"status": "down", "error": f"http_{resp.status_code}"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "down", "error": type(exc).__name__}
