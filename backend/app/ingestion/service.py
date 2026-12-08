"""Document ingestion service (Phase 4).

Used by both the HTTP upload endpoint and the bulk-ingestion script, so
both paths share validation, dedup, parsing, OCR, chunking and indexing.

Flow: validate -> sha256 dedup (per owner) -> store file under
storage/documents/<doc_id>/ -> parse (OCR for scanned PDFs, cached under
<doc_id>/ocr_text/) -> chunk -> persist chunk metadata -> embed + index in
Qdrant with permission payload. A text-less PDF with OCR unavailable is
stored with status 'needs_ocr' and NO fabricated text.
"""
from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, PermissionDeniedError
from app.company.storage_scope import deployment_id, record_scope, record_allowed
from app.database.models import Document, DocumentChunk
from app.ingestion import ocr as ocr_mod
from app.ingestion.chunking import chunk_blocks
from app.ingestion.parsers import NeedsOCR, ParseError, parse_document
from app.monitoring.audit import write_audit
from app.rag import store as rag_store

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".html", ".htm", ".xlsx", ".csv"}
ALL_ROLES = ["admin", "dispatcher", "guard", "client"]


class UploadValidationError(AppError):
    status_code = 400
    code = "upload_validation"


def _validate(filename: str, data: bytes) -> str:
    settings = get_settings()
    if (not filename or len(filename)>240 or filename in ('.','..') or
            any(c in filename for c in ('/', '\\', ':')) or
            any(ord(c)<32 for c in filename) or filename.rstrip(' .')!=filename):
        raise UploadValidationError("Invalid upload filename")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadValidationError(f"File type not allowed: {ext or filename}")
    if len(data) == 0:
        raise UploadValidationError("Empty file")
    if len(data) > settings.document_max_size_mb * 1024 * 1024:
        raise UploadValidationError(
            f"File exceeds {settings.document_max_size_mb} MB limit"
        )
    return ext


def ingest_document(
    db: Session,
    *,
    owner_id: int,
    owner_email: str,
    filename: str,
    data: bytes,
    title: str | None = None,
    allowed_roles: list[str] | None = None,
) -> Document:
    settings = get_settings()
    ext = _validate(filename, data)
    sha = hashlib.sha256(data).hexdigest()
    roles = list(ALL_ROLES) if allowed_roles is None else list(dict.fromkeys(allowed_roles))
    if not set(roles).issubset(ALL_ROLES):
        raise UploadValidationError("Invalid document audience")

    existing = (
        db.query(Document)
        .filter(Document.owner_id == owner_id, Document.sha256 == sha, record_scope(Document))
        .one_or_none()
    )
    if existing is not None:
        return existing

    mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    doc = Document(
        owner_id=owner_id,
        deployment_id=deployment_id(),
        title=title or Path(filename).stem.replace("_", " "),
        filename=filename,
        mime=mime,
        size=len(data),
        sha256=sha,
        version=1,
        allowed_roles=roles,
        status="processing",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    doc_dir = settings.document_storage_root / str(doc.id)
    stored_path = doc_dir / filename
    try:
        doc_dir.mkdir(parents=True, exist_ok=True)
        if doc_dir.is_symlink():
            raise OSError("Invalid document directory")
        # Exclusive creation avoids overwriting a pre-existing file.
        # The configured root must be operator-owned.
        with stored_path.open('xb') as handle:
            handle.write(data)
    except OSError:
        doc.status = "failed"
        db.commit()
        raise UploadValidationError("Document storage failed") from None

    ocr_engine: str | None = None
    try:
        blocks = parse_document(data, filename)
    except NeedsOCR:
        blocks = _ocr_blocks(doc_dir, stored_path, doc)
        if blocks is None:
            doc.status = "needs_ocr"
            db.commit()
            write_audit(db, actor=owner_email, action="document.upload_needs_ocr",
                        target=f"document:{doc.id}", detail={"filename": filename})
            return doc
        ocr_engine = "tesseract(pdftoppm-300dpi)"
    except ParseError as exc:
        doc.status = "failed"
        db.commit()
        raise UploadValidationError(f"Could not parse document: {exc}") from exc

    chunks = chunk_blocks(
        blocks,
        target_chars=settings.chunk_target_chars,
        overlap_chars=settings.chunk_overlap_chars,
    )
    if not chunks:
        doc.status = "failed"
        db.commit()
        raise UploadValidationError("Document produced no chunks")

    for chunk in chunks:
        row = DocumentChunk(
            document_id=doc.id,
            chunk_index=chunk["chunk_index"],
            section=(chunk.get("section") or "")[:500],
            page=chunk.get("page"),
            char_count=len(chunk["text"]),
        )
        db.add(row)
        db.flush()
        chunk["db_id"] = row.id

    try:
        client = rag_store.get_client()
        rag_store.index_chunks(
            client,
            document={"id": doc.id, "title": doc.title, "owner_id": owner_id,
                      "allowed_roles": roles, "deployment_id": doc.deployment_id},
            chunks=chunks,
        )
    except Exception:
        # A partially indexed document is never retrievable: the app DB
        # status is authoritative, even if vector cleanup is unavailable.
        db.rollback()
        doc.status = "failed"
        db.commit()
        raise UploadValidationError("Document indexing failed") from None
    for chunk in chunks:
        row = db.query(DocumentChunk).filter(DocumentChunk.id == chunk["db_id"]).one()
        row.point_id = chunk.get("point_id")

    doc.status = "indexed"
    doc.chunk_count = len(chunks)
    doc.ocr_engine = ocr_engine
    db.commit()
    db.refresh(doc)
    write_audit(db, actor=owner_email, action="document.upload",
                target=f"document:{doc.id}",
                detail={"filename": filename, "chunks": len(chunks), "ocr": ocr_engine})
    return doc


def _ocr_blocks(doc_dir: Path, stored_path: Path, doc: Document) -> list[dict] | None:
    """OCR a scanned PDF. Per-page text is cached under
    storage/ocr_cache/<sha256>/ (keyed by content hash, so the cache
    survives document re-ingestion and app-DB rebuilds)."""
    settings = get_settings()
    from app.company.registry import get_company_profile
    cache_root = settings.document_storage_root if get_company_profile().runtime == "generic_pilot" else settings.document_storage_root.parent
    cache_dir = cache_root / "ocr_cache" / deployment_id() / doc.sha256
    if not ocr_mod.ocr_available():
        return None
    try:
        return ocr_mod.ocr_pdf_pages(stored_path, doc_dir / "ocr_work", cache_dir=cache_dir)
    except ocr_mod.OCRUnavailable:
        return None


def delete_document(db: Session, *, doc: Document, actor_email: str) -> None:
    if not record_allowed(doc.deployment_id):
        raise PermissionDeniedError("Document belongs to a different deployment")
    settings = get_settings()
    client = rag_store.get_client()
    rag_store.delete_document_points(client, doc.id)
    db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()
    db.delete(doc)
    db.commit()
    doc_dir = settings.document_storage_root / str(doc.id)
    if doc_dir.exists():
        import shutil

        shutil.rmtree(doc_dir)
    write_audit(db, actor=actor_email, action="document.delete",
                target=f"document:{doc.id}", detail={"filename": doc.filename})
