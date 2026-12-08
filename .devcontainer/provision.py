"""Local Codespaces provisioning. Only the reviewed demo dump is accepted."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DUMP = ROOT / "storage/private/a_ashfaque.sql"
EXPECTED_SHA = "788996ceaf6334b11386402e87ab686ed14507376cbbee5287d8f5b882d6238d"
ENV = ROOT / ".env"
sys.path.insert(0, str(ROOT / "backend"))


def write_env():
    if ENV.exists():
        return
    # Start from the documented local configuration, not injected secrets.
    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    for key, length in (("JWT_SECRET", 32), ("BUSINESS_DB_PASSWORD", 24),
                        ("APP_DB_PASSWORD", 24)):
        template = template.replace(f"{key}=CHANGE_ME", f"{key}={secrets.token_hex(length)}", 1)
    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(template)



def command(args, sql):
    return subprocess.run(args, input=sql, text=True, capture_output=True, check=True).stdout.strip()


def maria(sql):
    return command(["sudo", "-n", "mariadb", "--batch", "--skip-column-names"], sql)


def postgres(sql, database="postgres"):
    return command(["sudo", "-n", "runuser", "-u", "postgres", "--", "psql", "-X", "-v", "ON_ERROR_STOP=1",
                    "-At", "-d", database], sql)


def databases():
    from app.core.config import get_settings
    s = get_settings()
    if (s.business_db_host, s.business_db_port, s.business_db_name, s.business_db_user) != (
            "127.0.0.1", 3306, "a_ashfaque_dev", "secapp_ro"):
        raise SystemExit("Refusing to provision a non-default business database target.")
    if (s.app_db_host, s.app_db_port, s.app_db_name, s.app_db_user) != (
            "127.0.0.1", 5432, "security_assistant_app", "secapp_app"):
        raise SystemExit("Refusing to provision a non-default app database target.")
    for password in (s.business_db_password, s.app_db_password):
        if not re.fullmatch(r"[a-f0-9]{48}", password):
            raise SystemExit("Use the generated Codespaces .env (48-character hex database passwords).")
    if not DUMP.is_file() or hashlib.sha256(DUMP.read_bytes()).hexdigest() != EXPECTED_SHA:
        raise SystemExit("Reviewed source dump missing or SHA-256 mismatch; no import performed.")

    maria("CREATE DATABASE IF NOT EXISTS a_ashfaque_dev CHARACTER SET utf8mb4;")
    table_query = ("SELECT COUNT(*) FROM information_schema.TABLES "
                   "WHERE TABLE_SCHEMA='a_ashfaque_dev' AND TABLE_TYPE='BASE TABLE';")
    if maria(table_query) == "0":
        with DUMP.open("rb") as source:
            subprocess.run(["sudo", "-n", "mariadb", "--binary-mode", "a_ashfaque_dev"],
                           stdin=source, check=True)
    if maria(table_query) != "101":
        raise SystemExit("Unexpected table count: refusing to launch. Review the isolated restore.")
    fk_count = maria("SELECT COUNT(*) FROM information_schema.REFERENTIAL_CONSTRAINTS "
                     "WHERE CONSTRAINT_SCHEMA='a_ashfaque_dev';")
    if fk_count != "160":
        raise SystemExit("Foreign key count mismatch: refusing to launch.")
    tables = maria("SELECT TABLE_NAME FROM information_schema.TABLES "
                   "WHERE TABLE_SCHEMA='a_ashfaque_dev' AND TABLE_TYPE='BASE TABLE';").splitlines()
    if not all(re.fullmatch(r"[A-Za-z0-9_]+", name) for name in tables):
        raise SystemExit("Unexpected table identifier.")
    count = sum(int(maria(f"SELECT COUNT(*) FROM a_ashfaque_dev.`{name}`;")) for name in tables)
    if count != 1357:
        raise SystemExit("Data row count mismatch: refusing to launch.")
    # Dedicated SELECT-only account; remove old privileges before granting.
    for host in ("localhost", "127.0.0.1"):
        account = f"'secapp_ro'@'{host}'"
        maria(f"CREATE USER IF NOT EXISTS {account} IDENTIFIED BY '{s.business_db_password}';"
              f"ALTER USER {account} IDENTIFIED BY '{s.business_db_password}';"
              f"REVOKE ALL PRIVILEGES, GRANT OPTION FROM {account};"
              f"GRANT SELECT ON a_ashfaque_dev.* TO {account};")
    if postgres("SELECT 1 FROM pg_roles WHERE rolname='secapp_app';") != "1":
        postgres(f"CREATE ROLE secapp_app LOGIN PASSWORD '{s.app_db_password}' NOSUPERUSER NOCREATEDB NOCREATEROLE;")
    else:
        postgres(f"ALTER ROLE secapp_app LOGIN PASSWORD '{s.app_db_password}' NOSUPERUSER NOCREATEDB NOCREATEROLE;")
    if postgres("SELECT 1 FROM pg_database WHERE datname='security_assistant_app';") != "1":
        postgres("CREATE DATABASE security_assistant_app OWNER secapp_app;")
    print("Reviewed demo database restored and reconciled: 101 tables, 160 FKs, 1357 rows.")
    print("Application database and read-only business account configured.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"env", "databases"}:
        raise SystemExit("Usage: provision.py env|databases")
    try:
        if sys.argv[1] == "env":
            write_env()
        else:
            databases()
    except subprocess.CalledProcessError as exc:
        # Don't expose SQL statements containing generated database passwords.
        raise SystemExit(f"Local database command failed (exit {exc.returncode}); inspect services.") from None
