"""Opt-in admin-only candidate review UI; no database switching or connections.

Only the trusted deployment operator may create drafts through the CLI.
A current-company admin can access these private drafts only after explicit
operator opt-in. No secrets, connection URLs or arbitrary filesystem paths
are accepted. Every reviewed candidate remains inactive.
"""
from __future__ import annotations

import json
import re
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, require_role, get_current_user
from app.company.registry import get_company_profile
from app.core.config import PROJECT_ROOT, get_settings
from app.database.models import Role
from app.database.session import get_db
from app.monitoring.audit import write_audit
from app.onboarding.semantic_discovery import draft_folder, read_draft, digest, write_private, structural_input
from app.onboarding.review import Review, build_reviewed_candidate

router=APIRouter(prefix="/api/company",tags=["company"])
_admin=Depends(require_role(Role.admin))


@router.get("/context")
def context(user:CurrentUser=Depends(get_current_user)):
    return {**get_company_profile().public_context(),"assistant_title":get_company_profile().assistant_title,
            "runtime":get_company_profile().runtime,
            "onboarding_enabled":bool(get_company_profile().runtime == "security_v1" and get_settings().company_onboarding_ui_enabled and user.role==Role.admin)}


def enabled():
    if get_company_profile().runtime != "security_v1" or not get_settings().company_onboarding_ui_enabled:
        raise HTTPException(403,"Candidate review UI is disabled by deployment configuration.")


def candidate_summary(folder):
    if any((folder/name).is_symlink() for name in ("profile.draft.json","schema_catalog.draft.json","semantic_proposal.json","reviewed_candidate.json","deployment_preflight.json")):
        raise ValueError("Invalid candidate files")
    profile,raw,data=read_draft(folder)
    proposal=folder/"semantic_proposal.json"
    review=folder/"reviewed_candidate.json"
    preflight=folder/"deployment_preflight.json"
    reviewed=False
    proposed=False
    checked=False
    if proposal.is_file() and not proposal.is_symlink():
        proposed=json.loads(proposal.read_text(encoding="utf-8")).get("catalog_sha256")==digest(raw)
    if review.is_file() and not review.is_symlink():
        reviewed=json.loads(review.read_text(encoding="utf-8")).get("catalog_sha256")==digest(raw)
    if reviewed and preflight.is_file() and not preflight.is_symlink():
        report=json.loads(preflight.read_text(encoding="utf-8"))
        checked=report.get("catalog_sha256")==digest(raw) and report.get("reviewed_candidate_sha256")==digest(review.read_bytes()) and report.get("state")=="configuration_checked_inactive"
    return {"id":profile.id,"name":profile.name,"industry":profile.industry,"tables":len(data["tables"]),
            "proposal_ready":proposed,"review_ready":reviewed,"configuration_checked":checked,"activation_allowed":False}


@router.get("/candidates")
def candidates(user:CurrentUser=_admin):
    enabled()
    root=PROJECT_ROOT/"storage/private/company_drafts"
    items=[]
    if root.is_dir():
        for folder in sorted(root.iterdir()):
            if folder.is_symlink() or not folder.is_dir() or not re.fullmatch(r"[a-z][a-z0-9_]{1,63}",folder.name):
                continue
            try:
                items.append(candidate_summary(folder))
            except (OSError,ValueError,KeyError):
                continue
    return {"candidates":items}


def get_candidate(company_id):
    try:
        folder=draft_folder(company_id)
        if any((folder/name).is_symlink() for name in ("profile.draft.json","schema_catalog.draft.json","semantic_proposal.json","reviewed_candidate.json","deployment_preflight.json")):
            raise ValueError("Invalid candidate")
        return folder
    except (OSError,ValueError):
        raise HTTPException(404,"Candidate not found.") from None


@router.get("/candidates/{company_id}")
def candidate(company_id:str,user:CurrentUser=_admin):
    enabled()
    folder=get_candidate(company_id)
    try:
        profile,raw,data=read_draft(folder)
        summary=candidate_summary(folder)
        proposal=None
        if summary["proposal_ready"]:
            proposal=json.loads((folder/"semantic_proposal.json").read_text(encoding="utf-8"))["proposal"]
        # No defaults/comments/sample rows. Include only structural fields
        # used in operator review, never raw connection settings or paths.
        return {"summary":summary,"catalog_sha256":digest(raw),"schema":structural_input(data),"proposal":proposal}
    except (OSError,ValueError,KeyError):
        raise HTTPException(409,"Candidate files require operator review.") from None


@router.post("/candidates/{company_id}/review")
def review_candidate(company_id:str,body:Review,user:CurrentUser=_admin,db:Session=Depends(get_db)):
    enabled()
    folder=get_candidate(company_id)
    try:
        profile,raw,data=read_draft(folder)
        # Reviewer identity comes from authenticated server context.
        body=body.model_copy(update={"reviewer":user.email})
        reviewed=build_reviewed_candidate(profile,raw,data,body)
        write_private(folder/"reviewed_candidate.json",reviewed)
    except FileExistsError:
        raise HTTPException(409,"Review already exists; use an operator-managed revision.") from None
    except (OSError,ValueError,KeyError):
        raise HTTPException(400,"Review invalid or catalog changed; check permissions and definitions.") from None
    write_audit(db,actor=user.email,action="company.candidate_review",target=company_id,
                detail={"catalog_sha256":body.catalog_sha256,"activation_allowed":False})
    return {"state":"reviewed_inactive","activation_allowed":False}
