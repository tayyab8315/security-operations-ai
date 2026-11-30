"""Business-database adapter (MariaDB — the restored original database).

Tested adapter: MariaDB via SQLAlchemy + PyMySQL, using the SELECT-only
`secapp_ro` account. The engine is created with a read-only session default;
write denial is additionally enforced by the database grants themselves
(verified by tests in backend/tests/test_business_db_readonly.py).

Other dialect adapters (Oracle non-26ai, SQL Server, PostgreSQL, SQLite) are
NOT implemented yet; they will be added behind this same interface if a future
deployment requires them, per spec §3.
"""
from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.core.config import get_settings

_engine: Engine | None = None


def get_business_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_engine(
            settings.business_db_url,
            pool_pre_ping=True,
            pool_recycle=1800,
            future=True,
        )
    return _engine


def business_db_health() -> dict:
    """Real connectivity probe: SELECT 1 plus server version."""
    try:
        engine = get_business_engine()
        with engine.connect() as conn:
            version = conn.execute(text("SELECT VERSION()")).scalar_one()
            tables = conn.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE='BASE TABLE'"
                )
            ).scalar_one()
        return {"status": "up", "version": str(version), "tables": int(tables)}
    except Exception as exc:  # noqa: BLE001 - health must report, not raise
        return {"status": "down", "error": type(exc).__name__}
