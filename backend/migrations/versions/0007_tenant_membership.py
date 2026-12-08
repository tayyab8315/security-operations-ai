"""Tenant registration and explicit user membership (application DB only)."""
from alembic import op
import sqlalchemy as sa

revision = "0007_tenant_membership"
down_revision = "0006_semantic_table_registry"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("tenant_registrations",
        sa.Column("deployment_id", sa.String(32), primary_key=True),
        sa.Column("company_id", sa.String(64), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table("tenant_memberships",
        sa.Column("deployment_id", sa.String(32),
            sa.ForeignKey("tenant_registrations.deployment_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Integer(),
            sa.ForeignKey("users_app.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_table("tenant_memberships")
    op.drop_table("tenant_registrations")
