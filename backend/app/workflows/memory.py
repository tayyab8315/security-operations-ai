"""Conversation memory (spec §9): LangGraph checkpointing on PostgreSQL.

Uses the official langgraph-checkpoint-postgres PostgresSaver against the
application PostgreSQL database (its own checkpoints / checkpoint_blobs /
checkpoint_writes tables, created by saver.setup()). The thread id for a
conversation is 'conv-<conversation_id>', so graph state — resolved
context, history, last evidence — survives process restarts and is
isolated per conversation (and, via the API layer's ownership checks,
per user).

The saver/pool are process-wide singletons; the pool is created lazily so
importing this module never opens connections.
"""
from __future__ import annotations

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger("workflows.memory")

_saver = None
_pool = None


def thread_id_for(conversation_id: int) -> str:
    from app.company.tenant import resolve_tenant
    tenant = resolve_tenant()
    return f"tenant-{tenant.company_id}-{tenant.deployment_id}:conv-{conversation_id}"


def _conninfo() -> str:
    s = get_settings()
    from psycopg.conninfo import make_conninfo
    return make_conninfo(host=s.app_db_host,port=s.app_db_port,dbname=s.app_db_name,
                         user=s.app_db_user,password=s.app_db_password)


def get_checkpointer():
    """Return the shared PostgresSaver, creating pool + tables on first use.

    Normally called once at app startup (see app/main.py lifespan) so the
    setup DDL never runs inside a chat request; the lazy call here is the
    fallback for direct workflow use.
    """
    global _saver, _pool
    if _saver is not None:
        return _saver
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    _pool = ConnectionPool(
        conninfo=_conninfo(),
        max_size=5,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    )
    _saver = PostgresSaver(_pool)
    _saver.setup()
    log.info("PostgresSaver checkpointer ready")
    return _saver
