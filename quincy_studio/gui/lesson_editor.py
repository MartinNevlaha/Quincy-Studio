"""Lesson/quiz construction and Slovak quiz-editor widget.

Model helpers are stdlib-only; PySide6 is imported lazily inside
``build_lesson_editor``. HARDWARE_VALIDATION_PENDING: romanized answers and the
generated ``.ias`` quiz line must be verified by scanning a physical card.
"""

from __future__ import annotations

from quincy_formats import Lesson, QuizItem
from quincy_studio.audio.review import ClipReview, add_to_set
from quincy_studio.qr.payload import sk_answer_to_ascii

_DEFAULT_QUIZ = dict(
    correct_snd="/strawbe/L01.snd",
    wrong_snd="/Effects/WS.snd",
    correct_drawing_pmd="/strawbe/LS.pmd",
    tip_snd="/Effects/Tips/TipS.snd",
)


def build_quiz_item(
    answer: str,
    correct_snd: str,
    wrong_snd: str,
    correct_drawing_pmd: str,
    tip_snd: str,
) -> QuizItem:
    """Build a quiz item, romanizing a SK answer to the robot's ASCII token."""
    return QuizItem(
        sk_answer_to_ascii(answer), correct_snd, wrong_snd, correct_drawing_pmd, tip_snd
    )


def format_quiz_step(quiz: QuizItem) -> str:
    """Render the exact read-only ``[C:x][a:…][b:…][c:…][e:…]`` .ias line."""
    return (
        "{[C:" + quiz.answer + "][a:" + quiz.correct_snd + "][b:" + quiz.wrong_snd
        + "][c:" + quiz.correct_drawing_pmd + "][e:" + quiz.tip_snd + "]}"
    )


def build_lesson(
    card_folder: str,
    index: int,
    prompt_snd: str | None,
    drawing_pmd: str | None,
    quizzes: tuple[QuizItem, ...],
) -> Lesson:
    """Assemble an immutable lesson from ordered quiz items."""
    return Lesson(card_folder, index, prompt_snd, drawing_pmd, tuple(quizzes))


def add_approved_clip_step(clip: ClipReview, path: str) -> str:
    """Gate a reviewed clip into a lesson; unapproved clips raise."""
    add_to_set(clip)
    return f"[P:{path}]"


def build_lesson_editor(*, quiz: QuizItem | None = None):
    """Slovak lesson/quiz editor with structured fields and a read-only preview."""
    from PySide6.QtWidgets import (
        QGroupBox, QLabel, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    )

    editor = QGroupBox("Editor lekcií / kvízov")
    layout = QVBoxLayout(editor)
    steps = QTreeWidget()
    steps.setColumnCount(2)
    steps.setHeaderLabels(("Krok", "Súbor"))
    steps.setAccessibleName("Kroky lekcie")
    for number, name, asset in (
        ("1", "Úvodný hlas", "S00.snd"),
        ("2", "Kreslenie", "S1.pmd"),
        ("3", "Kvíz: písmeno Š", "L01.snd"),
    ):
        steps.addTopLevelItem(QTreeWidgetItem((f"{number}. {name}", asset)))
    layout.addWidget(steps)

    if quiz is None:
        quiz = build_quiz_item("Š", **_DEFAULT_QUIZ)
    preview = QLabel(format_quiz_step(quiz))
    preview.setObjectName("quizPreview")
    preview.setWordWrap(True)
    preview.setAccessibleName("Náhľad generovaného .ias riadku")
    layout.addWidget(preview)
    for text in (
        "Otázka (hlas): ▶ „Povedz písmeno Š“",
        "Odpoveď (QR): C: s",
        "Správna [a]: L01.snd",
        "Nesprávna [b]: WS.snd",
        "Oprava [c]: LS.pmd",
        "Tip [e]: TipS.snd",
    ):
        layout.addWidget(QLabel(text))
    warning = QLabel(
        "Diakritika: „Š“ → odpoveď „s“ (bez diakritiky). "
        "HARDWARE_VALIDATION_PENDING — overte na fyzickom robote."
    )
    warning.setWordWrap(True)
    layout.addWidget(warning)
    return editor
