"""
StudyLens material loader.

Determines how each selected file should be processed and assembles
a LectureMaterial. Whisper is only invoked for files that actually
need it, and the same loaded model instance is reused across all
audio/video sources in a batch.
"""

from __future__ import annotations

from pathlib import Path

from faster_whisper import WhisperModel

from app.core.models import LectureMaterial, SourceDocument
from app.ingest.audio import is_audio_file, transcribe_audio
from app.ingest.docx import load_docx
from app.ingest.pdf import load_pdf
from app.ingest.pptx import load_pptx
from app.ingest.text import is_text_file, load_text_file
from app.ingest.video import is_video_file, transcribe_video


def load_file(
    path: Path,
    source_type: str,
    whisper_model: WhisperModel | None = None,
) -> SourceDocument:
    """Load a single file, dispatching on extension."""

    path = path.expanduser().resolve()

    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    if not path.is_file():
        raise ValueError(f"Input path is not a file: {path}")

    suffix = path.suffix.lower()

    if is_text_file(path):
        return load_text_file(path, source_type)

    if suffix == ".pdf":
        return load_pdf(path, source_type)

    if suffix == ".pptx":
        return load_pptx(path, source_type)

    if suffix == ".docx":
        return load_docx(path, source_type)

    if is_audio_file(path):
        if whisper_model is None:
            raise ValueError("A Faster-Whisper model is required for audio files.")
        return transcribe_audio(path, whisper_model)

    if is_video_file(path):
        if whisper_model is None:
            raise ValueError("A Faster-Whisper model is required for video files.")
        return transcribe_video(path, whisper_model)

    raise ValueError(f"Unsupported file format: {path.suffix}")


def load_files(
    files: list[tuple[Path, str]],
    whisper_model: WhisperModel | None = None,
    status_callback=None,
) -> LectureMaterial:
    """Load a collection of files into one LectureMaterial."""

    material = LectureMaterial()

    for path, source_type in files:
        message = f"Processing source: {path.name}"
        print(message)
        if status_callback:
            status_callback(message)

        source = load_file(path, source_type, whisper_model)
        material.add(source)

    return material
