"""Registry-based membership check for the current approved deployment.

Registration does not activate a company profile or resolve alternate
resources. Membership is an additional gate, not a role or data grant.
"""
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.models import TenantRegistration, TenantMembership

log = get_logger("company.membership")


def membership_allowed(db, user, tenant, *, required=None):
    if user is None or not user.is_active:
        return False
    if required is None:
        required = get_settings().company_membership_required
    if not required:
        return True
    try:
        # No implicit membership, fallback company or email-domain matching.
        match = db.execute(select(TenantMembership.user_id).join(
            TenantRegistration,
            TenantRegistration.deployment_id == TenantMembership.deployment_id
        ).where(
            TenantMembership.user_id == user.id,
            TenantMembership.deployment_id == tenant.deployment_id,
            TenantMembership.is_active.is_(True),
            TenantRegistration.company_id == tenant.company_id,
            TenantRegistration.profile_version == tenant.profile_version,
            TenantRegistration.is_active.is_(True),
        )).scalar_one_or_none()
        return match is not None
    except SQLAlchemyError as exc:
        # Missing migration, connection failure or inconsistent registry:
        # deny; never silently revert to legacy authorization.
        log.warning("tenant_membership_check_failed type=%s", type(exc).__name__)
        db.rollback()
        return False
