"""Bind durable conversations to their original principal scope."""
from alembic import op
import sqlalchemy as sa

revision = "0009_conversation_principal"
down_revision = "0008_storage_scope"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("conversations", sa.Column("principal_digest", sa.String(64), nullable=True))


def downgrade():
    op.drop_column("conversations", "principal_digest")
