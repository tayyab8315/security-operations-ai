"""Read-only structural discovery for a separate candidate MariaDB database.

No sample rows, defaults, database comments, credentials or model calls are
included. Discovered columns are unreviewed and blocked in the draft. This
module never rewrites the active catalog, database configuration or profile.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL
from app.company.registry import CompanyProfile
from app.core.config import PROJECT_ROOT


def discover_catalog(inspector, database: str) -> dict:
    tables = []
    names = sorted(inspector.get_table_names())
    for name in names:
        primary = list(inspector.get_pk_constraint(name).get("constrained_columns") or [])
        columns = []
        for column in inspector.get_columns(name):
            col = column["name"]
            sensitive = any(word in col.casefold() for word in ("password", "token", "secret", "credential", "api_key"))
            columns.append({
                "name": col, "type": str(column["type"]), "nullable": bool(column.get("nullable", True)),
                "key": "PRI" if col in primary else None,
                "sensitive": {"sensitive": True,
                              "category": "password/credential" if sensitive else "unreviewed",
                              "handling": "Blocked pending administrator classification"},
            })
        fks = []
        external_relationships = 0
        for fk in inspector.get_foreign_keys(name):
            source, target = fk.get("constrained_columns") or [], fk.get("referred_columns") or []
            ref = fk.get("referred_table")
            ref_schema = fk.get("referred_schema")
            if ref_schema not in (None, database) or ref not in names or len(source) != len(target) or not source:
                external_relationships += 1
                continue
            fks.append({"name": fk.get("name"), "columns": [
                {"column": a, "referenced_table": ref, "referenced_column": b}
                for a, b in zip(source, target)
            ]})
        tables.append({
            "name": name, "columns": columns, "primary_key": primary, "foreign_keys": fks,
            "unique_constraints": [list(x.get("column_names") or [])
                                   for x in inspector.get_unique_constraints(name)],
            "indexes": [{"name": x.get("name"), "columns": list(x.get("column_names") or []),
                         "unique": bool(x.get("unique"))} for x in inspector.get_indexes(name)],
            "unreviewed_external_relationships": external_relationships,
        })
    return {"database": database, "state": "draft", "table_count": len(tables),
            "foreign_key_count": sum(len(t["foreign_keys"]) for t in tables),
            "review_required": True, "tables": tables}


def draft_profile(company_id: str, name: str, industry: str, catalog_path: Path) -> CompanyProfile:
    return CompanyProfile(
        schema_version=1, id=company_id, version=1, state="draft", runtime="generic_pending",
        name=name, industry=industry, assistant_title=name + " AI Assistant",
        identity="Proposed company AI assistant; not activated.",
        capabilities={"english": "Company capabilities are pending review."},
        business_domains=[], catalog_path=str(catalog_path), definitions=[], metrics={},
        status_vocabularies={}, synthetic_status_columns=[], term_table_synonyms={},
        role_table_groups={}, row_scope=None,
        prompt_rules={"routing": "", "schema_selection": "", "sql_generation": ""},
    )


def write_draft(company_id: str, name: str, industry: str, catalog: dict, *, root: Path) -> Path:
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", company_id):
        raise ValueError("Invalid company identifier")
    if company_id == "security_company":
        raise ValueError("The active company is reserved; use a new candidate identifier")
    # No overwrite or activation. A new draft needs its own private folder.
    root = root.resolve()
    target = root / company_id
    profile = draft_profile(company_id, name, industry, target / "schema_catalog.draft.json")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    target.mkdir(mode=0o700, exist_ok=False)
    for filename, payload in (("schema_catalog.draft.json", catalog), ("profile.draft.json", profile.model_dump())):
        fd = os.open(target / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    return target


def candidate_url() -> URL:
    # Explicit separate credentials, no fallbacks to the active database.
    required = ("ONBOARD_DB_HOST", "ONBOARD_DB_NAME", "ONBOARD_DB_USER", "ONBOARD_DB_PASSWORD")
    if any(not os.environ.get(key) for key in required):
        raise ValueError("Separate ONBOARD_DB_HOST/NAME/USER/PASSWORD are required")
    return URL.create("mariadb+pymysql", username=os.environ["ONBOARD_DB_USER"],
                      password=os.environ["ONBOARD_DB_PASSWORD"], host=os.environ["ONBOARD_DB_HOST"],
                      port=int(os.environ.get("ONBOARD_DB_PORT", "3306")),
                      database=os.environ["ONBOARD_DB_NAME"])


def main():
    parser = argparse.ArgumentParser(description="Create a private, inactive company schema draft.")
    parser.add_argument("--company-id", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--industry", required=True)
    args = parser.parse_args()
    # No candidate secret or raw SQL error is printed. Require the operator
    # to provision a separate read-only account before using this CLI.
    engine = None
    try:
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", args.company_id) or args.company_id == "security_company":
            raise ValueError("Invalid candidate company")
        url = candidate_url()
        engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
        with engine.connect() as conn:
            conn.execute(text("SET SESSION TRANSACTION READ ONLY"))
            catalog = discover_catalog(inspect(conn), url.database)
        path = write_draft(args.company_id, args.name, args.industry, catalog,
                           root=PROJECT_ROOT / "storage/private/company_drafts")
        print("Draft created:", path)
        print("Tables:", catalog["table_count"], "| FK groups:", catalog["foreign_key_count"])
        print("Not activated. Business meanings and permissions require review.")
    except Exception as exc:
        print("Discovery failed:", type(exc).__name__, "(check separate credentials, schema and draft directory)")
        raise SystemExit(1) from None
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
