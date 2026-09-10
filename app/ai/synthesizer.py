"""
StudyLens AI synthesis.

Builds the prompt sent to Qwen and parses the returned Markdown.

The synthesis layer provides:
- unit and week context;
- CREATE and UPDATE modes;
- existing-note revision instructions;
- thorough, beginner-first study-note requirements;
- mathematical formatting requirements;
- cross-week linking context without forcing unnecessary redefinitions.

Qwen3 4B is used for final lecture-note generation.
Qwen3-VL 4B is reserved for visual analysis.
"""

from __future__ import annotations

from pathlib import Path

from app.ai.ollama import call_ollama
from app.core.config import PROMPT_PATH, QWEN_MODEL
from app.core.models import LectureMaterial, ProcessingMode, WeekInfo


def load_master_prompt(path: Path = PROMPT_PATH) -> str:
    """Load the StudyLens master prompt."""

    if not path.exists():
        raise FileNotFoundError(
            f"StudyLens master prompt was not found: {path}"
        )

    return path.read_text(encoding="utf-8").strip()


def build_user_prompt(
    material: LectureMaterial,
    week_info: WeekInfo,
    requested_title: str = "",
    mode: ProcessingMode = ProcessingMode.CREATE,
) -> str:
    """
    Build the user prompt containing lecture material and week context.

    The master prompt contains the main StudyLens behaviour. This prompt
    provides the current lecture-specific context and reinforces the
    most important output requirements.
    """

    title_instruction = (
        requested_title.strip()
        if requested_title.strip()
        else "Generate an appropriate lecture title."
    )

    if week_info.has_week():
        week_line = f"Week {week_info.week_number}"
        if week_info.week_title:
            week_line += f" — {week_info.week_title}"
    else:
        week_line = "Not provided"

    if mode == ProcessingMode.UPDATE:
        mode_instruction = """
UPDATE MODE:

An existing StudyLens Markdown note is included in the supplied material.

Treat the existing note as a DRAFT, not as an authoritative academic source.

Compare it against the authoritative lecture material and produce ONE
fully revised, fully expanded replacement note.

You must:
- preserve accurate and complete existing content;
- correct unsupported or incorrect content;
- add important missing lecture-supported content, taught in full;
- expand explanations that are accurate but too shallow for a true
  beginner — do not leave a thin explanation as-is just because it was
  technically correct;
- remove duplication that adds nothing new;
- reorganise the note when necessary.

Do NOT append the new lecture material to the existing note.

Do NOT create:
- "(2)"
- "(3)"
- "Updated"
- "Revised"
- "New Notes"
- or similar title suffixes.

Return the complete, fully-taught replacement Markdown document.
""".strip()
    else:
        mode_instruction = """
CREATE MODE:

No existing note is being revised.

Generate a new, fully-taught StudyLens note from the supplied
authoritative learning material, written for a reader with zero prior
background in this topic.
""".strip()

    source_text = material.combined_text()

    if not source_text.strip():
        raise ValueError("The lecture material contains no usable text.")

    return f"""
Create complete, deeply-taught university lecture notes from the supplied
learning material, written for someone who has never encountered this
topic before.

The master StudyLens instructions define the overall note-generation
philosophy and source rules.

CURRENT LECTURE CONTEXT
------------------------------------------------------------

UNIT CODE:
{week_info.unit_code.strip() or "Not provided"}

WEEK:
{week_line}

REQUESTED TITLE:
{title_instruction}

MODE:
{mode_instruction}

SOURCE MATERIAL
------------------------------------------------------------

{source_text}

------------------------------------------------------------

IMPORTANT OUTPUT REQUIREMENTS
------------------------------------------------------------

1. SOURCE ACCURACY

Use ONLY information supported by the supplied authoritative learning
material.

Do not introduce outside academic knowledge.

Do not invent:
- facts;
- definitions;
- formulas;
- examples;
- applications;
- algorithms;
- procedures;
- questions;
- solutions;
- theory.

If something important is missing or unresolved, record it under
"## Questions / Uncertainties" rather than filling the gap with
outside knowledge.

2. THOROUGH STUDY NOTES

The goal is:

COMPLETE ENOUGH TO LEARN FROM ZERO PRIOR KNOWLEDGE,
DETAILED ENOUGH TO ANSWER QUESTIONS ON IT AFTERWARDS.

Do NOT optimise for brevity or minimum length. Length is not a cost.

Explain each important concept completely — from intuition through to
formal definition, mechanics, and worked example — even if that takes
several paragraphs.

Do not repeat an IDENTICAL explanation twice, but DO re-explain a
concept whenever it appears in a genuinely new context, since a
beginner needs to see how it applies each time.

Remove only:
- greetings;
- administrative announcements;
- conversational filler with zero teaching content.

Do NOT remove:
- worked reasoning or intermediate steps;
- explanations of terminology, even briefly-mentioned terms;
- detail because it "seems obvious" — assume the reader doesn't know
  the topic at all.

Do not summarise important concepts — teach them in full.

Preserve AND expand on meaningful explanations given by the lecturer.

3. TEACH THE MATERIAL COMPLETELY

The notes should fully teach the material, never merely summarise it.

Assume the student has NEVER encountered this topic before.

For important concepts, walk through every stage the source supports:

intuition → formal definition → notation breakdown → mechanics (how it
actually works, step by step) → worked example in full detail →
application → interpretation → common confusions (if supported)

Only skip a stage if the source genuinely doesn't cover it — never skip
a stage just to save space.

Explain, in full:
- what the concept is, in plain language and formally;
- what it represents;
- how it works, mechanically, step by step;
- why it is being used when the lecture explains this;
- how it connects to other concepts when supported by the lecture;
- how a student would actually use it to answer a question about it.

4. DEFINITIONS AND KEY CONCEPTS

Preserve and fully explain important definitions — don't just state
them.

When useful, use a concise definition line followed by full explanation:

**Cumulative Distribution Function (CDF)** — explanation, in full,
covering what it means, how it's used, and why it matters here.

Definitions should always be explained, never merely listed.

Do not create a separate Definitions section if doing so would create
unnecessary duplication with the explanation already given in context —
but every definition, wherever it lives, must be fully explained.

5. MATHEMATICS

Use valid Obsidian-compatible LaTeX.

Inline mathematics:

$F(x) = P(X \\leq x)$

Display mathematics:

$$
F(x) = P(X \\leq x)
$$

For every equation:
- explain what the equation represents, in plain language;
- define every variable individually;
- explain what the equation means as a whole;
- explain how it is used/computed when the lecture covers its use,
  including a worked numeric example if the lecture gave one.

Never use square brackets for display mathematics.

Incorrect:

[ F(x) = P(X \\leq x) ]

Correct:

$$
F(x) = P(X \\leq x)
$$

Do not repeat an identical explanation of the same equation twice, but
do re-explain it if it's applied in a new context.

6. EXAMPLES

Use every example actually present in the supplied material, not just
the first or most convenient one.

For each example, explain in full:
- what the example demonstrates and why it was chosen;
- the complete reasoning, step by step;
- what the result means;
- how it connects back to the concept.

Do not invent examples.

7. WORKED PROBLEMS

If the lecture contains an actual problem or calculation, explain it
completely and step by step — a student should be able to reproduce
every step themselves afterwards.

Show all intermediate reasoning and calculations, not just the final
answer.

Explain why the selected method applies, not just that it does, when
the source supports that explanation.

Do not invent practice questions.

8. MULTIPLE SOURCES

The supplied material may contain MP4, MP3, transcript, slides, PDFs,
tutorials, images, or existing notes.

Treat MP4 and MP3 recordings containing the same lecture as the same
lecture.

Do not duplicate their shared spoken content, but do capture everything
each source uniquely contributes.

Combine complementary information into full, unified explanations:
- audio/transcript for spoken explanations;
- video for meaningful visual information;
- slides for formulas, definitions, diagrams, and displayed content;
- tutorials for supplied problems and worked examples;
- existing Markdown as a draft when in UPDATE mode.

9. EXISTING NOTE REVISION

If UPDATE mode is active, revise and expand the existing note rather
than appending to it or leaving shallow sections as-is.

The final result must be ONE coherent, complete document.

Do not preserve unsupported academic claims merely because they appear
in the old note.

10. CROSS-WEEK CONTEXT

If previous-week concepts are supplied as context, you may reference
them naturally without fully re-teaching them from scratch, since they
are already fully taught in their own week's notes.

However, if the current lecture genuinely requires an explanation for
this week's material to make sense, provide a full, clear explanation —
do not under-explain something the current lecture depends on just
because it was technically covered earlier.

Do not introduce outside information merely because a previous-week
concept exists.

11. STRUCTURE

Choose the structure that best fits the lecture, and let genuinely
substantial topics take up the space they need.

Useful sections include:

# Topic Title

## Overview

## Key Concepts

## [Main Concept] — full intuition, definition, mechanics, example

## How It Works

## Examples

## Worked Problems

## Interpretation

## Common Confusions

## Key Takeaways

## Questions / Uncertainties

Do not force every section. Do not create empty sections. Do not
compress a substantial topic into a short section just to keep the
note shorter.

12. FINAL OUTPUT

Return ONLY the complete final Markdown notes.

Do not return:
- reasoning;
- commentary;
- analysis;
- a change log;
- source discussion;
- explanations about how the notes were generated;
- the prompt itself.

Do not wrap the Markdown in a code block.

The final document should be:

- accurate;
- fully beginner-friendly (assume zero prior knowledge);
- comprehensive and complete, not compressed;
- logically structured;
- free of non-academic filler (but not free of real explanation);
- faithful to the supplied lecture material.

Before returning the notes, internally check that all academic claims
are supported by the supplied authoritative material, and that a
reader with no prior background could actually learn the topic and
answer questions on it from these notes alone.
""".strip()


def generate_notes(
    material: LectureMaterial,
    week_info: WeekInfo | None = None,
    requested_title: str = "",
    mode: ProcessingMode = ProcessingMode.CREATE,
    model: str = QWEN_MODEL,
) -> str:
    """Generate final lecture notes using the configured Qwen model."""

    if material.is_empty():
        raise ValueError("No learning material was supplied.")

    week_info = week_info or WeekInfo()

    system_prompt = load_master_prompt()

    user_prompt = build_user_prompt(
        material=material,
        week_info=week_info,
        requested_title=requested_title,
        mode=mode,
    )

    result = call_ollama(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        model=model,
        temperature=0.1,
        timeout=1800,
    )

    if not result.strip():
        raise RuntimeError(
            f"{model} returned an empty response."
        )

    return result.strip()