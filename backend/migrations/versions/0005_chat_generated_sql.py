"""Store successful admin SQL with chat messages in the application database.

Revision ID: 0005_chat_generated_sql
Revises: 0004_phase5_chat
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_chat_generated_sql"
down_revision = "0004_phase5_chat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_messages", sa.Column("generated_sql", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_messages", "generated_sql")
