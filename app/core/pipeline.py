"""
StudyLens processing pipeline.

    GUI/CLI
      |
   dedupe (audio/video)
      |
   ingestion (text/pdf/pptx/docx/audio/video)
      |
   Faster-Whisper (only if needed, unloaded before Qwen runs)
      |
   Qwen synthesis (week + update aware)
      |
   concept linking (deterministic wikilinks to earlier weeks)
      |
   Obsidian write (atomic; update-in-place or new file)
      |
   concept index update + MOC refresh
"""

from __future__ import annotations

import gc
from pathlib import Path
from typing import Callable

from faster_whisper import WhisperModel

from app.ai.concepts import extract_concepts, inject_wikilinks, load_concepts_index, update_concepts_index
from app.ai.synthesizer import generate_notes
from app.core.config import AUDIO_VIDEO_EXTENSIONS, DEFAULT_WHISPER_MODEL, QWEN_MODEL, WHISPER_COMPUTE_TYPE, WHISPER_DEVICE
from app.core.dedupe import deduplicate_files
from app.core.models import LectureMaterial, ProcessingMode, WeekInfo
from app.ingest.loader import load_files
from app.notes.moc import refresh_moc
from app.notes.obsidian import get_output_folder, resolve_note_path, write_note

StatusCallback = Callable[[str], None]


def _status(callback: StatusCallback | None, message: str) -> None:
    if callback:
        callback(message)
    print(message)


def needs_whisper(files: list[tuple[Path, str]]) -> bool:
    return any(path.suffix.lower() in AUDIO_VIDEO_EXTENSIONS for path, _ in files)


def load_whisper_model(model_size: str = DEFAULT_WHISPER_MODEL) -> WhisperModel:
    """Load Faster-Whisper. CPU/int8 avoids CoreML overhead on Apple Silicon."""

    print(f"\nLoading Faster-Whisper model: {model_size}")
    model = WhisperModel(model_size, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE_TYPE)
    print("Faster-Whisper loaded.")
    return model


def unload_whisper_model(model: WhisperModel | None) -> None:
    """
    Explicitly drop the Whisper model reference before Qwen synthesis.

    Ollama runs as a separate process so this doesn't free memory Ollama
    itself uses, but it does ensure StudyLens isn't holding Whisper's
    ~1-2GB resident alongside everything else during the (often longer)
    synthesis step — worthwhile headroom on a 16GB machine.
    """

    del model
    gc.collect()


def extract_title_from_markdown(markdown: str) -> str:
    """Extract the first H1 heading from generated Markdown."""

    for line in markdown.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def process_material(
    files: list[tuple[Path, str]],
    vault_path: Path,
    unit_code: str,
    week_number: int | None = None,
    week_title: str = "",
    requested_title: str = "",
    mode: ProcessingMode = ProcessingMode.CREATE,
    existing_note_path: Path | None = None,
    whisper_model_size: str = DEFAULT_WHISPER_MODEL,
    qwen_model: str = QWEN_MODEL,
    status_callback: StatusCallback | None = None,
    dedupe_enabled: bool = True,
    link_concepts_enabled: bool = True,
) -> Path:
    """Complete StudyLens workflow for one week/lecture."""

    if not files:
        raise ValueError("No lecture material was selected.")
    if not vault_path:
        raise ValueError("No Obsidian vault was selected.")

    if mode == ProcessingMode.UPDATE and existing_note_path is None:
        raise ValueError("Update mode requires an existing note to update.")

    vault_path = Path(vault_path).expanduser().resolve()
    week_info = WeekInfo(unit_code=unit_code, week_number=week_number, week_title=week_title)

    # ------------------------------------------------------------
    # Dedupe
    # ------------------------------------------------------------

    if dedupe_enabled:
        _status(status_callback, "Checking for duplicate audio/video sources...")
        files, dedupe_warnings = deduplicate_files(files)
        for warning in dedupe_warnings:
            _status(status_callback, str(warning))

    # ------------------------------------------------------------
    # Whisper (only if needed; unloaded before Qwen)
    # ------------------------------------------------------------

    whisper_model = None
    if needs_whisper(files):
        _status(status_callback, "Loading Faster-Whisper...")
        whisper_model = load_whisper_model(whisper_model_size)

    _status(status_callback, "Reading lecture material...")
    material = load_files(files, whisper_model, status_callback)

    if whisper_model is not None:
        unload_whisper_model(whisper_model)
        whisper_model = None

    if material.is_empty():
        raise ValueError("No usable lecture material was extracted.")

    _status(status_callback, f"Loaded {len(material.sources)} source(s).")

    # ------------------------------------------------------------
    # Existing note (update mode) + prior-week concept context
    # ------------------------------------------------------------

    unit_folder = get_output_folder(vault_path, unit_code)
    full_concept_index = load_concepts_index(unit_folder)

    if mode == ProcessingMode.UPDATE:
        existing_note_path = Path(existing_note_path).expanduser().resolve()
        if not existing_note_path.exists():
            raise FileNotFoundError(f"Existing note not found: {existing_note_path}")
        material.existing_note_markdown = existing_note_path.read_text(encoding="utf-8")

    if link_concepts_enabled and full_concept_index:
        material.prior_concepts = {
            key: entry
            for key, entry in full_concept_index.items()
            if week_number is None or entry.week_number is None or entry.week_number < week_number
        }

    # ------------------------------------------------------------
    # AI synthesis
    # ------------------------------------------------------------

    _status(status_callback, f"Sending material to {qwen_model}...")
    notes = generate_notes(
        material=material,
        week_info=week_info,
        requested_title=requested_title,
        mode=mode,
        model=qwen_model,
    )

    # ------------------------------------------------------------
    # Title + output path
    # ------------------------------------------------------------

    title = requested_title.strip() or extract_title_from_markdown(notes) or "StudyLens Notes"

    output_path = resolve_note_path(
        vault_path=vault_path,
        unit_code=unit_code,
        title=title,
        week_info=week_info,
        existing_note_path=existing_note_path if mode == ProcessingMode.UPDATE else None,
    )

    # ------------------------------------------------------------
    # Concept linking (deterministic — never fabricates targets)
    # ------------------------------------------------------------

    linked_terms: list[str] = []
    if link_concepts_enabled:
        _status(status_callback, "Linking concepts to earlier weeks...")
        notes, linked_terms = inject_wikilinks(
            markdown=notes,
            prior_concepts=material.prior_concepts,
            current_note_stem=output_path.stem,
        )
        if linked_terms:
            _status(status_callback, f"Linked {len(linked_terms)} concept(s): {', '.join(linked_terms)}")

    # ------------------------------------------------------------
    # Write to Obsidian
    # ------------------------------------------------------------

    _status(status_callback, "Saving notes to Obsidian...")
    write_note(notes, output_path, is_update=(mode == ProcessingMode.UPDATE))

    # ------------------------------------------------------------
    # Update concept index + MOC
    # ------------------------------------------------------------

    if link_concepts_enabled:
        new_concepts = extract_concepts(notes)
        update_concepts_index(
            unit_folder=unit_folder,
            unit_code=unit_code,
            week_number=week_number,
            note_filename=output_path.name,
            new_concepts=new_concepts,
        )

    if week_number is not None:
        refresh_moc(unit_code, unit_folder)

    _status(status_callback, f"Complete: {output_path.name}")

    return output_path
