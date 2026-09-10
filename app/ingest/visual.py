"""
StudyLens visual analysis.

Opt-in and intentionally deferred: analysing every video frame or PDF
page with a vision model is expensive on 16GB unified RAM, and running
Qwen3-VL alongside Whisper risks memory pressure. This module defines
the data shape now (VisualObservation) so the pipeline and prompt layer
already know how to consume visual context once sampling is implemented,
without forcing it to run by default.

Enabling visual analysis for a run means:
  1. Whisper is unloaded first (models are never held concurrently).
  2. Qwen3-VL (QWEN_VISION_MODEL) is loaded instead of the text model.
  3. Only sampled frames/pages are sent, not every frame.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class VisualObservation:
    """A single meaningfully-sampled visual moment (video frame or PDF page)."""

    source_path: Path
    locator: str  # e.g. "12.4s" for video, "Page 3" for PDF
    description: str = ""
    detected_text: str = ""
    metadata: dict = field(default_factory=dict)


def visual_sampling_enabled() -> bool:
    """Visual sampling is off by default until frame/page selection is built."""
    return False


def sample_video_frames(path: Path) -> list[VisualObservation]:
    """
    Placeholder for intelligent frame sampling (scene-change detection).

    Returns an empty list until implemented — callers should treat visual
    analysis as unavailable rather than fail, so the rest of the pipeline
    (transcript-only processing) keeps working.
    """
    return []


def sample_pdf_pages(path: Path) -> list[VisualObservation]:
    """Placeholder for rendering low-text-density PDF pages for vision analysis."""
    return []
