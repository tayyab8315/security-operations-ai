"""Startup configuration binding for the approved single-company runtime.

This is a configuration check, not proof of the physical server's identity.
The schema drift gate and separate database privileges remain necessary.
"""
from __future__ import annotations
import json
from app.company.registry import resolve_path


def validate_deployment_binding(settings, profile):
    approved = resolve_path(profile.catalog_path).resolve()
    configured = settings.catalog_file.resolve()
    if approved != configured:
        raise ValueError("Configured catalog differs from approved company profile")
    catalog = json.loads(approved.read_text(encoding="utf-8"))
    if catalog.get("database") != settings.business_db_name:
        raise ValueError("Configured business database name differs from approved catalog")
