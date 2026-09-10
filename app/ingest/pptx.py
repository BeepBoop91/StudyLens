"""StudyLens PowerPoint ingestion."""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation

from app.core.models import SourceDocument


def load_pptx(path: Path, source_type: str = "slides") -> SourceDocument:
    presentation = Presentation(path)
    slides: list[str] = []

    for slide_number, slide in enumerate(presentation.slides, start=1):
        text_parts: list[str] = []
        for shape in slide.shapes:
            if not hasattr(shape, "text"):
                continue
            text = shape.text.strip()
            if text:
                text_parts.append(text)

        text = "\n".join(text_parts) if text_parts else "[No extractable text on this slide.]"
        slides.append(f"--- Slide {slide_number} ---\n{text}")

    return SourceDocument(
        path=path,
        source_type=source_type,
        content="\n\n".join(slides),
        title=path.stem,
        metadata={"slide_count": len(slides)},
    )
