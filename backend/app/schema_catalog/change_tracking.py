"""Read-only schema change inventory and review-only refresh.

No live DDL, automatic grants, catalog overwrite or metadata activation.
The operator may review the proposed changes independently.
"""
from __future__ import annotations
import hashlib
import json
import re
from app.schema_catalog.intelligence import structural_inventory, structural_digest


def normalize_type(value):
    # Normalize SQLAlchemy inspector spelling, not quoted enum/set values.
    chunks = re.split(r"('(?:''|[^'])*')", str(value).strip())
    for i in range(0, len(chunks), 2):
        chunks[i] = re.sub(r"\s+", " ", chunks[i].lower())
        chunks[i] = re.sub(r"\binteger\b", "int", chunks[i])
        chunks[i] = re.sub(r"\s*([(),])\s*", r"\1", chunks[i])
    return "".join(chunks)


def comparable_inventory(data):
    """Structural comparison omits sensitivity classification and row counts."""
    source = structural_inventory(data)
    result = {}
    for name, item in source.items():
        cols = {c: {"type": normalize_type(meta["type"]), "nullable": meta["nullable"]}
                for c, meta in item["columns"].items()}
        primary = item["primary_key"]
        indexes = { (tuple(idx["columns"]), idx["unique"]) for idx in item["indexes"]
                   if not (idx["unique"] and idx["columns"] == primary)}
        unique = {tuple(key) for key in item["unique_constraints"] if key != primary}
        result[name] = {
            "columns": cols, "primary_key": primary,
            "foreign_keys": item["foreign_keys"],
            "unique_constraints": sorted(unique),
            "indexes": sorted(indexes),
            "unreviewed_external_relationships": item["unreviewed_external_relationships"],
        }
    return result


def schema_diff(previous, candidate):
    before, after = comparable_inventory(previous), comparable_inventory(candidate)
    added, removed = sorted(set(after)-set(before)), sorted(set(before)-set(after))
    changed = {}
    for name in sorted(set(before)&set(after)):
        old, new = before[name], after[name]
        if old == new:
            continue
        a,b = old["columns"], new["columns"]
        fields = sorted(k for k in old if k != "columns" and old[k] != new[k])
        changed[name] = {"added_columns": sorted(set(b)-set(a)),
                         "removed_columns": sorted(set(a)-set(b)),
                         "modified_columns": sorted(c for c in set(a)&set(b) if a[c]!=b[c]),
                         "changed_constraints": fields}
    return {
        "state": "review_required" if added or removed or changed else "unchanged",
        "previous_digest": structural_digest(structural_inventory(previous)),
        "candidate_digest": structural_digest(structural_inventory(candidate)),
        "added_tables": added, "removed_tables": removed, "changed_tables": changed,
        "activation_allowed": False,
    }


def discover_live_candidate():
    from sqlalchemy import inspect, text
    from app.core.config import get_settings
    from app.database.business import get_business_engine
    from app.onboarding.discovery import discover_catalog
    expected = get_settings().business_db_name
    with get_business_engine().connect() as conn:
        actual = conn.execute(text("SELECT DATABASE()")).scalar_one()
        if actual != expected:
            raise ValueError("Unexpected business database")
        conn.execute(text("SET SESSION TRANSACTION READ ONLY"))
        return discover_catalog(inspect(conn), actual)


def detailed_live_errors():
    from app.core.config import get_settings
    previous = json.loads(get_settings().catalog_file.read_text(encoding="utf-8"))
    diff = schema_diff(previous, discover_live_candidate())
    if diff["state"] == "unchanged":
        return []
    # Do not put private identifiers into a user-facing error.
    return ["Detailed schema drift: administrator review required"]


def revision_id(report):
    return hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
