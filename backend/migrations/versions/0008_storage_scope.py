"""Bind durable documents and conversations to deployment; no implicit backfill."""
from alembic import op
import sqlalchemy as sa

revision = "0008_storage_scope"
down_revision = "0007_tenant_membership"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("documents", "conversations"):
        op.add_column(table, sa.Column("deployment_id", sa.String(32), nullable=True))
        op.create_index("ix_"+table+"_deployment_id", table, ["deployment_id"])


def downgrade():
    for table in ("conversations", "documents"):
        op.drop_index("ix_"+table+"_deployment_id", table_name=table)
        op.drop_column(table, "deployment_id")
