"""FastAPI dependencies: current user from JWT, and role checking."""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.security import decode_access_token
from app.company.registry import get_company_profile
from app.company.tenant import TenantContext, resolve_tenant
from app.company.membership import membership_allowed
from app.core.errors import AuthError, PermissionDeniedError
from app.database.models import Role, UserApp
from app.database.session import get_db

_bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    id: int
    email: str
    role: Role
    business_user_id: int | None = None
    tenant: TenantContext | None = None


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if credentials is None:
        raise AuthError("Missing bearer token")
    payload = decode_access_token(credentials.credentials)
    email = payload.get("sub")
    user = db.query(UserApp).filter(UserApp.email == email).one_or_none()
    if user is None or not user.is_active:
        raise AuthError("User not found or inactive")
    if get_company_profile().runtime == "generic_pilot" and user.role != Role.admin:
        raise PermissionDeniedError("Company pilot is restricted to administrators")
    tenant = resolve_tenant()
    if not membership_allowed(db, user, tenant):
        raise PermissionDeniedError("Company membership is not authorized")
    return CurrentUser(
        id=user.id, email=user.email, role=user.role,
        business_user_id=user.business_user_id, tenant=tenant,
    )


def require_role(*roles: Role):
    """Dependency factory: allow only the listed roles."""

    def _check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise PermissionDeniedError(
                f"Role {user.role.value} is not allowed for this resource"
            )
        return user

    return _check
