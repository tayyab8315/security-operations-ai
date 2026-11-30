"""Phase 2 initial app-DB schema: users_app, role_permissions_app, audit_log.

Revision ID: 0001_phase2_initial
Revises:
Create Date: 2026-11-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision: str = "0001_phase2_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

role_enum = PgEnum("admin", "dispatcher", "guard", "client", name="role_enum", create_type=False)


def upgrade() -> None:
    PgEnum("admin", "dispatcher", "guard", "client", name="role_enum").create(
        op.get_bind(), checkfirst=True
    )
    op.create_table(
        "users_app",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", role_enum, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("ix_users_app_email", "users_app", ["email"], unique=True)
    op.create_table(
        "role_permissions_app",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role", role_enum, nullable=False),
        sa.Column("permission", sa.String(255), nullable=False),
        sa.UniqueConstraint("role", "permission", name="uq_role_permission"),
    )
    op.create_index("ix_role_permissions_app_role", "role_permissions_app", ["role"])
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor", sa.String(320), nullable=False),
        sa.Column("action", sa.String(120), nullable=False),
        sa.Column("target", sa.String(255), nullable=True),
        sa.Column("detail_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("ix_audit_log_actor", "audit_log", ["actor"])
    op.create_index("ix_audit_log_action", "audit_log", ["action"])
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])


def downgrade() -> None:
    op.drop_table("audit_log")
    op.drop_table("role_permissions_app")
    op.drop_table("users_app")
    PgEnum(name="role_enum").drop(op.get_bind(), checkfirst=True)
