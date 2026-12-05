"""Read-only SQL execution service (spec §5.9).

Executes validator-approved SQL through the Phase 2 `secapp_ro` business
connection (SELECT-only grants at the database layer as an independent
control). Per-connection MariaDB MAX_EXECUTION_TIME bounds runaway
queries; results are fetched with a row cap and the caller is told
explicitly when a result was truncated instead of silently losing rows.
Values are converted to JSON-safe types preserving numeric precision
(Decimal -> int/float, datetime -> ISO string).
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import text

from app.database.business import get_business_engine

DEFAULT_TIMEOUT_MS = 10_000
DEFAULT_ROW_CAP = 500


@dataclass
class ExecutionResult:
    rows: list[dict] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    truncated: bool = False
    row_count: int = 0


def _json_safe(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def execute_sql(
    sql: str,
    *,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    row_cap: int = DEFAULT_ROW_CAP,
) -> ExecutionResult:
    """Run one validated SELECT. Raises the SQLAlchemy/driver exception on
    failure so the engine can feed a sanitized message to self-correction."""
    engine = get_business_engine()
    with engine.connect() as conn:
        # Enforce a read-only session in addition to business account grants.
        conn.execute(text("SET SESSION TRANSACTION READ ONLY"))
        # MariaDB bounds SELECT runtime with max_statement_time (seconds);
        # MySQL's MAX_EXECUTION_TIME does not exist on MariaDB (error 1193).
        conn.execute(text(f"SET SESSION max_statement_time = {timeout_ms / 1000.0}"))
        result = conn.execute(text(sql))
        columns = list(result.keys())
        if len({c.casefold() for c in columns}) != len(columns):
            raise ValueError("duplicate result column names; use distinct aliases")
        fetched = result.fetchmany(row_cap + 1)
    truncated = len(fetched) > row_cap
    fetched = fetched[:row_cap]
    rows = [
        {col: _json_safe(val) for col, val in zip(columns, row)}
        for row in fetched
    ]
    return ExecutionResult(rows=rows, columns=columns, truncated=truncated, row_count=len(rows))
