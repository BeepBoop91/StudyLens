"""
StudyLens command-line entry point.

The GUI is the primary interface; this CLI is useful for testing and
scripted/batch runs.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.ai.ollama import OllamaError
from app.core.config import DEFAULT_WHISPER_MODEL, QWEN_MODEL
from app.core.models import ProcessingMode
from app.core.pipeline import process_material


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="StudyLens lecture note generator")

    parser.add_argument(
        "--file", action="append", type=Path, dest="files",
        help="Lecture material file. Can be supplied multiple times.",
    )
    parser.add_argument("--unit", default="", help="Unit code, e.g. FIT2099.")
    parser.add_argument("--week", type=int, default=None, help="Week number, e.g. 3.")
    parser.add_argument("--week-title", default="", help="Optional short week/topic title.")
    parser.add_argument("--title", default="", help="Optional lecture title (overrides AI title).")
    parser.add_argument("--vault", type=Path, required=True, help="Path to the Obsidian vault.")

    parser.add_argument(
        "--mode", choices=["create", "update"], default="create",
        help="'create' a new note, or 'update' an existing one in place.",
    )
    parser.add_argument(
        "--existing-note", type=Path, default=None,
        help="Path to the existing note to update (required when --mode update).",
    )

    parser.add_argument(
        "--whisper-model", default=DEFAULT_WHISPER_MODEL,
        choices=["tiny", "base", "small", "medium", "large-v3"],
    )
    parser.add_argument("--qwen-model", default=QWEN_MODEL)

    parser.add_argument("--no-dedupe", action="store_true", help="Disable audio/video dedupe.")
    parser.add_argument("--no-link-concepts", action="store_true", help="Disable cross-week concept linking.")

    return parser


def detect_source_type(path: Path) -> str:
    """Determine a sensible source type from the filename."""

    suffix = path.suffix.lower()

    if suffix in {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}:
        return "lecture_audio"
    if suffix in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}:
        return "lecture_video"
    if suffix in {".pdf", ".pptx"}:
        return "slides"
    if suffix == ".docx":
        return "pre_reading"
    if suffix in {".txt", ".md", ".markdown"}:
        return "lecture_transcript"
    return "additional_material"


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if not args.files:
        parser.error("At least one --file must be supplied.")

    mode = ProcessingMode.UPDATE if args.mode == "update" else ProcessingMode.CREATE
    if mode == ProcessingMode.UPDATE and not args.existing_note:
        parser.error("--existing-note is required when --mode update.")

    files = [(path, detect_source_type(path)) for path in args.files]

    print()
    print("=" * 60)
    print("STUDYLENS")
    print("=" * 60)
    print()
    print("Selected files:")
    for path, source_type in files:
        print(f"  - {path}  [{source_type}]")
    print()
    print(f"Mode: {mode.value}")
    print(f"Unit: {args.unit or '(not provided)'}   Week: {args.week if args.week is not None else '(not provided)'}")
    print(f"Qwen model: {args.qwen_model}   Whisper model: {args.whisper_model}")
    print(f"Vault: {args.vault}")
    print()

    try:
        output = process_material(
            files=files,
            vault_path=args.vault,
            unit_code=args.unit,
            week_number=args.week,
            week_title=args.week_title,
            requested_title=args.title,
            mode=mode,
            existing_note_path=args.existing_note,
            whisper_model_size=args.whisper_model,
            qwen_model=args.qwen_model,
            dedupe_enabled=not args.no_dedupe,
            link_concepts_enabled=not args.no_link_concepts,
        )
    except (FileNotFoundError, ValueError, OllamaError, RuntimeError) as error:
        print("\nERROR:")
        print(error)
        print()
        return 1
    except KeyboardInterrupt:
        print("\nStudyLens cancelled.")
        return 130

    print()
    print("=" * 60)
    print("STUDYLENS COMPLETE")
    print("=" * 60)
    print()
    print("Saved to:")
    print(output)
    print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
