"""
StudyLens audio/video deduplication.

Lecturers often supply an MP4 recording alongside an MP3 that is simply
the extracted audio track of the same lecture. Transcribing both wastes
significant CPU time on a 16GB machine, so this module detects likely
duplicates by comparing media duration via ffprobe and drops the
redundant source, preferring video over audio when durations match.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from app.core.config import (
    AUDIO_VIDEO_EXTENSIONS,
    DEDUPE_DURATION_TOLERANCE_SECONDS,
    VIDEO_EXTENSIONS,
)


class DedupeWarning:
    """Human-readable record of a dedupe decision, for status reporting."""

    def __init__(self, kept: Path, dropped: Path, reason: str) -> None:
        self.kept = kept
        self.dropped = dropped
        self.reason = reason

    def __str__(self) -> str:
        return f"Skipped duplicate '{self.dropped.name}' ({self.reason})"


def ffprobe_available() -> bool:
    return shutil.which("ffprobe") is not None


def get_duration_seconds(path: Path) -> float | None:
    """Return media duration in seconds using ffprobe, or None if unavailable."""

    if not ffprobe_available():
        return None

    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (subprocess.SubprocessError, OSError):
        return None

    try:
        data = json.loads(result.stdout)
        return float(data["format"]["duration"])
    except (KeyError, ValueError, json.JSONDecodeError):
        return None


def deduplicate_files(
    files: list[tuple[Path, str]],
    tolerance_seconds: float = DEDUPE_DURATION_TOLERANCE_SECONDS,
) -> tuple[list[tuple[Path, str]], list[DedupeWarning]]:
    """
    Remove audio/video sources that are almost certainly the same
    recording as another supplied source.

    Non audio/video files pass through untouched. If ffprobe is not
    installed, deduplication is silently skipped (files pass through).
    """

    av_files = [
        (path, stype) for path, stype in files if path.suffix.lower() in AUDIO_VIDEO_EXTENSIONS
    ]
    other_files = [
        (path, stype)
        for path, stype in files
        if path.suffix.lower() not in AUDIO_VIDEO_EXTENSIONS
    ]

    if len(av_files) < 2 or not ffprobe_available():
        return files, []

    durations: dict[Path, float | None] = {
        path: get_duration_seconds(path) for path, _ in av_files
    }

    kept: list[tuple[Path, str]] = []
    dropped: set[Path] = set()
    warnings: list[DedupeWarning] = []

    for i, (path_a, stype_a) in enumerate(av_files):
        if path_a in dropped:
            continue

        for path_b, stype_b in av_files[i + 1 :]:
            if path_b in dropped:
                continue

            dur_a, dur_b = durations.get(path_a), durations.get(path_b)
            if dur_a is None or dur_b is None:
                continue

            if abs(dur_a - dur_b) > tolerance_seconds:
                continue

            a_is_video = path_a.suffix.lower() in VIDEO_EXTENSIONS
            b_is_video = path_b.suffix.lower() in VIDEO_EXTENSIONS

            if a_is_video and not b_is_video:
                dropped.add(path_b)
                warnings.append(
                    DedupeWarning(
                        path_a,
                        path_b,
                        f"same duration as {path_a.name}, video kept over audio",
                    )
                )
            elif b_is_video and not a_is_video:
                dropped.add(path_a)
                warnings.append(
                    DedupeWarning(
                        path_b,
                        path_a,
                        f"same duration as {path_b.name}, video kept over audio",
                    )
                )
                break
            else:
                # Same modality (both audio or both video): keep the first.
                dropped.add(path_b)
                warnings.append(
                    DedupeWarning(
                        path_a,
                        path_b,
                        f"same duration as {path_a.name}",
                    )
                )

    for path, stype in av_files:
        if path not in dropped:
            kept.append((path, stype))

    return other_files + kept, warnings
