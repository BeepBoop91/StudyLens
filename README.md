# StudyLens

Local-first lecture note generation for Obsidian. Point StudyLens at a
week's lecture material (audio, video, slides, readings), and it produces
structured, teaching-quality Markdown notes — written directly into your
vault, organised by unit and week, with concepts automatically
cross-linked to the week they were first introduced.

Built for a MacBook Pro M5 / 16GB unified memory: models are never held
in memory concurrently (Whisper is unloaded before Qwen runs), Whisper
runs CPU/int8, and duplicate audio/video sources are skipped instead of
transcribed twice.

## How it fits together

```
files selected
      |
   dedupe (skip duplicate audio/video via ffprobe duration match)
      |
   ingest (text / pdf / pptx / docx are direct extraction;
            audio / video go through Faster-Whisper)
      |
   Qwen synthesis (week + unit aware; existing note supplied
                    as a draft in UPDATE mode)
      |
   concept linking (deterministic — regex-extracted bold terms
                     from "## Definitions" / "## Key Concepts",
                     linked to the note that first defined them)
      |
   Obsidian write (atomic; new file in CREATE mode, in-place
                    overwrite with a .bak safety copy in UPDATE mode)
      |
   concept index + "_Unit MOC.md" hub note refreshed
```

## Setup

```bash
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Make sure [Ollama](https://ollama.com) is running locally with the
models pulled:

```bash
ollama pull qwen3:4b        # text synthesis (default)
ollama pull qwen3-vl:4b     # reserved for future visual analysis
```

`ffprobe` (part of ffmpeg) is required for audio/video dedupe; without
it, dedupe is silently skipped and every file is processed normally.

## Running the GUI

```bash
python -m app.gui.app
```

Choose **Create new note** for a fresh week, or **Update existing
note** to point StudyLens at a note already in your vault plus new
material (a corrected transcript, official slides, etc.) — it will
rewrite that file in place rather than creating a duplicate.

## Running the CLI (useful for testing)

```bash
python -m app.main \
  --file lecture.mp4 --file slides.pdf \
  --unit FIT2086 --week 3 --week-title "Probability Distributions" \
  --vault ~/Documents/Obsidian/MyVault
```

Update an existing note instead of creating a new one:

```bash
python -m app.main \
  --file lecture-corrected.mp3 --file tutorial.pdf \
  --unit FIT2086 --week 3 \
  --mode update --existing-note "~/Documents/Obsidian/MyVault/FIT2086/Week 03 - Probability Distributions.md" \
  --vault ~/Documents/Obsidian/MyVault
```

Flags: `--no-dedupe` disables audio/video dedupe, `--no-link-concepts`
disables cross-week wikilinking.

## How cross-week linking works (and its limits)

Concept linking is **deterministic, not model-generated** — the model
never writes `[[wikilink]]` syntax itself. StudyLens regex-extracts
bold terms from `## Definitions` / `## Key Concepts` sections after
generation, stores them per-unit in
`<Vault>/<Unit>/.studylens/concepts.json`, and on later weeks replaces
the *first* mention of an earlier concept with a link to the note that
defined it — `[[Week 03 - Title|CDF]]`.

Links always point at an existing note file, never at a fabricated
heading, because a bolded term in the note body isn't guaranteed to be
an actual Obsidian heading. This is a deliberate accuracy trade-off:
you'll land on the right note, then can locate the exact section
yourself (or use Obsidian's in-file search).

`_Unit MOC.md` is regenerated in each unit folder after every run —
treat it as auto-generated (it will be overwritten) and link out to
individual week notes from elsewhere in your vault instead of editing
it directly.

## Project layout

```
app/
  main.py            CLI entry point
  core/
    config.py        constants (models, extensions, tolerances)
    settings.py       persisted user prefs (~/.studylens/settings.json)
    models.py          data models (WeekInfo, ConceptEntry, LectureMaterial, ...)
    dedupe.py           ffprobe-based audio/video duplicate detection
    pipeline.py         full orchestration
  ai/
    ollama.py           Ollama HTTP client
    synthesizer.py       prompt construction + note generation
    concepts.py          deterministic concept extraction + wikilinking
  ingest/
    text.py, pdf.py, pptx.py, docx.py, audio.py, video.py, visual.py, loader.py
  notes/
    obsidian.py           vault I/O (atomic writes, update-in-place)
    moc.py                 auto-regenerating unit hub note
  gui/
    app.py                 CustomTkinter GUI
prompts/
  master_prompt.md       synthesis system prompt
tests/
  test_pipeline_units.py  isolated tests for dedupe/concepts/obsidian (no Ollama/Whisper needed)
```

## Visual analysis (Qwen3-VL)

`app/ingest/visual.py` defines the data shape (`VisualObservation`) but
frame/page sampling is intentionally not implemented yet — running a
vision model over every video frame or PDF page is expensive on 16GB
of unified memory, and naive sampling would mean holding Whisper and
Qwen3-VL in memory at overlapping times. This is the next milestone
once scene-change-based sampling is designed.
