"""Small, human-editable declarations for the five SK content categories.

Each generator returns a :class:`ContentProject`; binary assets and ``.ias``
lines are produced later by :func:`quincy_studio.content.build_content`.
HARDWARE_VALIDATION_PENDING: quiz answers, drawing geometry and card acceptance
must be verified on the physical robot before publishing.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from quincy_formats import PmdDrawing
from quincy_studio.authoring.knowledge import Category
from quincy_studio.authoring.text_gen import CardText
from quincy_studio.qr.payload import sk_answer_to_ascii

from .models import (
    ContentCategory,
    ContentProject,
    LessonSpec,
    QuizSpec,
    StepSpec,
    StoryBranch,
)
from .scripts import load_scripts


def _quiz(row: dict, answer: str | None = None) -> QuizSpec:
    """Build a quiz whose answer is always a single ASCII token."""
    token = sk_answer_to_ascii(answer or row["answer"])
    return QuizSpec(
        answer=token,
        prompt_sk=row["prompt_sk"],
        correct_sk=row["correct_sk"],
        tip_sk=row["tip_sk"],
    )


def _lesson(row: dict, *, answer: str | None = None, drawing: PmdDrawing | None = None) -> LessonSpec:
    """Build one lesson from a script row, optionally with a drawing step."""
    if drawing is None:
        steps = (StepSpec(row.get("step_sk", row["prompt_sk"])),)
    else:
        steps = (StepSpec(row["step_sk"], drawing),)
    return LessonSpec(
        prompt=row["prompt_sk"],
        steps=steps,
        quizzes=(_quiz(row, answer),),
    )


def generate_slovak_alphabet(*, scripts_dir: Path | None = None) -> ContentProject:
    """Five letter lessons; diacritics are romanized to ``!B`` ASCII tokens."""
    rows = load_scripts("sk_alphabet", scripts_dir=scripts_dir)
    lessons = []
    for row in rows:
        quiz = _quiz(
            {key: row[key] for key in ("prompt_sk", "correct_sk", "tip_sk")},
            row["letter"],
        )
        lessons.append(LessonSpec(
            prompt=row["prompt_sk"],
            steps=(StepSpec(row["step_sk"]),),
            quizzes=(quiz,),
        ))
    return ContentProject(
        language="sk",
        category=ContentCategory.SLOVAK_ALPHABET,
        card_folder="skalph0",
        title_sk="Slovenská abeceda",
        title_en="Slovak alphabet",
        lesson_specs=tuple(lessons),
    )


def generate_mathematics(*, scripts_dir: Path | None = None) -> ContentProject:
    """Four single-digit sums using the observed ASCII digit answer vocabulary."""
    rows = load_scripts("math", scripts_dir=scripts_dir)
    return ContentProject(
        language="sk",
        category=ContentCategory.MATHEMATICS,
        card_folder="mat0000",
        title_sk="Matematika",
        title_en="Mathematics",
        lesson_specs=tuple(_lesson(row) for row in rows),
    )


def generate_english(*, scripts_dir: Path | None = None) -> ContentProject:
    """Four English word lessons whose answers are plain ASCII letters."""
    rows = load_scripts("english", scripts_dir=scripts_dir)
    return ContentProject(
        language="sk",
        category=ContentCategory.ENGLISH,
        card_folder="eng0000",
        title_sk="Anglické slová",
        title_en="English words",
        lesson_specs=tuple(_lesson(row) for row in rows),
    )


def generate_english_content(*, scripts_dir: Path | None = None) -> ContentProject:
    """English content explicitly tagged ``language="en"`` for bilingual packs."""
    return replace(generate_english(scripts_dir=scripts_dir), language="en")


def generate_drawing(
    drawing: PmdDrawing, *, answer: str = "a", scripts_dir: Path | None = None
) -> ContentProject:
    """Split a supplied drawing into ordered step-by-step ``P``/``D`` lessons."""
    rows = load_scripts("drawing", scripts_dir=scripts_dir)
    segments = drawing.segments[: len(rows)]
    steps = tuple(
        StepSpec(row["step_sk"], segment)
        for row, segment in zip(rows, segments)
    )
    quiz = QuizSpec(
        answer=sk_answer_to_ascii(answer),
        prompt_sk="Čo sme nakreslili?",
        correct_sk="Správne, nakreslili sme obrázok.",
        tip_sk="Sleduj jednotlivé časti obrázku.",
    )
    lesson = LessonSpec(
        prompt="Teraz nakreslíme obrázok po častiach.",
        steps=steps,
        quizzes=(quiz,),
        drawing=drawing,
    )
    return ContentProject(
        language="sk",
        category=ContentCategory.DRAWING,
        card_folder="draw000",
        title_sk="Kreslenie",
        title_en="Drawing",
        lesson_specs=(lesson,),
    )


def generate_drawing_card(
    category: Category,
    strokes: list[PmdSegment],
    *,
    folder: str,
    title_sk: str,
    text: CardText,
    answer: str = "a",
) -> ContentProject:
    """Build a drawing card with a caller-chosen folder/title/text.

    Unlike :func:`generate_drawing` (which hardcodes ``draw000`` and fixed
    prompts), this reuses the same lesson/quiz assembly but takes the card
    folder, Slovak title and all spoken text from the caller -- the tested
    extension the authoring service uses so a new card is not forced into
    ``draw000``. ``strokes`` are already motor-angle :class:`PmdSegment` objects.
    """
    drawing = PmdDrawing("authoring", tuple(strokes))
    lesson = LessonSpec(
        prompt=text.welcome_sk,
        steps=(StepSpec(text.step_sk, drawing),),
        quizzes=(
            QuizSpec(
                answer=sk_answer_to_ascii(answer),
                prompt_sk=text.riddle_sk,
                correct_sk=text.answer_sk,
                tip_sk="Sleduj jednotlivé časti obrázku.",
            ),
        ),
    )
    return ContentProject(
        language="sk",
        category=ContentCategory.DRAWING,
        card_folder=folder,
        title_sk=title_sk,
        title_en=category.key,
        lesson_specs=(lesson,),
    )


def generate_fairy_tales(*, scripts_dir: Path | None = None) -> ContentProject:
    """Three-chapter interactive story; branches are authoring metadata."""
    rows = load_scripts("fairy_tales", scripts_dir=scripts_dir)
    count = len(rows)
    lessons = tuple(
        LessonSpec(
            prompt=row["prompt_sk"],
            steps=(StepSpec(row["step_sk"]),),
            quizzes=(_quiz(row["quiz"]),),
            branches=tuple(
                StoryBranch(
                    answer=sk_answer_to_ascii(branch["answer"]),
                    label_sk=branch["label_sk"],
                    label_en=branch["label_en"],
                    next_step=branch["next_step"],
                )
                for branch in row["branches"]
                if 0 <= branch["next_step"] < count
            ),
        )
        for row in rows
    )
    return ContentProject(
        language="sk",
        category=ContentCategory.FAIRY_TALES,
        card_folder="fair000",
        title_sk="Rozprávky",
        title_en="Fairy tales",
        lesson_specs=lessons,
    )
