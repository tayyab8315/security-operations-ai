"""Pure local pilot binding checks, before importing business runtime modules.

Hashes detect stale reviewed artifacts. They are NOT signatures or proof
of physical isolation; deployment files and environment are trusted input.
"""
from __future__ import annotations
import hashlib
import re
from urllib.parse import urlsplit
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field


class PilotBinding(BaseModel):
    model_config=ConfigDict(extra="forbid")
    deployment_id: str=Field(pattern=r"^[0-9a-f]{32}$")
    catalog_sha256: str=Field(pattern=r"^[0-9a-f]{64}$")
    benchmark_sha256: str=Field(pattern=r"^[0-9a-f]{64}$")
    business_db_name: str
    business_db_user: str
    app_db_name: str
    app_db_user: str
    redis_url: str
    qdrant_url: str
    qdrant_collection: str
    document_storage_dir: str


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_pilot_configuration(settings,profile):
    from app.company.registry import resolve_path
    b=PilotBinding.model_validate(profile.pilot_binding)
    for name in ("business_db_name","business_db_user","app_db_name","app_db_user","qdrant_collection"):
        value=getattr(b,name)
        if not value.startswith(profile.id+"_") or not re.fullmatch(r"[a-z][a-z0-9_]{1,62}",value):
            raise ValueError("Invalid pilot resource namespace")
    for name in ("business_db_name","business_db_user","app_db_name","app_db_user","redis_url","qdrant_url"):
        if getattr(settings,name)!=getattr(b,name):
            raise ValueError("Pilot deployment configuration mismatch: "+name)
    for url, schemes in ((b.redis_url,{"redis","rediss"}),(b.qdrant_url,{"http","https"})):
        parsed=urlsplit(url)
        if parsed.scheme not in schemes or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Pilot service endpoint must be credential-free and dedicated")
    if settings.qdrant_documents_collection!=b.qdrant_collection:
        raise ValueError("Pilot vector collection mismatch")
    path=Path(b.document_storage_dir)
    if not path.is_absolute() or path.name!=profile.id or settings.document_storage_root.resolve()!=path.resolve():
        raise ValueError("Pilot document directory mismatch")
    catalog=resolve_path(profile.catalog_path)
    if catalog.resolve()!=settings.catalog_file.resolve() or sha(catalog)!=b.catalog_sha256:
        raise ValueError("Pilot catalog changed")
    if sha(resolve_path(profile.benchmark_path))!=b.benchmark_sha256:
        raise ValueError("Pilot benchmark changed")
    if not settings.business_db_password or not settings.app_db_password or len(settings.jwt_secret)<32:
        raise ValueError("Pilot secrets missing or too short")
    if settings.jwt_algorithm!="HS256" or not settings.sql_semantic_review_enabled or not settings.sql_semantic_requirements_enabled:
        raise ValueError("Required pilot security or verification configuration missing")
    if settings.company_onboarding_ui_enabled:
        raise ValueError("Candidate review UI must be disabled in pilot")
    return b
