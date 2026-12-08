"""Authorization model: RBAC table groups + catalog-driven column rules.

Enforced in trusted code (spec §12), never in prompts:

1. HARD-DENY columns — denied for EVERY role including admin:
   credential/token material (any column whose name contains password,
   token or secret, or whose schema-catalog category is
   'password/credential' or 'token').
2. SENSITIVE columns — flagged in docs/schema_catalog.json: denied for all
   non-admin roles.
3. Table groups per role: a role may read only the business tables in its
   group; unknown tables and unknown roles are denied by default
   (fail closed).

Row-level scoping (e.g. a guard seeing only their own records) is enforced
in the Phase 3 execution layer on top of these table/column boundaries.
"""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field
from functools import lru_cache

from app.core.config import get_settings
from app.database.models import Role

HARD_DENY_NAME_PARTS = ("password", "token", "secret")
HARD_DENY_CATEGORIES = {"password/credential", "token"}
EXPLICIT_DENY_NAME_PARTS = ("password", "token", "secret", "credential", "api_key", "private_key")

# Role policies from the approved company profile; unknown roles still deny.
from app.company.registry import get_company_profile

ROLE_TABLE_GROUPS: dict[Role, set[str] | str] = {
    Role(role): ("ALL" if tables == "ALL" else set(tables))
    for role, tables in get_company_profile().role_table_groups.items()
}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""


@dataclass
class CatalogIndex:
    tables: set[str] = field(default_factory=set)
    sensitive: dict[str, dict[str, str]] = field(default_factory=dict)  # table -> col -> category
    columns: dict[str, set[str]] = field(default_factory=dict)
    column_grants: dict[str, dict[str, list[str]]] | None = None
    role_groups: dict[str, set[str] | str] | None = None

    def is_hard_denied(self, table: str, column: str) -> bool:
        low = column.lower()
        if any(part in low for part in HARD_DENY_NAME_PARTS):
            return True
        category = self.sensitive.get(table, {}).get(column)
        return category in HARD_DENY_CATEGORIES

    def is_sensitive(self, table: str, column: str) -> bool:
        return column in self.sensitive.get(table, {})


@lru_cache(maxsize=8)
def _cached_catalog_index(tenant, catalog_bytes, profile_json):
    from app.company.registry import CompanyProfile
    return catalog_index_from_data(json.loads(catalog_bytes), CompanyProfile.model_validate_json(profile_json))


def load_catalog_index() -> CatalogIndex:
    from app.schema_catalog.snapshot import active_catalog_snapshot
    tenant, catalog_bytes, profile_json = active_catalog_snapshot()
    return deepcopy(_cached_catalog_index(tenant, catalog_bytes, profile_json))


def catalog_index_from_data(data, profile):
    index = CatalogIndex(column_grants=profile.column_grants,
                         role_groups={r: ("ALL" if t == "ALL" else set(t)) for r,t in profile.role_table_groups.items()})
    for table in data.get("tables", []):
        name = table["name"]
        index.tables.add(name)
        index.columns[name] = {c["name"] for c in table.get("columns", [])}
        for col in table.get("columns", []):
            flag = col.get("sensitive") or {}
            if flag.get("sensitive"):
                index.sensitive.setdefault(name, {})[col["name"]] = flag.get("category") or "sensitive"
    return index


def check_table_access(role: Role, table: str, index: CatalogIndex | None = None) -> Decision:
    index = index or load_catalog_index()
    if table not in index.tables:
        return Decision(False, f"unknown table: {table}")
    if index.column_grants is not None and any(p in table.lower() for p in EXPLICIT_DENY_NAME_PARTS):
        return Decision(False, "credential-like table denied")
    if not isinstance(role, Role):
        return Decision(False, "unknown role")
    groups = index.role_groups if index.role_groups is not None else ROLE_TABLE_GROUPS
    group = groups.get(role.value)
    if index.column_grants is not None and not index.column_grants.get(role.value, {}).get(table):
        return Decision(False, "table not explicitly granted")
    if group is None:
        return Decision(False, f"unknown role: {role}")
    if group == "ALL" or table in group:  # type: ignore[operator]
        return Decision(True)
    return Decision(False, f"role {role.value} may not access table {table}")


def check_column_access(
    role: Role, table: str, column: str, index: CatalogIndex | None = None
) -> Decision:
    index = index or load_catalog_index()
    table_decision = check_table_access(role, table, index)
    if not table_decision.allowed:
        return table_decision
    if table in index.columns and column not in index.columns[table]:
        return Decision(False, "unknown column")
    if index.is_hard_denied(table, column):
        return Decision(False, f"column {table}.{column} is credential/token material: denied for all roles")
    if index.column_grants is not None:
        if any(p in column.lower() or p in table.lower() for p in EXPLICIT_DENY_NAME_PARTS):
            return Decision(False, "credential-like identifier denied")
        if column not in index.column_grants.get(role.value, {}).get(table, []):
            return Decision(False, "column not explicitly granted")
        # Explicit grants are reviewed per role, including columns originally
        # flagged unreviewed. Hard-denied categories above always win.
        return Decision(True)
    if index.sensitive.get(table, {}).get(column) == "unreviewed":
        return Decision(False, "unreviewed column")
    if index.is_sensitive(table, column) and role != Role.admin:
        return Decision(False, f"column {table}.{column} is sensitive: denied for role {role.value}")
    return Decision(True)


def filter_allowed_columns(
    role: Role, table: str, columns: list[str], index: CatalogIndex | None = None
) -> tuple[list[str], list[str]]:
    """Split requested columns into (allowed, denied) for a role."""
    index = index or load_catalog_index()
    allowed, denied = [], []
    for col in columns:
        (allowed if check_column_access(role, table, col, index).allowed else denied).append(col)
    return allowed, denied
