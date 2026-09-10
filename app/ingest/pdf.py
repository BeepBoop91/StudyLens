"""StudyLens PDF ingestion."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from app.core.models import SourceDocument


def load_pdf(path: Path, source_type: str = "slides") -> SourceDocument:
    """Extract text from every page of a PDF."""

    document = pymupdf.open(path)
    pages: list[str] = []
    empty_pages = 0

    try:
        for page_number, page in enumerate(document, start=1):
            text = page.get_text("text").strip()
            if not text:
                text = "[No extractable text on this page.]"
                empty_pages += 1
            pages.append(f"--- Page {page_number} ---\n{text}")
    finally:
        document.close()

    return SourceDocument(
        path=path,
        source_type=source_type,
        content="\n\n".join(pages),
        title=path.stem,
        metadata={
            "page_count": len(pages),
            "empty_text_pages": empty_pages,
        },
    )
