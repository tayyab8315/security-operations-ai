"""Operator-only, review-only metadata discovery for the current company.

Run against the active reviewed catalog, not raw customer data. Artifacts stay
in private storage; no permission grants or runtime activation are performed.
"""
from __future__ import annotations

import argparse
import json

from app.core.config import PROJECT_ROOT, get_settings
from app.company.registry import get_company_profile
from app.database.models import Role
from app.schema_catalog.service import load_catalog
from app.schema_catalog.intelligence import structural_inventory, structural_digest, generate_review_draft
from app.onboarding.semantic_discovery import write_private


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--propose", action="store_true", help="Generate unconfirmed table meanings")
    parser.add_argument("--allow-metadata-to-provider", action="store_true")
    parser.add_argument("--previous-catalog", type=str)
    parser.add_argument("--previous-proposal", type=str)
    args = parser.parse_args()
    if bool(args.previous_catalog) != bool(args.previous_proposal) or (args.previous_catalog and not args.propose):
        parser.error("Incremental mode requires --propose and both previous artifacts")
    if args.propose and not args.allow_metadata_to_provider:
        parser.error("Explicit metadata provider authorization required")
    try:
        profile = get_company_profile()
        data = json.loads(get_settings().catalog_file.read_text(encoding="utf-8"))
        inventory = structural_inventory(data)
        digest = structural_digest(inventory)
        output = PROJECT_ROOT / "storage/private/table_intelligence" / profile.id
        output.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = output / f"v{profile.version}.{digest}.{'proposals-v2' if args.propose else 'inventory'}.json"
        if target.exists():
            raise FileExistsError("Existing artifact; preserve reviewed revision")
        if args.propose:
            from app.llm.gateway import OpenRouterGateway
            catalog = load_catalog()
            approved = {name: {c.name for c in catalog.visible_columns(Role.admin, name)}
                        for name in catalog.tables if catalog.role_can_access_table(Role.admin, name)}
            gateway = OpenRouterGateway()
            previous_data = previous_draft = None
            if args.previous_catalog:
                from pathlib import Path
                previous_data = json.loads(Path(args.previous_catalog).read_text(encoding="utf-8"))
                previous_draft = json.loads(Path(args.previous_proposal).read_text(encoding="utf-8"))
                if previous_draft.get("company_id") != profile.id:
                    raise ValueError("Previous proposal belongs to another company")
            payload = generate_review_draft(data, approved_columns=approved,
                previous_data=previous_data, previous_draft=previous_draft,
                call=lambda messages: gateway.chat(task="planning", structured=True, messages=messages, max_tokens=8192))
        else:
            payload = {"state": "structural_inventory", "schema_digest": digest,
                       "table_count": len(inventory), "tables": inventory}
        payload["company_id"] = profile.id
        payload["profile_version"] = profile.version
        write_private(target, payload)
        print("Private metadata artifact:", target)
        print("Tables:", payload["table_count"], "| No runtime changes or permission grants.")
    except Exception as exc:
        print("Table intelligence failed:", type(exc).__name__)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
