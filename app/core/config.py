"""
StudyLens configuration.

Centralised constants so behaviour can be tuned in one place without
hunting through the codebase. Nothing here should be a personal/user
path — those live in settings.py (persisted, user-editable).
"""

from __future__ import annotations

from pathlib import Path

# ------------------------------------------------------------
# Project paths
# ------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

PROMPT_PATH = PROJECT_ROOT / "prompts" / "master_prompt.md"

# Per-user persisted settings (vault path, preferred models, etc.)
SETTINGS_DIR = Path.home() / ".studylens"
SETTINGS_PATH = SETTINGS_DIR / "settings.json"

# ------------------------------------------------------------
# AI models
# ------------------------------------------------------------

OLLAMA_URL = "http://localhost:11434/api/chat"

# Text-only synthesis model — used for the vast majority of runs.
QWEN_MODEL = "qwen3:4b"

# Vision-capable model — only loaded when visual analysis is requested,
# since running both models concurrently is wasteful on 16GB unified RAM.
QWEN_VISION_MODEL = "qwen3-vl:4b"

DEFAULT_WHISPER_MODEL = "base"
WHISPER_COMPUTE_TYPE = "int8"  # CPU/int8 avoids CoreML overhead on Apple Silicon
WHISPER_DEVICE = "cpu"

# ------------------------------------------------------------
# Supported file extensions
# ------------------------------------------------------------

AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
PDF_EXTENSIONS = {".pdf"}
PPTX_EXTENSIONS = {".pptx"}
DOCX_EXTENSIONS = {".docx"}
TEXT_EXTENSIONS = {".txt", ".md", ".markdown"}

AUDIO_VIDEO_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS

SUPPORTED_EXTENSIONS = (
    AUDIO_EXTENSIONS
    | VIDEO_EXTENSIONS
    | PDF_EXTENSIONS
    | PPTX_EXTENSIONS
    | DOCX_EXTENSIONS
    | TEXT_EXTENSIONS
)

# ------------------------------------------------------------
# Deduplication
# ------------------------------------------------------------

# Two audio/video sources whose durations differ by less than this many
# seconds are treated as the same recording. Video is kept over audio
# when both are present, since video may later carry visual information.
DEDUPE_DURATION_TOLERANCE_SECONDS = 3.0

# ------------------------------------------------------------
# Weeks / units / concept linking
# ------------------------------------------------------------

# Filename convention: "Week 03 - Some Title.md"
WEEK_FILENAME_PREFIX = "Week {week:02d} - "

# Per-unit concept index, stored inside the unit folder so it travels
# with the vault and survives a vault move/copy.
CONCEPTS_INDEX_DIRNAME = ".studylens"
CONCEPTS_INDEX_FILENAME = "concepts.json"

# Auto-generated hub note per unit.
MOC_FILENAME = "_Unit MOC.md"

# Minimum concept-name length to avoid linking noise words.
MIN_CONCEPT_LENGTH = 3

# Section headers scanned for concept definitions (case-insensitive).
CONCEPT_SECTION_HEADINGS = {"definitions", "key concepts"}
