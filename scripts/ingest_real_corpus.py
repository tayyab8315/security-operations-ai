"""Bulk-ingest the owner's real company PDFs through the SAME service
layer the upload API uses (app.ingestion.service.ingest_document).

Usage:  ../.venv/bin/python scripts/ingest_real_corpus.py [dir]
Default dir: ~/workspace/user/files (the owner's uploads). Only *.pdf files
whose names are listed in CORPUS below are ingested — requirements/spec
files in the same folder are skipped.

Documents are company-internal: files + OCR text live only in the
gitignored storage/ area. This script prints metadata only (no content).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.database.models import Role, UserApp  # noqa: E402
from app.database.session import get_session_factory  # noqa: E402
from app.ingestion.service import ALL_ROLES, ingest_document  # noqa: E402

CORPUS = [
    "1591184241_Gratuity_Policy.pdf",
    "1599134538_21__Mobile_Phone_Policy___Procedure__Rev_2.pdf",
    "1668139865_Hiring_Authority_Matrix_US_Group_1_26hu.pdf",
    "1668140065_Retirement_Policy_US_Group_2_o9ic.pdf",
    "1668143225_Salary_Disbursement_Policy_and_Guideline_US_Group_3_5iq2.pdf",
    "1670647406_INWARD_OUT_WARD_GATE_PASSES_POLICY.pdf",
    "1671797346_Capability_Building_Policy_-_US_Group.pdf",
    "1672826816_Employee_Separation_and_Final_Settlment_Policy.pdf",
]


def clean_title(filename: str) -> str:
    name = re.sub(r"^\d+_", "", Path(filename).stem)
    name = re.sub(r"_[a-z0-9]{4}$", "", name)
    return name.replace("_", " ").strip()


def main() -> int:
    source_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "workspace/user/files"
    factory = get_session_factory()
    db = factory()
    try:
        admin = db.query(UserApp).filter(UserApp.role == Role.admin).first()
        if admin is None:
            print("ERROR: no admin user in app DB (run scripts/seed_admin.py first)")
            return 1
        for filename in CORPUS:
            path = source_dir / filename
            if not path.exists():
                print(f"MISSING  {filename}")
                continue
            doc = ingest_document(
                db, owner_id=admin.id, owner_email=admin.email,
                filename=filename, data=path.read_bytes(),
                title=clean_title(filename), allowed_roles=list(ALL_ROLES),
            )
            print(f"doc_id={doc.id} status={doc.status} chunks={doc.chunk_count} "
                  f"ocr={doc.ocr_engine} file={filename}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
