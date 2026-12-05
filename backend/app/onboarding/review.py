"""Trusted offline operator review, not an LLM authorization action.

A reviewed candidate is deliberately NOT a runtime-active profile. All
columns default denied; explicit table/column grants are required. A
separate trusted operator must resolve business meanings and row identity.
"""
from __future__ import annotations

import argparse
import json
from typing import Literal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from app.company.entity_rules import EntityRule, Identifier, check_rule_catalog
from app.company.registry import CompanyProfile
from app.onboarding.semantic_discovery import (
    draft_folder, read_draft, digest, write_private, blocked_name,
)
from app.schema_catalog.service import catalog_from_data


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    catalog_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1, max_length=200)
    business_meanings_confirmed: Literal[True]
    permissions_confirmed: Literal[True]
    identity_mapping_confirmed: Literal[True]
    business_domains: list[str]
    entity_rules: dict[Identifier, EntityRule]
    metric_entities: dict[Identifier, Identifier]
    # role -> table -> explicitly approved columns; no ALL or wildcard.
    column_grants: dict[Identifier, dict[Identifier, list[Identifier]]]
    row_policies: dict[Identifier, dict[Identifier, Identifier]] = Field(default_factory=dict)


def build_reviewed_candidate(profile, raw, data, review):
    if profile.state != "draft" or profile.runtime != "generic_pending":
        raise ValueError("Only inactive drafts can be reviewed")
    if review.catalog_sha256 != digest(raw):
        raise ValueError("Catalog changed since review")
    catalog = catalog_from_data(data)
    raw_tables = {t["name"]:t for t in data["tables"]}
    if not review.column_grants or not review.column_grants.get("admin"):
        raise ValueError("Explicit administrator grants required")
    if not set(review.metric_entities.values()).issubset(review.entity_rules):
        raise ValueError("Unregistered metric entity")
    # Current app role enum is still fixed; reject unsupported identities
    # rather than claiming arbitrary roles can already log in.
    from app.database.models import Role
    known_roles = {r.value for r in Role}
    if not set(review.column_grants).issubset(known_roles):
        raise ValueError("Role not supported by current identity model")
    for role, grants in review.column_grants.items():
        for table, columns in grants.items():
            if table not in raw_tables or blocked_name(table) or not columns or len(columns)!=len(set(columns)):
                raise ValueError("Invalid table grant")
            available = {c["name"]:c for c in raw_tables[table]["columns"]}
            for name in columns:
                if name not in available or blocked_name(name) or (
                    available[name].get("sensitive") or {}).get("category") in ("password/credential","token"):
                    raise ValueError("Unknown or credential-like column grant")
    for role, policies in review.row_policies.items():
        grants = review.column_grants.get(role,{})
        for table,column in policies.items():
            if column not in grants.get(table,[]):
                raise ValueError("Row policy requires approved identity column")
            # Existing authenticated identity is an integer business_user_id.
            info = catalog.table(table)
            col = next(c for c in info.columns if c.name == column)
            if "int" not in col.type.casefold():
                raise ValueError("Current identity model supports integer row scope only")
    # All proposed entity fields must have explicit admin authorization.
    admin = review.column_grants["admin"]
    for rule in review.entity_rules.values():
        check_rule_catalog(rule,catalog)
        if not set([rule.key,*rule.filters,*rule.unrestricted_columns]).issubset(admin.get(rule.table,[])):
            raise ValueError("Entity metadata is outside approved columns")
        if rule.related and not set([rule.related.foreign_key,*rule.related.filters]).issubset(admin.get(rule.related.table,[])):
            raise ValueError("Related metadata is outside approved columns")
    metrics = {}
    for metric,name in review.metric_entities.items():
        rule = review.entity_rules[name]
        item = {"description":rule.description,"root":rule.table,"filters":rule.filters,
                "required_tables":[rule.table]}
        if rule.related:
            item["required_tables"].append(rule.related.table)
            item["assignment_filters"] = rule.related.filters
        metrics[metric] = item
    candidate = profile.model_dump()
    candidate.update(version=profile.version+1, business_domains=review.business_domains,
        entity_rules={k:v.model_dump() for k,v in review.entity_rules.items()},
        metric_entities=review.metric_entities,metrics=metrics,
        role_table_groups={role:list(grants) for role,grants in review.column_grants.items()},
        row_policies=review.row_policies, column_grants=review.column_grants)
    # Validate structural profile, but keep state=draft and runtime=generic_pending.
    candidate = CompanyProfile.model_validate(candidate)
    return {"state":"reviewed_inactive","catalog_sha256":review.catalog_sha256,
            "reviewer":review.reviewer,"column_grants":review.column_grants,
            "profile":candidate.model_dump()}


def main():
    parser = argparse.ArgumentParser(description="Validate operator-reviewed candidate rules and grants.")
    parser.add_argument("--company-id",required=True)
    parser.add_argument("--review-file",type=Path,required=True)
    args = parser.parse_args()
    try:
        folder = draft_folder(args.company_id)
        profile,raw,data = read_draft(folder)
        review = Review.model_validate_json(args.review_file.read_text(encoding="utf-8"))
        candidate = build_reviewed_candidate(profile,raw,data,review)
        write_private(folder / "reviewed_candidate.json",candidate)
        print("Reviewed candidate saved; activation remains blocked.")
    except Exception as exc:
        print("Review failed:",type(exc).__name__)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
