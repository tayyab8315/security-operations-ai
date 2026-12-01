"""Admin portal endpoints (Phase 6, spec §14).

Admin role only — every route depends on require_role(Role.admin), so a
non-admin authenticated user gets 403 and an anonymous caller 401. All
mutations are written to the audit log. Passwords are accepted only on
user creation, hashed immediately, and never returned or logged.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, require_role
from app.auth.security import hash_password
from app.core.errors import AppError
from app.database.models import AuditLog, Role, RolePermission, UserApp
from app.database.session import get_db
from app.monitoring.audit import write_audit

router = APIRouter(prefix="/api/admin", tags=["admin"])

_admin_only = Depends(require_role(Role.admin))


def _user_out(u: UserApp) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "role": u.role.value,
        "business_user_id": u.business_user_id,
        "is_active": u.is_active,
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


def _not_found(what: str) -> AppError:
    err = AppError(f"{what} not found")
    err.status_code = 404
    return err


def _bad_request(message: str) -> AppError:
    err = AppError(message)
    err.status_code = 400
    return err


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
@router.get("/users")
def list_users(user: CurrentUser = _admin_only, db: Session = Depends(get_db)) -> dict:
    users = db.query(UserApp).order_by(UserApp.id.asc()).all()
    return {"users": [_user_out(u) for u in users]}


class CreateUserRequest(BaseModel):
    email: str
    password: str = Field(min_length=8)
    role: Role
    business_user_id: int | None = None


@router.post("/users", status_code=201)
def create_user(
    body: CreateUserRequest,
    user: CurrentUser = _admin_only,
    db: Session = Depends(get_db),
) -> dict:
    email = body.email.strip().lower()
    if "@" not in email:
        raise _bad_request("Invalid email address")
    existing = db.query(UserApp).filter(UserApp.email == email).one_or_none()
    if existing is not None:
        raise _bad_request(f"A user with email {email} already exists")
    new_user = UserApp(
        email=email,
        password_hash=hash_password(body.password),
        role=body.role,
        business_user_id=body.business_user_id,
        is_active=True,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    write_audit(
        db, actor=user.email, action="admin.user_create",
        target=f"users_app:{new_user.id}",
        detail={"email": new_user.email, "role": new_user.role.value,
                "business_user_id": new_user.business_user_id},
    )
    return _user_out(new_user)


class UpdateUserRequest(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    business_user_id: int | None = None


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    body: UpdateUserRequest,
    user: CurrentUser = _admin_only,
    db: Session = Depends(get_db),
) -> dict:
    target = db.query(UserApp).filter(UserApp.id == user_id).one_or_none()
    if target is None:
        raise _not_found("User")
    if target.id == user.id and body.is_active is False:
        raise _bad_request("An admin cannot deactivate their own account")
    changes: dict = {}
    if body.role is not None and body.role != target.role:
        changes["role"] = {"from": target.role.value, "to": body.role.value}
        target.role = body.role
    if body.is_active is not None and body.is_active != target.is_active:
        changes["is_active"] = {"from": target.is_active, "to": body.is_active}
        target.is_active = body.is_active
    if body.business_user_id != target.business_user_id:
        changes["business_user_id"] = {
            "from": target.business_user_id, "to": body.business_user_id}
        target.business_user_id = body.business_user_id
    db.commit()
    db.refresh(target)
    if changes:
        write_audit(
            db, actor=user.email, action="admin.user_update",
            target=f"users_app:{target.id}", detail={"changes": changes},
        )
    return _user_out(target)


# ---------------------------------------------------------------------------
# Role permissions
# ---------------------------------------------------------------------------
@router.get("/role-permissions")
def get_role_permissions(
    user: CurrentUser = _admin_only, db: Session = Depends(get_db)
) -> dict:
    rows = db.query(RolePermission).order_by(RolePermission.role, RolePermission.permission).all()
    matrix: dict[str, list[str]] = {r.value: [] for r in Role}
    for row in rows:
        matrix[row.role.value].append(row.permission)
    return {"roles": [r.value for r in Role], "permissions": matrix}


class UpdateRolePermissionsRequest(BaseModel):
    role: Role
    permissions: list[str]


@router.put("/role-permissions")
def update_role_permissions(
    body: UpdateRolePermissionsRequest,
    user: CurrentUser = _admin_only,
    db: Session = Depends(get_db),
) -> dict:
    perms = sorted({p.strip() for p in body.permissions if p and p.strip()})
    if any(len(p) > 255 for p in perms):
        raise _bad_request("Permission strings must be at most 255 characters")
    db.query(RolePermission).filter(RolePermission.role == body.role).delete()
    for perm in perms:
        db.add(RolePermission(role=body.role, permission=perm))
    db.commit()
    write_audit(
        db, actor=user.email, action="admin.role_permissions_update",
        target=f"role:{body.role.value}",
        detail={"permissions": perms},
    )
    return {"role": body.role.value, "permissions": perms}


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------
@router.get("/audit-log")
def get_audit_log(
    user: CurrentUser = _admin_only,
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None),
    actor: str | None = Query(default=None),
) -> dict:
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action == action)
    if actor:
        q = q.filter(AuditLog.actor == actor)
    total = q.count()
    rows = (
        q.order_by(AuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "entries": [
            {
                "id": r.id,
                "actor": r.actor,
                "action": r.action,
                "target": r.target,
                "detail": r.detail_json or {},
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }
