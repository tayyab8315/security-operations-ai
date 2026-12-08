"""Versioned company profiles; one approved profile per process.

The legacy security runtime and explicitly prepared admin-only pilot profiles
are supported. Unreviewed drafts are never runtime authorization.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.core.config import PROJECT_ROOT, get_settings
from app.company.entity_rules import EntityRule, Identifier

BUNDLED = PROJECT_ROOT / "company_profiles/security_company/profile.json"


class RowScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str
    tables: list[str]
    column: str


class PromptRules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    routing: str
    schema_selection: str
    sql_generation: str


class CompanyProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    version: int = Field(ge=1)
    state: Literal["draft", "approved"]
    runtime: Literal["security_v1", "generic_pending", "generic_pilot"]
    name: str = Field(min_length=1, max_length=200)
    industry: str = Field(min_length=1, max_length=200)
    assistant_title: str = Field(min_length=1, max_length=200)
    identity: str
    capabilities: dict[str, str]
    business_domains: list[str]
    catalog_path: str
    examples_path: str | None = None
    benchmark_path: str | None = None
    definitions: list[dict]
    metrics: dict[str, dict]
    entity_rules: dict[Identifier, EntityRule] = Field(default_factory=dict)
    legacy_person_entities: dict[str, str] = Field(default_factory=dict)
    metric_entities: dict[str, str] = Field(default_factory=dict)
    metric_response_templates: dict[str, dict[str, str]] = Field(default_factory=dict)
    status_vocabularies: dict[str, dict]
    synthetic_status_columns: list[str]
    term_table_synonyms: dict[str, list[str]]
    role_table_groups: dict[str, Literal["ALL"] | list[str]]
    row_scope: RowScope | None
    row_policies: dict[str, dict[Identifier, Identifier]] = Field(default_factory=dict)
    column_grants: dict[str, dict[Identifier, list[Identifier]]] | None = None
    prompt_rules: PromptRules
    pilot_binding: dict | None = None

    @model_validator(mode="after")
    def required_fields(self):
        if not self.capabilities.get("english"):
            raise ValueError("English capability fallback is required")
        if self.runtime == "generic_pilot":
            if self.id == "security_company" or self.state != "approved" or not self.pilot_binding:
                raise ValueError("Invalid pilot profile")
            if self.column_grants is None or not self.column_grants.get("admin") or not self.benchmark_path:
                raise ValueError("Pilot requires explicit grants and reviewed benchmark")
            if self.row_scope is not None or self.row_policies.get("admin") or self.legacy_person_entities:
                raise ValueError("Unsupported pilot administrator or legacy identity policy")
        elif self.pilot_binding is not None:
            raise ValueError("Pilot binding cannot appear on non-pilot profile")
        if self.state == "approved" and not self.catalog_path:
            raise ValueError("Approved profile needs a catalog")
        for rule in self.definitions:
            if not {"term", "definition", "sql_hint", "provenance"} <= rule.keys():
                raise ValueError("Incomplete business definition")
            if rule["provenance"] not in ("CONFIRMED", "INFERRED", "UNCONFIRMED"):
                raise ValueError("Invalid business definition provenance")
        if not set(self.legacy_person_entities.values()).issubset(self.entity_rules):
            raise ValueError("Unknown compatibility entity")
        if set(self.metric_entities) != set(self.metrics) or not set(self.metric_entities.values()).issubset(self.entity_rules):
            raise ValueError("Unknown or incomplete metric/entity mapping")
        for metric, entity in self.metric_entities.items():
            rule = self.entity_rules[entity]
            expected = {rule.table} | ({rule.related.table} if rule.related else set())
            if set(self.metrics[metric].get("required_tables", [])) != expected:
                raise ValueError("Metric tables differ from entity metadata")
            if self.metrics[metric].get("root") != rule.table or self.metrics[metric].get("filters", {}) != rule.filters:
                raise ValueError("Metric filters differ from entity metadata")
            if self.metrics[metric].get("assignment_filters", {}) != (rule.related.filters if rule.related else {}):
                raise ValueError("Metric related filters differ from entity metadata")
        from string import Formatter
        for metric, translations in self.metric_response_templates.items():
            if metric not in self.metrics or not translations:
                raise ValueError("Response template requires registered metric")
            for language, template in translations.items():
                if not language or not template.strip() or len(template) > 500:
                    raise ValueError("Invalid metric response template")
                parts = list(Formatter().parse(template))
                fields = [(name, spec, conversion) for _, name, spec, conversion in parts if name is not None]
                if fields != [("n", "", None)]:
                    raise ValueError("Metric response must contain exactly one plain n placeholder")
        if self.column_grants is not None:
            if set(self.column_grants) != set(self.role_table_groups):
                raise ValueError("Explicit grants must cover exactly configured roles")
            for role, grants in self.column_grants.items():
                tables = self.role_table_groups[role]
                if tables == "ALL" or set(tables) != set(grants):
                    raise ValueError("Explicit grants require exact table permissions")
                if any(not columns or len(set(columns)) != len(columns) for columns in grants.values()):
                    raise ValueError("Empty or duplicate column grants")
        for role, policies in self.row_policies.items():
            tables = self.role_table_groups.get(role)
            if tables is None or (tables != "ALL" and not set(policies).issubset(tables)):
                raise ValueError("Row policy requires table permission")
            if self.row_scope and self.row_scope.role == role:
                if any(t in self.row_scope.tables and c != self.row_scope.column for t,c in policies.items()):
                    raise ValueError("Conflicting row policies")
        return self

    def public_context(self):
        return {"id": self.id, "name": self.name, "industry": self.industry,
                "business_domains": self.business_domains, "version": self.version}


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def read_profile(path: Path) -> CompanyProfile:
    return CompanyProfile.model_validate(json.loads(path.read_text(encoding="utf-8")))


def validate_runtime(profile: CompanyProfile):
    if profile.runtime == "generic_pilot":
        if not get_settings().company_pilot_enabled:
            raise ValueError("Pilot mode is not explicitly enabled")
        from app.company.pilot_binding import check_pilot_configuration
        check_pilot_configuration(get_settings(), profile)
        return
    if profile.state != "approved" or profile.runtime != "security_v1" or profile.id != "security_company":
        raise ValueError("Company profile is not approved for the implemented security_v1 runtime")
    baseline = read_profile(BUNDLED)
    fields = ("definitions", "metrics", "status_vocabularies", "synthetic_status_columns",
              "term_table_synonyms", "role_table_groups", "row_scope", "prompt_rules",
              "catalog_path", "examples_path", "benchmark_path", "business_domains", "industry",
              "entity_rules", "legacy_person_entities", "metric_entities", "metric_response_templates", "row_policies", "column_grants", "pilot_binding")
    if any(getattr(profile, field) != getattr(baseline, field) for field in fields):
        raise ValueError("Profile policy differs from the reviewed security runtime; generic activation is pending")


@lru_cache(maxsize=1)
def get_company_profile() -> CompanyProfile:
    profile = read_profile(resolve_path(get_settings().company_profile_path))
    validate_runtime(profile)
    return profile
