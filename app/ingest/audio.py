"""StudyLens audio ingestion via Faster-Whisper."""

from __future__ import annotations

from pathlib import Path

from faster_whisper import WhisperModel

from app.core.config import AUDIO_EXTENSIONS
from app.core.models import SourceDocument


def is_audio_file(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_EXTENSIONS


def transcribe_audio(path: Path, model: WhisperModel) -> SourceDocument:
    print(f"\nTranscribing audio: {path.name}\n")

    segments, info = model.transcribe(
        str(path),
        language="en",
        beam_size=5,
        vad_filter=True,
        condition_on_previous_text=True,
        temperature=0.0,
    )

    lines: list[str] = []
    for segment in segments:
        text = segment.text.strip()
        if text:
            lines.append(f"[{segment.start:.2f}s \u2192 {segment.end:.2f}s] {text}")

    content = "\n".join(lines)
    if not content:
        raise ValueError(f"Faster-Whisper produced no transcript for {path.name}.")

    return SourceDocument(
        path=path,
        source_type="lecture_audio",
        content=content,
        title=path.stem,
        metadata={
            "language": getattr(info, "language", "en"),
            "language_probability": getattr(info, "language_probability", None),
            "duration": getattr(info, "duration", None),
        },
    )
