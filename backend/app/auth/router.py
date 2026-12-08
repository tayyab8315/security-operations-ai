"""Authentication endpoints: POST /api/auth/login (JWT issue)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.security import create_access_token, verify_password
from app.core.errors import AuthError
from app.database.models import Role, UserApp
from app.company.registry import get_company_profile
from app.company.tenant import resolve_tenant
from app.company.membership import membership_allowed
from app.database.session import get_db
from app.monitoring.audit import write_audit

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    user = db.query(UserApp).filter(UserApp.email == body.email).one_or_none()
    ok = (
        user is not None
        and user.is_active
        and (get_company_profile().runtime != "generic_pilot" or user.role == Role.admin)
        and verify_password(body.password, user.password_hash)
    )
    if ok:
        ok = membership_allowed(db, user, resolve_tenant())
    if not ok:
        write_audit(
            db,
            actor=body.email,
            action="login_failure",
            target="users_app",
            detail={"reason": "invalid_credentials_or_inactive"},
        )
        raise AuthError("Invalid email or password")
    token = create_access_token(subject=user.email, role=user.role.value)
    write_audit(
        db,
        actor=user.email,
        action="login_success",
        target="users_app",
        detail={"role": user.role.value},
    )
    return LoginResponse(access_token=token, role=user.role.value)
