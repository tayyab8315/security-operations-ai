"""Seed the Phase 2 admin user and role->permission rows into the app DB.

Usage (from backend/):  ../.venv/bin/python ../scripts/seed_admin.py
- Admin email/password are generated on first run and written ONLY to
  ~/workspace/security-assistant/.local_admin_credentials.txt (chmod 600).
- Re-running is idempotent: an existing admin is left untouched, and role
  permission rows are inserted only when missing.
"""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.auth.permissions import ROLE_TABLE_GROUPS  # noqa: E402
from app.auth.security import hash_password  # noqa: E402
from app.database.models import Role, RolePermission, UserApp  # noqa: E402
from app.database.session import get_session_factory  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CREDS_FILE = PROJECT_ROOT / ".local_admin_credentials.txt"
from app.company.registry import get_company_profile
PROFILE = get_company_profile()
ADMIN_EMAIL = "admin@security-assistant.local" if PROFILE.runtime == "security_v1" else f"admin@{PROFILE.id}.local"


def main() -> None:
    if PROFILE.runtime == "generic_pilot":
        from app.company.pilot_live import verify_pilot_live
        verify_pilot_live()
        if CREDS_FILE.exists():
            raise RuntimeError("Existing credentials file; use separate deployment directory")
    factory = get_session_factory()
    with factory() as db:
        # Role -> permission rows ("table:<name>:read" strings).
        existing = {
            (rp.role, rp.permission) for rp in db.query(RolePermission).all()
        }
        added = 0
        for role, group in ROLE_TABLE_GROUPS.items():
            tables = (
                ["*"] if group == "ALL" else sorted(group)  # type: ignore[arg-type]
            )
            for table in tables:
                key = (role, f"table:{table}:read")
                if key not in existing:
                    db.add(RolePermission(role=role, permission=key[1]))
                    added += 1
        db.commit()
        print(f"role_permissions_app: {added} row(s) added")

        admin = db.query(UserApp).filter(UserApp.email == ADMIN_EMAIL).one_or_none()
        if admin is not None:
            print("admin user already exists — credentials file left unchanged")
            return
        password = secrets.token_urlsafe(18)
        db.add(
            UserApp(
                email=ADMIN_EMAIL,
                password_hash=hash_password(password),
                role=Role.admin,
                is_active=True,
            )
        )
        db.commit()
        CREDS_FILE.write_text(
            f"email: {ADMIN_EMAIL}\npassword: {password}\nrole: admin\n",
            encoding="utf-8",
        )
        CREDS_FILE.chmod(0o600)
        print(f"admin user created; credentials written to {CREDS_FILE} (chmod 600)")


if __name__ == "__main__":
    main()
