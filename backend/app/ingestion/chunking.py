"""Structure-aware chunking (Phase 4).

Blocks from the parsers already carry (section, page). Chunks accumulate
block text up to ~target chars, never crossing a section/page boundary, and
long blocks are split with a fixed character overlap. Each chunk keeps its
section as parent context.
"""
from __future__ import annotations


def chunk_blocks(blocks: list[dict], target_chars: int = 800, overlap_chars: int = 100) -> list[dict]:
    chunks: list[dict] = []

    def emit(text: str, section: str, page: int | None) -> None:
        text = text.strip()
        if text:
            chunks.append({
                "text": text,
                "section": section or "",
                "page": page,
                "chunk_index": len(chunks),
            })

    for block in blocks:
        section, page, text = block.get("section", ""), block.get("page"), block.get("text", "")
        if len(text) <= target_chars:
            emit(text, section, page)
            continue
        # Split long block on paragraph/sentence boundaries where possible.
        start = 0
        while start < len(text):
            end = min(len(text), start + target_chars)
            if end < len(text):
                cut = max(text.rfind("\n", start, end), text.rfind(". ", start, end))
                if cut > start + target_chars // 2:
                    end = cut + 1
            emit(text[start:end], section, page)
            if end >= len(text):
                break
            start = max(end - overlap_chars, start + 1)
    return chunks
