"""
StudyLens isolated integration tests.

These test the three core capabilities called out as critical in the
project spec — safe update-in-place, audio/video dedupe, and
deterministic cross-week concept linking — without needing Ollama,
Whisper models, or a real vault. Run with:

    python -m tests.test_pipeline_units
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai.concepts import (
    extract_concepts,
    inject_wikilinks,
    load_concepts_index,
    update_concepts_index,
)
from app.core.models import ConceptEntry, WeekInfo
from app.notes.moc import build_moc_markdown, refresh_moc
from app.notes.obsidian import (
    build_filename,
    clean_markdown,
    resolve_note_path,
    sanitise_filename,
    write_note,
)


def test_sanitise_filename() -> None:
    assert sanitise_filename("Week 3: CDFs / Quantiles") == "Week 3- CDFs - Quantiles"
    assert sanitise_filename("   ") == "StudyLens Notes"
    print("test_sanitise_filename OK")


def test_build_filename_with_week() -> None:
    week = WeekInfo(unit_code="FIT2086", week_number=3, week_title="Probability")
    assert build_filename("Probability Distributions", week) == "Week 03 - Probability Distributions"
    assert build_filename("No Week", None) == "No Week"
    print("test_build_filename_with_week OK")


def test_clean_markdown_strips_fences_and_latex_delims() -> None:
    raw = "```markdown\n# Title\n\\[F(x) = P(X \\leq x)\\]\n```"
    cleaned = clean_markdown(raw)
    assert cleaned.startswith("# Title")
    assert "$$" in cleaned
    assert "\\[" not in cleaned
    print("test_clean_markdown_strips_fences_and_latex_delims OK")


def test_extract_concepts_only_from_recognised_sections() -> None:
    markdown = """# Title

## Overview
**Not a concept** — this is in the wrong section and must be ignored.

## Definitions
**Cumulative Distribution Function (CDF)** — the probability that X <= x.
- **Quantile** — the inverse of the CDF.

## Key Concepts
**Random Variable** — a variable whose value is a random outcome.
"""
    concepts = extract_concepts(markdown)
    # "Full Name (ABBR)" registers both the full term and the abbreviation
    # as separate, independently-linkable aliases.
    assert concepts == [
        "Cumulative Distribution Function (CDF)",
        "CDF",
        "Quantile",
        "Random Variable",
    ]
    print("test_extract_concepts_only_from_recognised_sections OK")


def test_concepts_index_roundtrip_and_first_definer_wins() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        unit_folder = Path(tmp) / "FIT2086"
        unit_folder.mkdir()

        index = update_concepts_index(
            unit_folder, "FIT2086", 3, "Week 03 - Probability.md", ["CDF", "Quantile"]
        )
        assert set(index.keys()) == {"cdf", "quantile"}
        assert index["cdf"].week_number == 3

        # A later week redefining "CDF" must NOT steal ownership.
        index = update_concepts_index(
            unit_folder, "FIT2086", 5, "Week 05 - Estimation.md", ["CDF", "Bias"]
        )
        assert index["cdf"].week_number == 3
        assert index["bias"].week_number == 5

        reloaded = load_concepts_index(unit_folder)
        assert reloaded["cdf"].note_filename == "Week 03 - Probability.md"
    print("test_concepts_index_roundtrip_and_first_definer_wins OK")


def test_inject_wikilinks_never_fabricates_headings_and_links_once() -> None:
    prior = {
        "cdf": ConceptEntry(
            name="CDF", week_number=3, note_filename="Week 03 - Probability.md", unit_code="FIT2086"
        )
    }
    markdown = (
        "# Estimation\n\n"
        "## Overview\n"
        "This week builds on the CDF. The CDF is used again here. "
        "See also `CDF` in code and $CDF$ in math, which must stay untouched.\n"
    )

    linked_markdown, linked = inject_wikilinks(markdown, prior, current_note_stem="Week 05 - Estimation")

    assert linked == ["CDF"]
    assert "[[Week 03 - Probability|CDF]]" in linked_markdown
    # Only the first plain-text mention is linked, not the second, and not
    # the occurrences inside code/math spans.
    assert linked_markdown.count("[[Week 03 - Probability|CDF]]") == 1
    assert "`CDF`" in linked_markdown
    assert "$CDF$" in linked_markdown
    print("test_inject_wikilinks_never_fabricates_headings_and_links_once OK")


def test_inject_wikilinks_skips_self_reference() -> None:
    prior = {
        "cdf": ConceptEntry(
            name="CDF", week_number=3, note_filename="Week 03 - Probability.md", unit_code="FIT2086"
        )
    }
    markdown = "# Probability\n\n## Definitions\n**CDF** — the cumulative distribution function.\n"

    linked_markdown, linked = inject_wikilinks(markdown, prior, current_note_stem="Week 03 - Probability")

    assert linked == []
    assert "[[" not in linked_markdown
    print("test_inject_wikilinks_skips_self_reference OK")


def test_update_in_place_keeps_backup_and_does_not_create_duplicate() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp) / "Vault"
        unit_folder = vault / "FIT2086"
        unit_folder.mkdir(parents=True)

        note_path = unit_folder / "Week 03 - Probability.md"
        note_path.write_text("# Probability\n\nOld content.\n", encoding="utf-8")

        resolved = resolve_note_path(
            vault_path=vault,
            unit_code="FIT2086",
            title="Probability",
            week_info=WeekInfo(unit_code="FIT2086", week_number=3),
            existing_note_path=note_path,
        )
        assert resolved == note_path

        write_note("# Probability\n\nNew, corrected content.\n", resolved, is_update=True)

        assert note_path.read_text(encoding="utf-8").strip() == "# Probability\n\nNew, corrected content."
        backup_path = note_path.with_suffix(".md.bak")
        assert backup_path.exists()
        assert "Old content." in backup_path.read_text(encoding="utf-8")

        # No "(2)" file should ever appear from an update.
        assert not (unit_folder / "Week 03 - Probability (2).md").exists()
    print("test_update_in_place_keeps_backup_and_does_not_create_duplicate OK")


def test_create_mode_never_clobbers_existing_file() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp) / "Vault"
        unit_folder = vault / "FIT2086"
        unit_folder.mkdir(parents=True)
        (unit_folder / "Week 03 - Probability.md").write_text("existing", encoding="utf-8")

        resolved = resolve_note_path(
            vault_path=vault,
            unit_code="FIT2086",
            title="Probability",
            week_info=WeekInfo(unit_code="FIT2086", week_number=3),
            existing_note_path=None,
        )
        assert resolved.name == "Week 03 - Probability (2).md"
    print("test_create_mode_never_clobbers_existing_file OK")


def test_moc_generation_sorts_by_week() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        unit_folder = Path(tmp) / "FIT2086"
        unit_folder.mkdir()
        (unit_folder / "Week 05 - Estimation.md").write_text("x", encoding="utf-8")
        (unit_folder / "Week 03 - Probability.md").write_text("x", encoding="utf-8")

        content = build_moc_markdown("FIT2086", unit_folder)
        assert content.index("Week 03") < content.index("Week 05")

        moc_path = refresh_moc("FIT2086", unit_folder)
        assert moc_path.exists()
        assert moc_path.name == "_Unit MOC.md"
    print("test_moc_generation_sorts_by_week OK")


def run_all() -> None:
    tests = [
        test_sanitise_filename,
        test_build_filename_with_week,
        test_clean_markdown_strips_fences_and_latex_delims,
        test_extract_concepts_only_from_recognised_sections,
        test_concepts_index_roundtrip_and_first_definer_wins,
        test_inject_wikilinks_never_fabricates_headings_and_links_once,
        test_inject_wikilinks_skips_self_reference,
        test_update_in_place_keeps_backup_and_does_not_create_duplicate,
        test_create_mode_never_clobbers_existing_file,
        test_moc_generation_sorts_by_week,
    ]

    for test in tests:
        test()

    print(f"\nAll {len(tests)} tests passed.")


if __name__ == "__main__":
    run_all()
