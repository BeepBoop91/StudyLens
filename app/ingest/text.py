"""StudyLens plain text / Markdown ingestion."""

from __future__ import annotations

from pathlib import Path

from app.core.config import TEXT_EXTENSIONS
from app.core.models import SourceDocument


def is_text_file(path: Path) -> bool:
    return path.suffix.lower() in TEXT_EXTENSIONS


def load_text_file(path: Path, source_type: str) -> SourceDocument:
    content = path.read_text(encoding="utf-8", errors="replace")
    return SourceDocument(
        path=path,
        source_type=source_type,
        content=content,
        title=path.stem,
    )
