"""Deferred content extras: an original Christmas pack and personalization.

HARDWARE_VALIDATION_PENDING: generated folders, romanized quiz answers, drawn
geometry and spoken greetings are unverified until tested on the physical robot.
All text here is original project-authored SK content with EN equivalents; no
shipped SD-card voice text is redistributed (ADR-007).
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

from quincy_studio.qr.payload import sk_answer_to_ascii

from .models import ContentCategory, ContentProject, LessonSpec, QuizSpec, StepSpec
from .scripts import load_scripts

# Card-folder IDs must be exactly seven ASCII alphanumerics (QR ``!A`` payload).
_CARD_ID_LENGTH = 7

# Kind, wholesome SK and EN templates; ``{name}`` is filled by ``personalize``.
PRAISE_TEMPLATES: dict[str, tuple[str, ...]] = {
    "sk": (
        "Skvelá práca, {name}!",
        "Výborne, {name}!",
        "Takto to ide, {name}!",
    ),
    "en": (
        "Great work, {name}!",
        "Well done, {name}!",
        "Keep it up, {name}!",
    ),
}

GREETING_TEMPLATES: dict[str, tuple[str, ...]] = {
    "sk": (
        "Ďakujeme, {name}, za pomoc.",
        "Milý pozdrav pre {name}.",
    ),
    "en": (
        "Thank you, {name}, for your help.",
        "A kind greeting for {name}.",
    ),
}


def _christmas_lesson(row: dict) -> LessonSpec:
    """Build one lesson; quiz answers follow the Task 7 romanization pattern."""
    quiz = row["quiz"]
    return LessonSpec(
        prompt=row["prompt_sk"],
        steps=(StepSpec(row["step_sk"]),),
        quizzes=(QuizSpec(
            answer=sk_answer_to_ascii(quiz["answer"]),
            prompt_sk=quiz["prompt_sk"],
            correct_sk=quiz["correct_sk"],
            tip_sk=quiz["tip_sk"],
        ),),
    )


def generate_christmas_pack(*, scripts_dir: Path | None = None) -> ContentProject:
    """Build three original SK Christmas lessons from ``scripts/christmas.json``.

    The quiz answer ``Š`` is romanized through ``sk_answer_to_ascii`` like the
    other generators. ``ContentCategory.DRAWING`` is reused because the shared
    enum deliberately has no seventh member; the pack is still a drawing-based
    project and is identified by its ``chris00`` card folder.
    HARDWARE_VALIDATION_PENDING: answers, folder and drawing remain unverified.
    """
    rows = load_scripts("christmas", scripts_dir=scripts_dir)
    return ContentProject(
        language="sk",
        category=ContentCategory.DRAWING,
        card_folder="chris00",
        title_sk="Vianoce s Quincy",
        title_en="Christmas with Quincy",
        lesson_specs=tuple(_christmas_lesson(row) for row in rows),
    )


def _require_language(language: str) -> str:
    if language not in PRAISE_TEMPLATES:
        raise ValueError(
            f"unsupported personalization language {language!r}; expected 'sk' or 'en'"
        )
    return language


def praise_templates(*, language: str = "sk") -> tuple[str, ...]:
    """Return the immutable praise templates for ``language``."""
    return PRAISE_TEMPLATES[_require_language(language)]


def greeting_templates(*, language: str = "sk") -> tuple[str, ...]:
    """Return the immutable greeting templates for ``language``."""
    return GREETING_TEMPLATES[_require_language(language)]


def personalize(text: str, name: str, *, language: str = "sk") -> str:
    """Fill ``{name}`` in a greeting or praise template with the given name.

    Names are text for speech, not quiz answers: diacritics such as ``Ľ`` are
    preserved. ``language`` validates the template language only.
    HARDWARE_VALIDATION_PENDING: spoken output still needs human approval.
    """
    _require_language(language)
    if not isinstance(text, str) or not text.strip():
        raise ValueError("personalize(): text must be a non-empty string")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("personalize(): name must be a non-empty string")
    try:
        return text.format(name=name.strip())
    except (KeyError, IndexError, ValueError) as exc:
        raise ValueError(f"personalize(): unsupported placeholder in text {text!r}") from exc


def personalized_card_id(name: str) -> str:
    """Derive a seven-char ASCII QR folder ID from a (possibly accented) name.

    Non-ASCII diacritics are folded away; the result is truncated and padded
    with zeros. HARDWARE_VALIDATION_PENDING: generated IDs need a hardware test.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("personalized_card_id(): name must be a non-empty string")
    folded = "".join(
        char
        for char in unicodedata.normalize("NFKD", name.strip())
        if char.isascii() and char.isalnum()
    ).lower()
    if not folded:
        raise ValueError(
            f"personalized_card_id(): name {name!r} has no ASCII letters or digits"
        )
    return folded[:_CARD_ID_LENGTH].ljust(_CARD_ID_LENGTH, "0")
