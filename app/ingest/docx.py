"""StudyLens DOCX ingestion."""

from __future__ import annotations

from pathlib import Path

from docx import Document

from app.core.models import SourceDocument


def load_docx(path: Path, source_type: str = "pre_reading") -> SourceDocument:
    document = Document(path)
    sections: list[str] = []

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            sections.append(text)

    for table_number, table in enumerate(document.tables, start=1):
        rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows]
        if rows:
            sections.append(f"--- Table {table_number} ---\n" + "\n".join(rows))

    return SourceDocument(
        path=path,
        source_type=source_type,
        content="\n\n".join(sections),
        title=path.stem,
    )
