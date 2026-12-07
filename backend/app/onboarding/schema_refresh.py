"""Create an inactive live schema-change draft for operator review."""
from __future__ import annotations
import json

from app.company.registry import get_company_profile
from app.core.config import PROJECT_ROOT, get_settings
from app.onboarding.semantic_discovery import write_private
from app.schema_catalog.change_tracking import discover_live_candidate, schema_diff, revision_id


def main():
    try:
        settings = get_settings()
        profile = get_company_profile()
        previous = json.loads(settings.catalog_file.read_text(encoding="utf-8"))
        candidate = discover_live_candidate()
        report = schema_diff(previous, candidate)
        report.update(company_id=profile.id, profile_version=profile.version)
        if report["state"] == "unchanged":
            print("No modeled schema changes detected.")
            return
        folder = PROJECT_ROOT / "storage/private/schema_refresh" / profile.id
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = folder / (revision_id(report) + ".json")
        write_private(target, {"report": report, "candidate_catalog": candidate})
        print("Private inactive schema draft:", target)
        print("Review required; no permissions or runtime catalog changed.")
    except Exception as exc:
        print("Schema refresh failed:", type(exc).__name__)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
