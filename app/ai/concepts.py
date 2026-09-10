"""
StudyLens concept extraction and cross-week linking.

This is intentionally rule-based, NOT model-generated: wikilinks must
never point to a note or heading that doesn't actually exist. The model
is only ever asked to bold terms it defines; everything from there —
extraction, indexing, and link insertion — is deterministic Python.

A concept is only ever linked to the *note* that first defined it
(never to a specific heading), since StudyLens cannot guarantee a bold
term corresponds to an exact Obsidian heading.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from app.core.config import (
    CONCEPT_SECTION_HEADINGS,
    CONCEPTS_INDEX_DIRNAME,
    CONCEPTS_INDEX_FILENAME,
    MIN_CONCEPT_LENGTH,
)
from app.core.models import ConceptEntry

# **Term** at the start of a bullet/line, optionally followed by a dash/colon.
_BOLD_TERM_RE = re.compile(r"^\s*(?:[-*]\s*)?\*\*(.+?)\*\*", re.MULTILINE)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")

# "Full Name (ABBR)" -> also treat ABBR as an alias for the same concept,
# since lecture notes very commonly switch to the short form afterwards.
_ABBREVIATION_RE = re.compile(r"^(.+?)\s+\(([A-Za-z0-9][A-Za-z0-9\-]{1,10})\)$")


def _expand_aliases(term: str) -> list[str]:
    """Return [term] or [term, abbreviation] when term has a "Name (ABBR)" shape."""

    match = _ABBREVIATION_RE.match(term)
    if not match:
        return [term]

    full_name, abbreviation = match.group(1).strip(), match.group(2).strip()
    if len(abbreviation) < MIN_CONCEPT_LENGTH:
        return [term]

    return [term, abbreviation]


def _iter_sections(markdown: str) -> list[tuple[str, str]]:
    """Split markdown into (heading_text, section_body) chunks."""

    lines = markdown.splitlines()
    sections: list[tuple[str, list[str]]] = []
    current_heading = ""
    current_body: list[str] = []

    for line in lines:
        match = _HEADING_RE.match(line)
        if match:
            if current_body or current_heading:
                sections.append((current_heading, current_body))
            current_heading = match.group(2).strip()
            current_body = []
        else:
            current_body.append(line)

    sections.append((current_heading, current_body))
    return [(heading, "\n".join(body)) for heading, body in sections]


def extract_concepts(markdown: str) -> list[str]:
    """
    Extract concept names from Definitions / Key Concepts sections only.

    Only bolded terms that begin a line or bullet within a recognised
    section are treated as concepts, keeping extraction deterministic
    and free of false positives from incidental bold text elsewhere.
    """

    concepts: list[str] = []
    seen: set[str] = set()

    for heading, body in _iter_sections(markdown):
        if heading.strip().lower() not in CONCEPT_SECTION_HEADINGS:
            continue

        for match in _BOLD_TERM_RE.finditer(body):
            term = match.group(1).strip()
            term = re.sub(r"\s+", " ", term)

            if len(term) < MIN_CONCEPT_LENGTH:
                continue

            for alias in _expand_aliases(term):
                key = alias.casefold()
                if key in seen:
                    continue
                seen.add(key)
                concepts.append(alias)

    return concepts


def _concepts_index_path(unit_folder: Path) -> Path:
    index_dir = unit_folder / CONCEPTS_INDEX_DIRNAME
    return index_dir / CONCEPTS_INDEX_FILENAME


def load_concepts_index(unit_folder: Path) -> dict[str, ConceptEntry]:
    """Load the per-unit concept index, keyed by case-folded concept name."""

    path = _concepts_index_path(unit_folder)
    if not path.exists():
        return {}

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}

    index: dict[str, ConceptEntry] = {}
    for key, data in raw.items():
        try:
            index[key] = ConceptEntry.from_dict(data)
        except (TypeError, KeyError):
            continue

    return index


def save_concepts_index(unit_folder: Path, index: dict[str, ConceptEntry]) -> None:
    """Persist the per-unit concept index atomically."""

    path = _concepts_index_path(unit_folder)
    path.parent.mkdir(parents=True, exist_ok=True)

    serialisable = {key: entry.to_dict() for key, entry in index.items()}

    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(serialisable, indent=2), encoding="utf-8")
    tmp_path.replace(path)


def update_concepts_index(
    unit_folder: Path,
    unit_code: str,
    week_number: int | None,
    note_filename: str,
    new_concepts: list[str],
) -> dict[str, ConceptEntry]:
    """
    Register any genuinely new concepts from this note into the index.

    The first week to define a concept "owns" it — later weeks link back
    to that note rather than overwriting the entry, so the index reflects
    where a concept was actually taught.
    """

    index = load_concepts_index(unit_folder)

    for term in new_concepts:
        key = term.casefold()
        if key in index:
            continue

        index[key] = ConceptEntry(
            name=term,
            week_number=week_number,
            note_filename=note_filename,
            unit_code=unit_code,
        )

    save_concepts_index(unit_folder, index)
    return index


# Skip linking inside headings, existing links, inline code, and math.
_SKIP_LINE_RE = re.compile(r"^\s*#")
_EXISTING_LINK_RE = re.compile(r"\[\[.*?\]\]|\[.*?\]\(.*?\)")
_CODE_OR_MATH_RE = re.compile(r"`[^`]*`|\$\$.*?\$\$|\$[^$]*\$", re.DOTALL)


def _protected_spans(line: str) -> list[tuple[int, int]]:
    spans = []
    for pattern in (_EXISTING_LINK_RE, _CODE_OR_MATH_RE):
        spans.extend(m.span() for m in pattern.finditer(line))
    return spans


def _in_protected_span(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in spans)


def inject_wikilinks(
    markdown: str,
    prior_concepts: dict[str, ConceptEntry],
    current_note_stem: str,
) -> tuple[str, list[str]]:
    """
    Insert [[Note Name|Term]] wikilinks for the first mention of each
    concept already defined in an earlier week. Never links a term to
    the note currently being written (that would be self-referential),
    and never links inside headings, existing links, code, or math.
    """

    if not prior_concepts:
        return markdown, []

    # Longest terms first so multi-word concepts aren't shadowed by a
    # shorter concept name that happens to be a substring.
    ordered_terms = sorted(prior_concepts.values(), key=lambda e: -len(e.name))

    linked: list[str] = []
    already_linked_keys: set[str] = set()

    lines = markdown.splitlines()

    for term_entry in ordered_terms:
        if term_entry.note_filename.rstrip(".md") == current_note_stem:
            continue

        key = term_entry.name.casefold()
        if key in already_linked_keys:
            continue

        pattern = re.compile(
            r"(?<![\w\[])" + re.escape(term_entry.name) + r"(?![\w\]])",
            re.IGNORECASE,
        )

        for i, line in enumerate(lines):
            if _SKIP_LINE_RE.match(line):
                continue

            protected = _protected_spans(line)
            match = pattern.search(line)

            found = None
            while match:
                if not _in_protected_span(match.start(), protected):
                    found = match
                    break
                match = pattern.search(line, match.end())

            if not found:
                continue

            matched_text = found.group(0)
            note_display = term_entry.note_filename[:-3] if term_entry.note_filename.endswith(".md") else term_entry.note_filename
            replacement = f"[[{note_display}|{matched_text}]]"

            lines[i] = line[: found.start()] + replacement + line[found.end() :]
            linked.append(term_entry.name)
            already_linked_keys.add(key)
            break  # only the first mention across the whole document

    return "\n".join(lines), linked
