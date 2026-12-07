"""Trusted operator review, publication and rollback of table descriptions."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

from app.database.session import get_session_factory
from app.schema_catalog.service import load_catalog
from app.semantic_layer.table_registry import ReviewInput, current_binding, digest, latest, publish, rollback


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status")
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--proposal", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)
    review = sub.add_parser("publish")
    review.add_argument("--proposal", type=Path, required=True)
    review.add_argument("--review", type=Path, required=True)
    review.add_argument("--actor", required=True)
    revert = sub.add_parser("rollback")
    revert.add_argument("--revision", type=int, required=True)
    revert.add_argument("--expected-revision", type=int, required=True)
    revert.add_argument("--actor", required=True)
    args = parser.parse_args()
    try:
        expected, visible = current_binding(load_catalog())
        with get_session_factory()() as session:
            row = latest(session, expected["company_id"])
            version = row.revision if row else 0
            if args.action == "status":
                print(json.dumps({**expected, "latest_revision": version,
                    "binding_current": bool(row and all(getattr(row, k) == v for k, v in expected.items()))}))
                return
            if args.action == "prepare":
                from app.onboarding.semantic_discovery import write_private
                draft = json.loads(args.proposal.read_text(encoding="utf-8"))
                if draft.get("state") != "unconfirmed" or any(draft.get(k) != expected[k] for k in ("company_id", "profile_version", "schema_digest", "scope_digest")):
                    raise ValueError("Stale proposal")
                write_private(args.output, {k: expected[k] for k in ("company_id", "profile_version", "schema_digest", "scope_digest")} | {
                    "proposal_digest": digest(draft), "expected_revision": version, "confirmed": False,
                    "tables": {name: item["proposal"] for name, item in draft["tables"].items()
                               if item["state"] == "pending_review"}})
                print("Unconfirmed review template created. Edit and explicitly confirm before publishing.")
                return
            if args.action == "publish":
                draft = json.loads(args.proposal.read_text(encoding="utf-8"))
                body = ReviewInput.model_validate_json(args.review.read_text(encoding="utf-8"))
                row = publish(session, body, draft, expected, visible, actor=args.actor)
            else:
                row = rollback(session, expected, visible, revision=args.revision,
                               expected_revision=args.expected_revision, actor=args.actor)
            version = row.revision
            session.commit()
            print("Published descriptive metadata revision:", version)
    except Exception as exc:
        print("Semantic review failed:", type(exc).__name__)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
