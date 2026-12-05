"""Prepare an admin-only pilot from a reviewed candidate and reference suite.

Run from the EXISTING operator deployment; does not connect, provision, or
activate anything. Then copy the private bundle to a separate deployment
with the same absolute paths or regenerate it there under operator control.
"""
from __future__ import annotations
import argparse
import json
import uuid
from pathlib import Path

from app.company.registry import CompanyProfile
from app.core.config import get_settings
from app.evaluation.manifest import read_manifest
from app.onboarding.preflight import DeploymentPlan, verify_plan
from app.onboarding.semantic_discovery import draft_folder, read_draft, digest, write_private


def prepare(folder,plan,benchmark_path,active):
    problems=verify_plan(folder,plan,active)
    if problems:
        raise ValueError("Offline isolation checks failed")
    profile,raw,data=read_draft(folder)
    reviewed=json.loads((folder/"reviewed_candidate.json").read_text(encoding="utf-8"))
    if reviewed["profile"].get("row_policies",{}).get("admin"):
        raise ValueError("Admin-scoped benchmark is unsupported")
    entries=read_manifest(benchmark_path)
    if len(entries)<10:
        raise ValueError("Pilot requires at least ten reviewed questions")
    # Runtime identifiers are case-sensitive at the catalog boundary;
    # the current MariaDB validator normalizes to lowercase.
    import re
    for table in data["tables"]:
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,63}",table["name"]) or any(
                not re.fullmatch(r"[a-z_][a-z0-9_]{0,63}",c["name"]) for c in table["columns"]):
            raise ValueError("Pilot requires supported lowercase identifiers")
    target=folder/"pilot_benchmark.json"
    out=folder/"pilot_profile.json"
    if target.exists() or out.exists():
        raise FileExistsError("Pilot bundle already exists; use a new review revision")
    write_private(target,entries)
    value=reviewed["profile"]
    value.update(state="approved",runtime="generic_pilot",
        catalog_path=str((folder/"schema_catalog.draft.json").resolve()),
        benchmark_path=str(target.resolve()),examples_path=None,
        identity="AI assistant for "+profile.name+"; not a human.",
        capabilities={"english":"I can answer authorized company database questions and questions about uploaded company documents."},
        pilot_binding={**plan.model_dump(exclude={"company_id","reviewed_candidate_sha256","isolation_confirmed","separate_jwt_secret_confirmed"}),
                       "deployment_id":uuid.uuid4().hex,"benchmark_sha256":digest(target.read_bytes())})
    pilot=CompanyProfile.model_validate(value)
    write_private(out,pilot.model_dump())
    return out


def main():
    parser=argparse.ArgumentParser(description="Prepare a private pilot profile; no service changes.")
    parser.add_argument("--company-id",required=True)
    parser.add_argument("--plan-file",type=Path,required=True)
    parser.add_argument("--benchmark-file",type=Path,required=True)
    parser.add_argument("--confirm-reviewed-references",action="store_true")
    args=parser.parse_args()
    if not args.confirm_reviewed_references:
        parser.error("Independent operator review of reference SQL is required")
    try:
        path=prepare(draft_folder(args.company_id),DeploymentPlan.model_validate_json(args.plan_file.read_text()),
                     args.benchmark_file,get_settings())
        print("Pilot bundle prepared:",path)
        print("No activation. Configure a separate deployment and run live binding checks.")
    except Exception as exc:
        print("Pilot preparation failed:",type(exc).__name__)
        raise SystemExit(1) from None


if __name__=="__main__":
    main()
