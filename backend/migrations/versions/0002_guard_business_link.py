"""Phase 3: link an app login to a business-DB user (row-level scoping).

Adds users_app.business_user_id (nullable). A guard app account sets this
to their users.user_id in the business database; the Text-to-SQL engine
uses it to restrict personal-record queries to the caller's own rows.

Revision ID: 0002_guard_business_link
Revises: 0001_phase2_initial
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_guard_business_link"
down_revision = "0001_phase2_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users_app", sa.Column("business_user_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("users_app", "business_user_id")
