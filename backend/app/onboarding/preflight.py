"""Offline deployment plan verification. Never starts or switches services.

A different resource name is a necessary condition, not proof of isolation.
Infrastructure permissions, ownership, secrets and actual connectivity still
need a trusted deployment operator and live acceptance checks.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field
from app.core.config import get_settings
from app.onboarding.semantic_discovery import draft_folder, read_draft, digest, write_private
from app.company.registry import CompanyProfile


class DeploymentPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_id: str
    catalog_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewed_candidate_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    business_db_name: str
    business_db_user: str
    app_db_name: str
    app_db_user: str
    redis_url: str  # no credentials permitted in this plan
    qdrant_url: str
    qdrant_collection: str
    document_storage_dir: str
    isolation_confirmed: bool
    separate_jwt_secret_confirmed: bool


def endpoint(url, schemes):
    parsed = urlsplit(url)
    if parsed.scheme not in schemes or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Plan requires credential-free service address")
    port = parsed.port or {"redis":6379,"rediss":6379,"http":80,"https":443}[parsed.scheme]
    host = parsed.hostname.casefold()
    if host in ("localhost","127.0.0.1","::1"):
        host = "loopback"
    return host,port


def overlaps(a,b):
    return a == b or a in b.parents or b in a.parents


def plan_errors(plan, profile, raw_catalog, raw_review, active):
    errors=[]
    if plan.company_id != profile.id or plan.catalog_sha256 != digest(raw_catalog) or plan.reviewed_candidate_sha256 != digest(raw_review):
        errors.append("candidate_or_catalog_changed")
    prefix=profile.id+"_"
    for name in ("business_db_name","business_db_user","app_db_name","app_db_user","qdrant_collection"):
        value=getattr(plan,name)
        if not value.startswith(prefix) or not re.fullmatch(r"[a-z][a-z0-9_]{1,62}",value):
            errors.append("company_namespace_required:"+name)
    for name in ("business_db_name","business_db_user","app_db_name","app_db_user"):
        if getattr(plan,name)==getattr(active,name):
            errors.append("active_resource_reused:"+name)
    if plan.business_db_name != json.loads(raw_catalog).get("database"):
        errors.append("business_database_differs_from_review")
    try:
        # Dedicated service endpoints, not merely Redis DB indexes or
        # Qdrant collection names. Names/ports alone cannot prove ACLs.
        if endpoint(plan.redis_url,{"redis","rediss"})==endpoint(active.redis_url,{"redis","rediss"}):
            errors.append("redis_endpoint_reused")
        if endpoint(plan.qdrant_url,{"http","https"})==endpoint(active.qdrant_url,{"http","https"}):
            errors.append("qdrant_endpoint_reused")
    except ValueError:
        errors.append("invalid_or_credential_bearing_endpoint")
    if plan.qdrant_collection == active.qdrant_documents_collection:
        errors.append("qdrant_collection_reused")
    path=Path(plan.document_storage_dir)
    if not path.is_absolute() or path.name != profile.id or overlaps(path.resolve(),active.document_storage_root.resolve()):
        errors.append("document_storage_not_separate")
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        errors.append("document_storage_not_empty")
    if not plan.isolation_confirmed or not plan.separate_jwt_secret_confirmed:
        errors.append("operator_isolation_confirmation_missing")
    return errors


def verify_plan(folder, plan, active):
    draft,raw,data=read_draft(folder)
    raw_review=(folder/"reviewed_candidate.json").read_bytes()
    reviewed=json.loads(raw_review)
    if reviewed.get("state")!="reviewed_inactive" or reviewed.get("catalog_sha256")!=digest(raw):
        raise ValueError("Missing or stale review")
    profile=CompanyProfile.model_validate(reviewed["profile"])
    if profile.id!=draft.id or profile.runtime!="generic_pending" or profile.state!="draft" or profile.column_grants!=reviewed.get("column_grants"):
        raise ValueError("Invalid reviewed candidate")
    return plan_errors(plan,profile,raw,raw_review,active)


def main():
    parser=argparse.ArgumentParser(description="Check isolation prerequisites without connecting to services.")
    parser.add_argument("--company-id",required=True)
    parser.add_argument("--plan-file",type=Path,required=True)
    args=parser.parse_args()
    try:
        folder=draft_folder(args.company_id)
        plan=DeploymentPlan.model_validate_json(args.plan_file.read_text(encoding="utf-8"))
        errors=verify_plan(folder,plan,get_settings())
        if errors:
            for code in errors:
                print(code)
            raise SystemExit(1)
        write_private(folder/"deployment_preflight.json",{
            "state":"configuration_checked_inactive","catalog_sha256":plan.catalog_sha256,
            "reviewed_candidate_sha256":plan.reviewed_candidate_sha256,
            "checks":"offline_configuration_only",
            "live_isolation_verified":False,"activation_allowed":False})
        print("Offline configuration checks passed. Live isolation and activation remain pending.")
    except Exception as exc:
        print("Preflight failed:",type(exc).__name__)
        raise SystemExit(1) from None


if __name__=="__main__":
    main()
