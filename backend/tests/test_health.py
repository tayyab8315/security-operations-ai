"""Health and readiness endpoints against the real running services."""
from __future__ import annotations


def test_health_ok(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_ready_checks_real_services(client):
    resp = client.get("/ready")
    assert resp.status_code == 200
    body = resp.json()
    checks = body["checks"]
    assert checks["app_db"]["status"] == "up"
    assert checks["business_db"]["status"] == "up"
    assert checks["business_db"]["tables"] == 101
    assert checks["redis"]["status"] == "up"
    assert checks["qdrant"]["status"] == "up"
    # OpenRouter key is intentionally not provisioned yet in this environment.
    assert checks["llm_gateway"]["status"] in ("configured", "not_configured")
    assert body["status"] == "ready"
