"""Versioned descriptive metadata in the application database only."""
from alembic import op
import sqlalchemy as sa

revision = "0006_semantic_table_registry"
down_revision = "0005_chat_generated_sql"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "semantic_table_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("schema_digest", sa.String(64), nullable=False),
        sa.Column("scope_digest", sa.String(64), nullable=False),
        sa.Column("tables", sa.JSON(), nullable=False),
        sa.Column("actor", sa.String(320), nullable=False),
        sa.Column("source_digest", sa.String(64), nullable=False),
        sa.Column("rollback_from", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "revision", name="uq_semantic_company_revision"),
    )


def downgrade():
    op.drop_table("semantic_table_revisions")
