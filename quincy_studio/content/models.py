"""Authoring-only data contracts for generated SK content projects.

HARDWARE_VALIDATION_PENDING: every robot-facing effect of these declarations
(romanized ``!B`` answers, PMD geometry, generated ``.ias`` lines and the
acceptance of generated 7-character folders) must be verified on the physical
device before a content set is published. This module is stdlib-only: no
PySide6, numpy, PIL or torch is imported here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from quincy_formats import PmdDrawing, PmdSegment, SndClip
from quincy_studio.audio import ClipReview
from quincy_studio.qr.payload import format_payload


class ContentCategory(str, Enum):
    """The five offline content generators available in this release."""

    SLOVAK_ALPHABET = "slovak_alphabet"
    MATHEMATICS = "mathematics"
    ENGLISH = "english"
    DRAWING = "drawing"
    FAIRY_TALES = "fairy_tales"


@dataclass(frozen=True, slots=True)
class AudioScript:
    """Human-editable TTS input for one generated ``.snd`` asset."""

    text: str
    language: str = "sk"

    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True, slots=True)
class StepSpec:
    """One narration, drawing, or combined step inside a lesson."""

    prompt: str | None
    drawing: PmdDrawing | PmdSegment | None = None


@dataclass(frozen=True, slots=True)
class QuizSpec:
    """A quiz item; ``answer`` may carry SK diacritics and is romanized later."""

    answer: str
    prompt_sk: str
    correct_sk: str
    tip_sk: str
    wrong_sk: str | None = None
    private_tip: bool = False
    drawing: PmdDrawing | None = None


@dataclass(frozen=True, slots=True)
class StoryBranch:
    """Authoring metadata for an interactive fairy-tale choice.

    HARDWARE_VALIDATION_PENDING: the robot has no branch/jump command; mapping
    ``next_step`` to a physical card flow is unverified.
    """

    answer: str
    label_sk: str
    label_en: str
    next_step: int


@dataclass(frozen=True, slots=True)
class LessonSpec:
    """One card lesson: ordered steps, quizzes and optional story branches."""

    prompt: str | None
    steps: tuple[StepSpec, ...] = ()
    quizzes: tuple[QuizSpec, ...] = ()
    branches: tuple[StoryBranch, ...] = ()
    drawing: PmdDrawing | None = None


@dataclass(frozen=True, slots=True)
class ContentProject:
    """A human-editable content project using the observed 7-char card folder."""

    language: str
    category: ContentCategory
    card_folder: str
    title_sk: str
    title_en: str
    lesson_specs: tuple[LessonSpec, ...] = field(default=())

    def __post_init__(self) -> None:
        if not isinstance(self.category, ContentCategory):
            object.__setattr__(self, "category", ContentCategory(self.category))
        if self.language not in ("sk", "en"):
            raise ValueError(f"unsupported content language {self.language!r}; expected 'sk' or 'en'")
        format_payload("A", self.card_folder)
        object.__setattr__(self, "lesson_specs", tuple(self.lesson_specs))


@dataclass(frozen=True, slots=True)
class ReviewedClip:
    """A human-approved ``ClipReview`` paired with the audio it approved.

    HARDWARE_VALIDATION_PENDING: the spoken audio must still be listened to on
    the device speaker; this record only proves the offline listening gate ran.
    """

    review: ClipReview
    audio: SndClip
