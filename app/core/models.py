"""
StudyLens core data models.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class ProcessingMode(str, Enum):
    """Whether StudyLens is creating a brand-new note or revising one."""

    CREATE = "create"
    UPDATE = "update"


@dataclass
class WeekInfo:
    """Which week/unit a batch of material belongs to."""

    unit_code: str = ""
    week_number: int | None = None
    week_title: str = ""

    def has_week(self) -> bool:
        return self.week_number is not None

    def filename_prefix(self) -> str:
        if self.week_number is None:
            return ""
        return f"Week {self.week_number:02d} - "


@dataclass
class SourceDocument:
    """A single piece of lecture material."""

    path: Path
    source_type: str
    content: str
    title: str = ""
    metadata: dict = field(default_factory=dict)

    def display_name(self) -> str:
        return self.title or self.path.stem


@dataclass
class LectureMaterial:
    """All material belonging to one lecture/week."""

    sources: list[SourceDocument] = field(default_factory=list)
    existing_note_markdown: str = ""
    prior_concepts: dict[str, "ConceptEntry"] = field(default_factory=dict)

    def add(self, source: SourceDocument) -> None:
        self.sources.append(source)

    def is_empty(self) -> bool:
        return not self.sources

    def combined_text(self) -> str:
        """
        Combine sources into a clearly labelled representation so the
        model knows what came from the lecture versus slides, etc.
        """

        sections: list[str] = []

        if self.existing_note_markdown.strip():
            sections.append(
                "\n".join(
                    [
                        "=" * 80,
                        "EXISTING NOTE (DRAFT — REVIEW AND IMPROVE, DO NOT ASSUME CORRECT)",
                        "=" * 80,
                        self.existing_note_markdown.strip(),
                    ]
                )
            )

        for index, source in enumerate(self.sources, start=1):
            sections.append(
                "\n".join(
                    [
                        "=" * 80,
                        f"SOURCE {index}",
                        f"TYPE: {source.source_type}",
                        f"NAME: {source.display_name()}",
                        "=" * 80,
                        source.content,
                    ]
                )
            )

        if self.prior_concepts:
            concept_names = sorted(self.prior_concepts.keys())
            sections.append(
                "\n".join(
                    [
                        "=" * 80,
                        "CONCEPTS ALREADY DEFINED IN EARLIER WEEKS (context only — "
                        "do not redefine these from scratch, you may reference them)",
                        "=" * 80,
                        ", ".join(concept_names),
                    ]
                )
            )

        return "\n\n".join(sections)


@dataclass
class ConceptEntry:
    """A single concept discovered in a generated note, for cross-linking."""

    name: str
    week_number: int | None
    note_filename: str
    unit_code: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "week_number": self.week_number,
            "note_filename": self.note_filename,
            "unit_code": self.unit_code,
        }

    @staticmethod
    def from_dict(data: dict) -> "ConceptEntry":
        return ConceptEntry(
            name=data.get("name", ""),
            week_number=data.get("week_number"),
            note_filename=data.get("note_filename", ""),
            unit_code=data.get("unit_code", ""),
        )
