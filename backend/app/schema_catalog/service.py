"""Schema catalog service (spec §5.1, §5.3).

Loads docs/schema_catalog.json (generated in Phase 1 from the restored
original database) and serves permission-filtered schema views:

- HARD-DENIED columns (credential/token material) are never exposed to any
  role — they do not appear in prompts, linking or results.
- SENSITIVE columns are exposed only to admin.
- Tables outside a role's RBAC group are not exposed to that role.

The catalog is the single source of schema truth for linking, validation
and prompt construction; the full schema is never sent to an LLM — callers
request a filtered view for the tables selected by schema linking.
"""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field
from functools import lru_cache

from app.auth.permissions import check_column_access, check_table_access, load_catalog_index
from app.core.config import get_settings
from app.database.models import Role


@dataclass
class ColumnInfo:
    name: str
    type: str
    nullable: bool = True
    key: str | None = None
    comment: str = ""


@dataclass
class TableInfo:
    name: str
    comment: str = ""
    row_count: int = 0
    columns: list[ColumnInfo] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    foreign_keys: list[dict] = field(default_factory=list)  # {column, referenced_table, referenced_column}

    foreign_key_groups: list[list[dict]] = field(default_factory=list)
    unique_keys: list[list[str]] = field(default_factory=list)

    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]

    def has_column(self, name: str) -> bool:
        return name.lower() in {c.name.lower() for c in self.columns}


@dataclass
class Catalog:
    tables: dict[str, TableInfo] = field(default_factory=dict)
    database: str = ""

    # -- lookups ---------------------------------------------------------
    def table(self, name: str) -> TableInfo | None:
        return self.tables.get(name.lower())

    def table_names(self) -> list[str]:
        return sorted(self.tables)

    def join_edges(self) -> list[tuple[str, str, str, str]]:
        """All FK edges as (table, column, ref_table, ref_column)."""
        edges = []
        for t in self.tables.values():
            for fk in t.foreign_keys:
                edges.append((t.name, fk["column"], fk["referenced_table"], fk["referenced_column"]))
        return edges

    def neighbours(self, table: str) -> set[str]:
        out: set[str] = set()
        for a, _c, b, _rc in self.join_edges():
            if a == table:
                out.add(b)
            if b == table:
                out.add(a)
        return out

    # -- permission-filtered views ---------------------------------------
    def visible_columns(self, role: Role, table: str) -> list[ColumnInfo]:
        """Columns of `table` the role may see/use. Hard-denied columns are
        excluded for every role; sensitive columns only for admin."""
        info = self.table(table)
        if info is None:
            return []
        index = load_catalog_index()
        return [
            c
            for c in info.columns
            if check_column_access(role, table, c.name, index).allowed
        ]

    def role_can_access_table(self, role: Role, table: str) -> bool:
        if table not in self.tables:
            return False
        return check_table_access(role, table).allowed

    def filtered_schema(self, role: Role, tables: list[str]) -> dict:
        """Permission-filtered schema for the given tables only."""
        view: dict[str, dict] = {}
        for name in tables:
            info = self.table(name)
            if info is None or not self.role_can_access_table(role, name):
                continue
            view[name] = {
                "columns": [
                    {"name": c.name, "type": c.type} for c in self.visible_columns(role, name)
                ],
                "primary_key": [
                    pk for pk in info.primary_key
                    if pk in {c.name for c in self.visible_columns(role, name)}
                ],
                "foreign_keys": [
                    fk for fk in info.foreign_keys
                    if fk["referenced_table"] in tables
                    and self.role_can_access_table(role, fk["referenced_table"])
                    and fk["column"] in {c.name for c in self.visible_columns(role, name)}
                    and fk["referenced_column"] in {
                        c.name for c in self.visible_columns(role, fk["referenced_table"])
                    }
                ],
                "row_count": info.row_count,
            }
        for name, spec in view.items():
            info = self.table(name)
            groups = (info.foreign_key_groups or [[fk] for fk in info.foreign_keys]) if info else []
            complete = [g for g in groups if g and all(fk in spec["foreign_keys"] for fk in g)]
            spec["foreign_keys"] = [fk for group in complete for fk in group]
            spec["composite_keys"] = [g for g in complete if len(g) > 1]
            if info and spec["primary_key"] != info.primary_key:
                spec["primary_key"] = []
        return view

    @staticmethod
    def render_schema_text(view: dict) -> str:
        """Compact text rendering of a filtered schema view for prompts."""
        lines: list[str] = []
        for name, spec in view.items():
            cols = ", ".join(f"{c['name']} {c['type']}" for c in spec["columns"])
            lines.append(f"TABLE {name} ({cols})")
            for group in spec.get("composite_keys", []):
                pairs = ", ".join(f"{name}.{fk['column']} = {fk['referenced_table']}.{fk['referenced_column']}" for fk in group)
                lines.append(f"  COMPOSITE FK (all predicates required): {pairs}")
            for fk in spec["foreign_keys"]:
                lines.append(
                    f"  FK {name}.{fk['column']} -> {fk['referenced_table']}.{fk['referenced_column']}"
                )
        return "\n".join(lines)


@lru_cache(maxsize=8)
def _cached_catalog(tenant, catalog_bytes, profile_json):
    return catalog_from_data(json.loads(catalog_bytes))


def load_catalog() -> Catalog:
    from app.schema_catalog.snapshot import active_catalog_snapshot
    return deepcopy(_cached_catalog(*active_catalog_snapshot()))


def catalog_from_data(data: dict) -> Catalog:
    """Build a structural catalog without changing active authorization."""
    catalog = Catalog(database=data.get("database", ""))
    for t in data.get("tables", []):
        info = TableInfo(
            name=t["name"],
            comment=t.get("comment", ""),
            row_count=t.get("row_count", 0),
        )
        for c in t.get("columns", []):
            info.columns.append(
                ColumnInfo(
                    name=c["name"],
                    type=c.get("type", ""),
                    nullable=bool(c.get("nullable", True)),
                    key=c.get("key"),
                    comment=c.get("comment", ""),
                )
            )
        pk = t.get("primary_key") or []
        if isinstance(pk, dict):  # tolerate alternate catalog shapes
            pk = pk.get("columns", [])
        info.primary_key = list(pk)
        # Only complete declared unique keys prove uniqueness. A column's
        # information_schema KEY flag does not encode a composite key.
        unique = [x.get('columns', x.get('column_names', [])) if isinstance(x,dict) else x
                  for x in t.get('unique_constraints', [])]
        unique += [x.get('columns', []) for x in t.get('indexes', []) if x.get('unique')]
        for key in unique:
            if key and all(isinstance(c,str) and info.has_column(c) for c in key):
                normalized = [c.lower() for c in key]
                if normalized not in info.unique_keys:
                    info.unique_keys.append(normalized)
        for fk in t.get("foreign_keys", []):
            group = [{k: col[k] for k in ("column", "referenced_table", "referenced_column")}
                     for col in fk.get("columns", [])]
            if group:
                info.foreign_key_groups.append(group)
                info.foreign_keys.extend(group)
        catalog.tables[info.name] = info
    return catalog
