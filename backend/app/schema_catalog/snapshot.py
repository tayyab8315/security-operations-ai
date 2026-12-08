"""Shared catalog identity for structural and permission cache construction."""
import json

from app.company.tenant import resolve_tenant
from app.company.registry import get_company_profile, resolve_path
from app.core.config import get_settings


def active_catalog_snapshot():
    settings = get_settings()
    profile = get_company_profile()
    tenant = resolve_tenant(settings, profile)
    path = settings.catalog_file.resolve()
    if path != resolve_path(profile.catalog_path).resolve():
        raise ValueError("Catalog path differs from approved company profile")
    raw = path.read_bytes()
    if json.loads(raw).get("database") != settings.business_db_name:
        raise ValueError("Catalog database differs from approved deployment")
    if profile.runtime == "generic_pilot":
        import hashlib
        if hashlib.sha256(raw).hexdigest() != profile.pilot_binding["catalog_sha256"]:
            raise ValueError("Reviewed pilot catalog changed")
    return tenant, raw, profile.model_dump_json()
