"""
StudyLens Obsidian integration.

Writes generated Markdown directly into the selected vault.

- CREATE mode never clobbers an existing file (adds "(2)", "(3)", ...).
- UPDATE mode overwrites the specified note in place, atomically, and
  keeps a ".bak" safety copy so a bad generation never destroys the
  previous version.
- Filenames are week-prefixed ("Week 03 - Title.md") when a week number
  is supplied, so files sort naturally in the Obsidian file explorer.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.core.models import WeekInfo


def clean_markdown(markdown: str) -> str:
    """Clean common formatting mistakes from model output."""

    markdown = markdown.strip()

    if markdown.startswith("```markdown"):
        markdown = markdown[len("```markdown") :].strip()
    elif markdown.startswith("```md"):
        markdown = markdown[len("```md") :].strip()
    elif markdown.startswith("```"):
        markdown = markdown[3:].strip()

    if markdown.endswith("```"):
        markdown = markdown[:-3].rstrip()

    # Convert LaTeX \[ \] and \( \) delimiters to Obsidian MathJax $$ / $.
    markdown = re.sub(
        r"\\\[(.*?)\\\]",
        lambda m: "$$\n" + m.group(1).strip() + "\n$$",
        markdown,
        flags=re.DOTALL,
    )
    markdown = re.sub(
        r"\\\((.*?)\\\)",
        lambda m: "$" + m.group(1).strip() + "$",
        markdown,
    )

    return markdown.strip()


def sanitise_filename(name: str) -> str:
    """Create a safe, cross-platform filename."""

    name = name.strip() or "StudyLens Notes"
    name = re.sub(r'[/:\\*?"<>|]', "-", name)
    name = re.sub(r"\s+", " ", name)
    return name[:180].strip()


def find_unit_folder(vault_path: Path, unit_code: str) -> Path | None:
    """Find an existing unit folder, case-insensitively."""

    if not unit_code.strip():
        return None

    target = unit_code.strip().casefold()
    for path in vault_path.iterdir():
        if path.is_dir() and path.name.casefold() == target:
            return path

    return None


def get_output_folder(vault_path: Path, unit_code: str) -> Path:
    """Return (creating if needed) the folder where the note should be saved."""

    vault_path = vault_path.expanduser().resolve()

    if not vault_path.exists():
        raise FileNotFoundError(f"Obsidian vault does not exist: {vault_path}")
    if not vault_path.is_dir():
        raise ValueError(f"Obsidian vault is not a directory: {vault_path}")

    if not unit_code.strip():
        return vault_path

    existing = find_unit_folder(vault_path, unit_code)
    if existing:
        return existing

    new_folder = vault_path / unit_code.strip()
    new_folder.mkdir(parents=True, exist_ok=True)
    return new_folder


def make_unique_path(path: Path) -> Path:
    """Avoid overwriting an existing note (CREATE mode only)."""

    if not path.exists():
        return path

    counter = 2
    while True:
        candidate = path.with_name(f"{path.stem} ({counter}){path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def build_filename(title: str, week_info: WeekInfo | None) -> str:
    """Build a week-prefixed, sanitised filename (without extension logic)."""

    prefix = week_info.filename_prefix() if week_info else ""
    return sanitise_filename(f"{prefix}{title}")


def resolve_note_path(
    vault_path: Path,
    unit_code: str,
    title: str,
    week_info: WeekInfo | None,
    existing_note_path: Path | None,
) -> Path:
    """
    Determine the final note path *before* writing, so callers (e.g. the
    concept linker) know the note's filename stem ahead of time without
    performing the write twice.
    """

    if existing_note_path is not None:
        return existing_note_path.expanduser().resolve()

    folder = get_output_folder(vault_path, unit_code)
    filename = build_filename(title, week_info)
    return make_unique_path(folder / f"{filename}.md")


def _atomic_write(path: Path, content: str) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(content, encoding="utf-8")
    tmp_path.replace(path)


def save_new_note(
    markdown: str,
    vault_path: Path,
    unit_code: str,
    title: str,
    week_info: WeekInfo | None = None,
) -> Path:
    """Save generated Markdown as a brand-new note (never overwrites)."""

    folder = get_output_folder(vault_path, unit_code)
    cleaned = clean_markdown(markdown)
    filename = build_filename(title, week_info)

    output_path = make_unique_path(folder / f"{filename}.md")
    _atomic_write(output_path, cleaned + "\n")
    return output_path


def update_existing_note(markdown: str, existing_note_path: Path) -> Path:
    """
    Overwrite an existing note in place with the revised Markdown.

    A ".bak" copy of the previous version is kept alongside the note so
    a bad generation can always be recovered from manually.
    """

    existing_note_path = existing_note_path.expanduser().resolve()

    if not existing_note_path.exists():
        raise FileNotFoundError(f"Existing note not found: {existing_note_path}")

    cleaned = clean_markdown(markdown)

    backup_path = existing_note_path.with_suffix(existing_note_path.suffix + ".bak")
    backup_path.write_text(existing_note_path.read_text(encoding="utf-8"), encoding="utf-8")

    _atomic_write(existing_note_path, cleaned + "\n")
    return existing_note_path


def write_note(markdown: str, output_path: Path, is_update: bool) -> Path:
    """
    Write already-finalised Markdown to a precomputed path.

    Used by the pipeline once the path has already been resolved (so
    concept-linking can know the filename stem before the write happens).
    Keeps a .bak copy when overwriting an existing note.
    """

    cleaned = clean_markdown(markdown)

    if is_update and output_path.exists():
        backup_path = output_path.with_suffix(output_path.suffix + ".bak")
        backup_path.write_text(output_path.read_text(encoding="utf-8"), encoding="utf-8")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(output_path, cleaned + "\n")
    return output_path


def save_obsidian_notes(
    markdown: str,
    vault_path: Path,
    unit_code: str,
    title: str,
    week_info: WeekInfo | None = None,
    existing_note_path: Path | None = None,
) -> Path:
    """
    Save generated Markdown, dispatching to create vs. update-in-place
    depending on whether an existing note path was supplied.
    """

    if existing_note_path is not None:
        return update_existing_note(markdown, existing_note_path)

    return save_new_note(
        markdown=markdown,
        vault_path=vault_path,
        unit_code=unit_code,
        title=title,
        week_info=week_info,
    )
