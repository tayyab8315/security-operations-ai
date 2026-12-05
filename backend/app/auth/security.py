"""Password hashing (bcrypt) and JWT issue/verify."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import get_settings
from app.core.errors import AuthError


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_access_token(*, subject: str, role: str) -> str:
    settings = get_settings()
    if not settings.jwt_secret:
        raise AuthError("JWT secret is not configured")
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    from app.company.registry import get_company_profile
    profile = get_company_profile()
    if profile.runtime == "generic_pilot":
        payload["company_id"] = profile.id
        payload["deployment_id"] = profile.pilot_binding["deployment_id"]
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        from app.company.registry import get_company_profile
        profile = get_company_profile()
        if profile.runtime == "generic_pilot" and (payload.get("company_id") != profile.id or
                payload.get("deployment_id") != profile.pilot_binding["deployment_id"]):
            raise AuthError("Token belongs to a different deployment")
        if profile.runtime != "generic_pilot" and ("company_id" in payload or "deployment_id" in payload):
            raise AuthError("Token belongs to a different deployment")
        return payload
    except jwt.PyJWTError as exc:
        raise AuthError("Invalid or expired token") from exc
