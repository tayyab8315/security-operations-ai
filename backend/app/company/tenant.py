"""Server-owned tenant identity for the existing single-deployment runtime.

This is a foundation for tenant resolution, not dynamic company selection.
The trusted operator configuration and approved profile select resources.
No client header, email domain, prompt or JWT claim selects a database.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class TenantContext:
    company_id: str
    deployment_id: str
    profile_version: int

    def claims(self):
        return {"company_id": self.company_id, "deployment_id": self.deployment_id}


def resolve_tenant(settings=None, profile=None):
    from app.core.config import get_settings
    from app.company.registry import get_company_profile
    settings = settings if settings is not None else get_settings()
    profile = profile if profile is not None else get_company_profile()
    if profile.state != "approved":
        raise ValueError("Tenant requires an approved company profile")
    if profile.runtime == "generic_pilot":
        deployment = profile.pilot_binding["deployment_id"]
    elif profile.runtime == "security_v1":
        # Explicit operator identity preferred. Otherwise bind legacy
        # deployments to their configured resource namespaces. Do not
        # hash passwords, keys or credential-bearing service URLs.
        deployment = settings.company_deployment_id
        if not deployment:
            material = [profile.id, settings.business_db_host, settings.business_db_port,
                        settings.business_db_name, settings.app_db_host,
                        settings.app_db_port, settings.app_db_name,
                        settings.qdrant_documents_collection]
            deployment = hashlib.sha256(json.dumps(material, separators=(",", ":")).encode()).hexdigest()[:32]
    else:
        raise ValueError("Unsupported tenant runtime")
    return TenantContext(profile.id, deployment, profile.version)


def validate_token_tenant(payload, tenant, *, allow_legacy=False):
    from app.core.errors import AuthError
    if allow_legacy and "company_id" not in payload and "deployment_id" not in payload:
        return
    if any(payload.get(key) != value for key, value in tenant.claims().items()):
        raise AuthError("Token belongs to a different deployment")
