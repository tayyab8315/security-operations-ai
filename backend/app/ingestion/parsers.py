"""Document parsers (Phase 4).

Each parser returns a list of blocks: {"text", "section", "page"}.
Supported: PDF (pypdf; OCR fallback handled in app.ingestion.ocr when a PDF
yields ~no text), DOCX (python-docx, Heading styles), TXT/MD (heading lines),
HTML (stdlib html.parser, h1-h3), XLSX/CSV (rendered as per-sheet text tables).

Docling is NOT used: it pulls a multi-GB torch stack that does not fit this
VM's resources; the lighter parsers above cover the required formats.
Scanned documents are never given fake text: a text-less PDF raises
NeedsOCR so the caller can run the OCR pipeline or mark the document
'needs_ocr' when OCR is unavailable.
"""
from __future__ import annotations

import csv
import io
import re
from html.parser import HTMLParser

MAX_BLOCK_CHARS = 20000


class ParseError(Exception):
    pass


class NeedsOCR(ParseError):
    """PDF contained no extractable text (scanned images)."""


_HEADING_NUM = re.compile(r"^\d+(\.\d+)*\.?\s+\S.{0,78}$")


def _looks_like_heading(line: str, next_line: str = "") -> bool:
    line = line.strip()
    if not line or len(line) > 80:
        return False
    if line.endswith((".", ",", ";", ":")):
        return False
    letters = [c for c in line if c.isalpha()]
    if letters and sum(1 for c in letters if c.isupper()) / len(letters) > 0.7 and len(line) > 3:
        return True
    if _HEADING_NUM.match(line) and not line.endswith("."):
        return True
    # Title-Case short line followed by a much longer body line (typical of
    # PDF-extracted section headings, e.g. fpdf/reportlab output).
    words = line.split()
    if 1 <= len(words) <= 7 and len(line) <= 60:
        cap = sum(1 for w in words if w[:1].isupper() or w.isupper())
        if cap / len(words) >= 0.6 and len(next_line.strip()) > len(line) * 1.5:
            return True
    return False


def _lines_to_blocks(text: str, page: int | None, section: str = "") -> list[dict]:
    blocks: list[dict] = []
    current_section = section
    buf: list[str] = []
    def flush():
        if buf:
            blocks.append({"text": "\n".join(buf).strip()[:MAX_BLOCK_CHARS],
                           "section": current_section, "page": page})
            buf.clear()
    raw_lines = text.splitlines()
    for idx, raw in enumerate(raw_lines):
        line = raw.strip()
        next_line = raw_lines[idx + 1] if idx + 1 < len(raw_lines) else ""
        if _looks_like_heading(line, next_line):
            flush()
            current_section = line
            buf.append(line)
        elif line:
            buf.append(line)
        else:
            flush()
    flush()
    return [b for b in blocks if b["text"]]


def parse_pdf(data: bytes) -> list[dict]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    blocks: list[dict] = []
    total_chars = 0
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        total_chars += len(text.strip())
        blocks.extend(_lines_to_blocks(text, page=i))
    if total_chars < 40:
        raise NeedsOCR("PDF has no extractable text layer (scanned document)")
    return blocks


def parse_docx(data: bytes) -> list[dict]:
    import docx

    doc = docx.Document(io.BytesIO(data))
    blocks: list[dict] = []
    section = ""
    buf: list[str] = []
    def flush():
        if buf:
            blocks.append({"text": "\n".join(buf).strip()[:MAX_BLOCK_CHARS],
                           "section": section, "page": None})
            buf.clear()
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            flush()
            continue
        if para.style and para.style.name and para.style.name.lower().startswith("heading"):
            flush()
            section = text
            buf.append(text)
        else:
            buf.append(text)
    flush()
    # Tables: append as text blocks under the current section.
    for table in doc.tables:
        rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows]
        if rows:
            blocks.append({"text": "\n".join(rows)[:MAX_BLOCK_CHARS],
                           "section": section, "page": None})
    if not blocks:
        raise ParseError("DOCX contained no text")
    return blocks


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[dict] = []
        self._section = ""
        self._buf: list[str] = []
        self._heading: str | None = None

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3"):
            self._flush()
            self._heading = tag
        elif tag in ("p", "li", "tr"):
            self._buf.append("\n")

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3") and self._heading:
            self._heading = None

    def handle_data(self, data):
        text = data.strip()
        if not text:
            return
        if self._heading:
            self._section = text
            self._buf.append(text)
        else:
            self._buf.append(text)

    def _flush(self):
        text = " ".join(" ".join(self._buf).split())
        if text:
            self.blocks.append({"text": text[:MAX_BLOCK_CHARS],
                                "section": self._section, "page": None})
        self._buf = []

    def close(self):
        super().close()
        self._flush()


def parse_html(data: bytes) -> list[dict]:
    parser = _HTMLText()
    parser.feed(data.decode("utf-8", errors="replace"))
    parser.close()
    if not parser.blocks:
        raise ParseError("HTML contained no text")
    return parser.blocks


def parse_text(data: bytes) -> list[dict]:
    text = data.decode("utf-8", errors="replace")
    blocks: list[dict] = []
    section = ""
    buf: list[str] = []
    def flush():
        if buf:
            blocks.append({"text": "\n".join(buf).strip()[:MAX_BLOCK_CHARS],
                           "section": section, "page": None})
            buf.clear()
    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("#"):
            flush()
            section = stripped.lstrip("#").strip()
            buf.append(section)
        elif stripped:
            buf.append(stripped)
        else:
            flush()
    flush()
    if not blocks:
        raise ParseError("Text document contained no text")
    return blocks


def parse_spreadsheet_text(data: bytes, filename: str) -> list[dict]:
    """Render spreadsheet sheets as text blocks (for document indexing)."""
    blocks: list[dict] = []
    if filename.lower().endswith(".csv"):
        rows = list(csv.reader(io.StringIO(data.decode("utf-8", errors="replace"))))
        lines = [" | ".join(str(c) for c in row) for row in rows if row]
        if lines:
            blocks.append({"text": "\n".join(lines)[:MAX_BLOCK_CHARS],
                           "section": "Sheet 1", "page": None})
    else:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        for ws in wb.worksheets:
            lines = []
            for row in ws.iter_rows(values_only=True):
                if row and any(c is not None for c in row):
                    lines.append(" | ".join("" if c is None else str(c) for c in row))
            if lines:
                blocks.append({"text": "\n".join(lines)[:MAX_BLOCK_CHARS],
                               "section": f"Sheet: {ws.title}", "page": None})
    if not blocks:
        raise ParseError("Spreadsheet contained no rows")
    return blocks


PARSERS = {
    ".pdf": parse_pdf,
    ".docx": parse_docx,
    ".txt": parse_text,
    ".md": parse_text,
    ".html": parse_html,
    ".htm": parse_html,
}


def parse_document(data: bytes, filename: str) -> list[dict]:
    lower = filename.lower()
    if lower.endswith((".xlsx", ".csv")):
        return parse_spreadsheet_text(data, filename)
    for ext, fn in PARSERS.items():
        if lower.endswith(ext):
            return fn(data)
    raise ParseError(f"Unsupported file type: {filename}")
