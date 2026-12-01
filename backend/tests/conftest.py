"""Shared fixtures: real services (app PostgreSQL, business MariaDB, Redis,
Qdrant) as configured in the project .env. No mocks for infrastructure."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.database.session import get_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture(scope="session")
def client() -> TestClient:
    # Context-manager form runs the app lifespan, so the LangGraph
    # checkpointer is initialised at startup (see app/main.py) instead of
    # lazily inside the first chat request.
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def admin_credentials() -> dict:
    creds = {}
    for line in (PROJECT_ROOT / ".local_admin_credentials.txt").read_text().splitlines():
        if ": " in line:
            k, v = line.split(": ", 1)
            creds[k.strip()] = v.strip()
    return creds


@pytest.fixture()
def db_session():
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()
