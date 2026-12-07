"""Immutable reviewed table descriptions; never a source of permissions or SQL."""
from __future__ import annotations
import hashlib
import json
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select

from app.database.models import SemanticTableRevision
from app.schema_catalog.intelligence import (
    TableMeaning, structural_inventory, structural_digest, provider_inventory,
)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
        separators=(",", ":")).encode("utf-8")).hexdigest()


def binding(company_id, profile_version, inventory, approved_columns):
    visible = provider_inventory(inventory, approved_columns)
    return {
        "company_id": company_id, "profile_version": profile_version,
        "schema_digest": structural_digest(inventory), "scope_digest": digest(visible),
    }, visible


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_id: str
    profile_version: int
    schema_digest: str
    scope_digest: str
    proposal_digest: str
    expected_revision: int = Field(ge=0)
    confirmed: StrictBool
    tables: dict[str, TableMeaning]


def validate_meanings(tables, visible, *, draft=None):
    result = {}
    for table, raw in tables.items():
        if table not in visible:
            raise ValueError("Table outside approved metadata scope")
        value = TableMeaning.model_validate(raw)
        cols = set(value.column_meanings)
        if not cols or not cols.issubset(visible[table]["columns"]):
            raise ValueError("Column outside approved metadata scope")
        if draft is not None:
            entry = draft.get("tables", {}).get(table, {})
            if entry.get("state") != "pending_review" or not cols.issubset(
                    (entry.get("proposal") or {}).get("column_meanings", {})):
                raise ValueError("Review references undiscovered metadata")
        if any(not s.strip() or len(s) > 400 for s in value.column_meanings.values()):
            raise ValueError("Invalid column description")
        if any(not s.strip() or len(s) > 120 for s in value.synonyms):
            raise ValueError("Invalid synonym")
        result[table] = value.model_dump(exclude={"review_questions"})
    return result


def latest(session, company_id):
    return session.scalars(select(SemanticTableRevision).where(
        SemanticTableRevision.company_id == company_id
    ).order_by(SemanticTableRevision.revision.desc()).limit(1)).first()


def _matches(row, expected):
    return all(getattr(row, key) == val for key, val in expected.items())


def _append(session, expected, *, expected_revision, tables, actor, source_digest,
            rollback_from=None):
    current = latest(session, expected["company_id"])
    version = current.revision if current else 0
    if version != expected_revision:
        raise ValueError("Concurrent revision; reload before publication")
    if not actor.strip() or len(actor) > 320:
        raise ValueError("Trusted reviewer identity required")
    row = SemanticTableRevision(**expected, revision=version + 1, tables=tables,
        actor=actor, source_digest=source_digest, rollback_from=rollback_from,
        created_at=datetime.now(timezone.utc))
    session.add(row)
    # Unique company/revision also rejects concurrent writers at flush/commit.
    session.flush()
    return row


def publish(session, review, draft, expected, visible, *, actor):
    if not review.confirmed or not review.tables:
        raise ValueError("Explicit nonempty review required")
    for name in ("company_id", "profile_version", "schema_digest", "scope_digest"):
        if getattr(review, name) != expected[name] or draft.get(name) != expected[name]:
            raise ValueError("Stale or foreign metadata")
    if draft.get("state") != "unconfirmed" or review.proposal_digest != digest(draft):
        raise ValueError("Review must bind exact proposal")
    tables = validate_meanings(review.tables, visible, draft=draft)
    return _append(session, expected, expected_revision=review.expected_revision,
                   tables=tables, actor=actor, source_digest=review.proposal_digest)


def rollback(session, expected, visible, *, revision, expected_revision, actor):
    source = session.scalars(select(SemanticTableRevision).where(
        SemanticTableRevision.company_id == expected["company_id"],
        SemanticTableRevision.revision == revision)).one_or_none()
    if source is None or not _matches(source, expected):
        raise ValueError("Rollback requires current schema and scope")
    restored = validate_meanings({name: {**entry, "review_questions": ["Previously reviewed"]}
                                 for name, entry in source.tables.items()}, visible)
    return _append(session, expected, expected_revision=expected_revision,
        tables=restored, actor=actor, source_digest=source.source_digest, rollback_from=revision)


def active_meanings(session, expected):
    row = latest(session, expected["company_id"])
    return dict(row.tables) if row is not None and _matches(row, expected) else {}


def current_binding(catalog):
    from app.company.registry import get_company_profile
    from app.core.config import get_settings
    from app.database.models import Role

    profile = get_company_profile()
    inventory = structural_inventory(json.loads(get_settings().catalog_file.read_text(encoding="utf-8")))
    approved = {name: {c.name for c in catalog.visible_columns(Role.admin, name)}
                for name in catalog.tables if catalog.role_can_access_table(Role.admin, name)}
    return binding(profile.id, profile.version, inventory, approved)


def runtime_meanings(catalog, role):
    """Opt-in admin-only descriptive hints; never grants access."""
    from app.core.config import get_settings
    from app.database.models import Role
    from app.database.session import get_session_factory

    if role != Role.admin or not get_settings().semantic_table_registry_enabled:
        return {}
    expected, visible = current_binding(catalog)
    with get_session_factory()() as session:
        stored = active_meanings(session, expected)
    return validate_meanings({name: {**entry, "review_questions": ["Previously reviewed"]}
                              for name, entry in stored.items()}, visible)
