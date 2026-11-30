"""Business-DB read-only enforcement, proven against the real MariaDB grants
of the secapp_ro account (not against application code)."""
from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.database.business import get_business_engine


def test_select_works_and_sees_real_schema():
    engine = get_business_engine()
    with engine.connect() as conn:
        users = conn.execute(text("SELECT COUNT(*) FROM users")).scalar_one()
        tables = conn.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE='BASE TABLE'"
            )
        ).scalar_one()
    assert users == 7
    assert tables == 101


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO users (name) VALUES ('intruder')",
        "UPDATE users SET name = 'intruder' WHERE user_id = 1",
        "DELETE FROM users WHERE user_id = 1",
        "CREATE TABLE evil_table (id INT)",
        "DROP TABLE users",
        "ALTER TABLE users ADD COLUMN evil INT",
    ],
)
def test_writes_are_denied_by_database_grants(statement):
    engine = get_business_engine()
    with pytest.raises(DBAPIError) as excinfo:
        with engine.begin() as conn:
            conn.execute(text(statement))
    assert "denied" in str(excinfo.value).lower() or "1142" in str(excinfo.value)
