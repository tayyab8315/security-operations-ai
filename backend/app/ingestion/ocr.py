"""OCR for scanned PDFs (Phase 4).

Pipeline: pdftoppm renders pages at 300 DPI, Tesseract OCRs each page.
(Spec names PaddleOCR; it does not fit this VM's resources — see
docs/phase4_report.md. Tesseract is the working engine here and this module
is the single swap-in point.)

OCR output is cached by the ingestion service under
storage/documents/<doc_id>/ocr_text/ so re-ingestion never repeats OCR.
Mean per-word confidence is returned when Tesseract TSV is available.
"""
from __future__ import annotations

import csv
import io
import shutil
import subprocess
import tempfile
from pathlib import Path


class OCRUnavailable(Exception):
    pass


def ocr_available() -> bool:
    return shutil.which("pdftoppm") is not None and shutil.which("tesseract") is not None


def ocr_pdf_pages(pdf_path: Path, work_dir: Path, cache_dir: Path | None = None) -> list[dict]:
    """OCR every page. Returns blocks: {text, section:'', page, confidence}.

    When cache_dir is given, each page's text is written there as soon as
    it is OCR'd (page-NN.txt / page-NN.conf) and cached pages are skipped —
    an interrupted run resumes instead of restarting.
    """
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
    if not ocr_available():
        raise OCRUnavailable("pdftoppm/tesseract not installed")
    work_dir.mkdir(parents=True, exist_ok=True)
    prefix = work_dir / "page"
    subprocess.run(
        ["pdftoppm", "-r", "300", "-png", str(pdf_path), str(prefix)],
        check=True, capture_output=True, timeout=1200,
    )
    images = sorted(work_dir.glob("page-*.png"))
    if not images:
        raise OCRUnavailable("pdftoppm produced no page images")
    blocks: list[dict] = []
    for i, img in enumerate(images, start=1):
        if cache_dir is not None:
            cached_text = cache_dir / f"page-{i:02d}.txt"
            if cached_text.exists():
                conf_file = cache_dir / f"page-{i:02d}.conf"
                blocks.append({
                    "text": cached_text.read_text(encoding="utf-8"),
                    "section": "", "page": i,
                    "confidence": float(conf_file.read_text()) if conf_file.exists() else None,
                })
                img.unlink(missing_ok=True)
                continue
        proc = subprocess.run(
            ["tesseract", str(img), "stdout", "--psm", "1", "tsv"],
            capture_output=True, timeout=600,
        )
        if proc.returncode != 0:
            raise OCRUnavailable(f"tesseract failed on page {i}: {proc.stderr[:200]!r}")
        words: list[str] = []
        confs: list[float] = []
        reader = csv.DictReader(io.StringIO(proc.stdout.decode("utf-8", errors="replace")), delimiter="\t")
        line_words: dict[tuple, list[str]] = {}
        for row in reader:
            text = (row.get("text") or "").strip()
            if not text:
                continue
            key = (row.get("block_num"), row.get("par_num"), row.get("line_num"))
            line_words.setdefault(key, []).append(text)
            try:
                conf = float(row.get("conf", -1))
            except (TypeError, ValueError):
                conf = -1
            if conf >= 0:
                confs.append(conf)
        text = "\n".join(" ".join(w) for w in line_words.values()).strip()
        confidence = round(sum(confs) / len(confs), 1) if confs else None
        blocks.append({
            "text": text,
            "section": "",
            "page": i,
            "confidence": confidence,
        })
        if cache_dir is not None:
            (cache_dir / f"page-{i:02d}.txt").write_text(text, encoding="utf-8")
            if confidence is not None:
                (cache_dir / f"page-{i:02d}.conf").write_text(str(confidence), encoding="utf-8")
        img.unlink(missing_ok=True)
    return blocks
