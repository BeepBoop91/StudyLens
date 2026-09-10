"""
StudyLens persisted settings.

Stores the small set of preferences that should survive between runs
(vault location, last unit, preferred models) at ~/.studylens/settings.json.
Keeping this separate from config.py means no personal filesystem paths
ever need to be hard-coded into the source tree.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.core.config import (
    DEFAULT_WHISPER_MODEL,
    QWEN_MODEL,
    SETTINGS_DIR,
    SETTINGS_PATH,
)


@dataclass
class StudyLensSettings:
    vault_path: str = ""
    last_unit_code: str = ""
    whisper_model: str = DEFAULT_WHISPER_MODEL
    qwen_model: str = QWEN_MODEL
    dedupe_enabled: bool = True
    link_concepts_enabled: bool = True
    recent_units: list[str] = field(default_factory=list)

    def remember_unit(self, unit_code: str) -> None:
        unit_code = unit_code.strip()
        if not unit_code:
            return
        if unit_code in self.recent_units:
            self.recent_units.remove(unit_code)
        self.recent_units.insert(0, unit_code)
        self.recent_units = self.recent_units[:10]
        self.last_unit_code = unit_code


def load_settings(path: Path = SETTINGS_PATH) -> StudyLensSettings:
    """Load settings from disk, falling back to defaults on any problem."""

    if not path.exists():
        return StudyLensSettings()

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return StudyLensSettings()

    known_fields = {f for f in StudyLensSettings.__dataclass_fields__}
    filtered = {k: v for k, v in raw.items() if k in known_fields}

    try:
        return StudyLensSettings(**filtered)
    except TypeError:
        return StudyLensSettings()


def save_settings(
    settings: StudyLensSettings,
    path: Path = SETTINGS_PATH,
) -> None:
    """Persist settings to disk atomically."""

    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)

    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps(asdict(settings), indent=2),
        encoding="utf-8",
    )
    tmp_path.replace(path)
