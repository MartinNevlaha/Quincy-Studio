"""Lesson/quiz model purity, approval gate and offscreen GUI smoke tests.

The model tests run everywhere; Qt smoke tests skip when PySide6 is absent so
the headless suite stays green.
"""
from __future__ import annotations

import os

import pytest

from quincy_formats import Lesson, QuizItem, UnromanizableAnswerError, parse_ias
from quincy_studio.audio import ClipReview, ClipState, UnapprovedClipError
from quincy_studio.gui.lesson_editor import (
    add_approved_clip_step,
    build_lesson,
    build_quiz_item,
    format_quiz_step,
)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_QUIZ_KWARGS = dict(
    correct_snd="/strawbe/L01.snd",
    wrong_snd="/Effects/WS.snd",
    correct_drawing_pmd="/strawbe/LS.pmd",
    tip_snd="/Effects/Tips/TipS.snd",
)


# --------------------------------------------------------------------------- #
# lesson model + approval gate — pure, always runs
# --------------------------------------------------------------------------- #
def test_build_quiz_item_romanizes_diacritic_answer():
    quiz = build_quiz_item("Š", **_QUIZ_KWARGS)

    assert quiz == QuizItem(answer="s", **_QUIZ_KWARGS)


def test_build_quiz_item_preserves_ascii_token():
    quiz = build_quiz_item("#", **_QUIZ_KWARGS)

    assert quiz.answer == "#"


def test_build_quiz_item_unromanizable_answer_raises():
    with pytest.raises(UnromanizableAnswerError):
        build_quiz_item("Ω", **_QUIZ_KWARGS)


def test_format_quiz_step_emits_all_five_ops_in_order():
    quiz = QuizItem(answer="s", **_QUIZ_KWARGS)

    assert format_quiz_step(quiz) == (
        "{[C:s][a:/strawbe/L01.snd][b:/Effects/WS.snd]"
        "[c:/strawbe/LS.pmd][e:/Effects/Tips/TipS.snd]}"
    )


def test_format_quiz_step_is_valid_ias_grammar():
    quiz = QuizItem(answer="s", **_QUIZ_KWARGS)

    program = parse_ias(format_quiz_step(quiz), source_name="L01.ias")

    assert [instruction.op for instruction in program.lines[0].instructions] == [
        "C", "a", "b", "c", "e"
    ]


def test_build_lesson_keeps_quiz_order_and_frozen_model():
    quizzes = (
        QuizItem(answer="s", **_QUIZ_KWARGS),
        QuizItem(answer="č", **_QUIZ_KWARGS),
    )

    lesson = build_lesson("strawbe", 3, "/strawbe/S03.snd", "/strawbe/S3.pmd", quizzes)

    assert isinstance(lesson, Lesson)
    assert lesson.quiz == quizzes
    assert lesson.index == 3


def _generated_clip() -> ClipReview:
    clip = ClipReview("L01.snd")
    clip.start_synthesis()
    clip.mark_generated(engine="omni_voice", model="mock-model")
    return clip


def test_add_approved_clip_step_rejects_unapproved_and_listened_clips():
    clip = _generated_clip()

    with pytest.raises(UnapprovedClipError):
        add_approved_clip_step(clip, "/strawbe/L01.snd")

    clip.mark_listened()
    with pytest.raises(UnapprovedClipError):
        add_approved_clip_step(clip, "/strawbe/L01.snd")
    assert clip.state is ClipState.POCUVANE


def test_add_approved_clip_step_succeeds_only_after_approval():
    clip = _generated_clip()
    clip.mark_listened()
    clip.approve(timestamp="2026-11-27T00:00:00+00:00")

    assert add_approved_clip_step(clip, "/strawbe/L01.snd") == "[P:/strawbe/L01.snd]"
    assert clip.state is ClipState.V_SADE
    with pytest.raises(UnapprovedClipError):
        add_approved_clip_step(clip, "/strawbe/L01.snd")


# --------------------------------------------------------------------------- #
# GUI smoke — skipped when PySide6 is absent
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def qt_app():
    pytest.importorskip("PySide6", reason="PySide6 is an optional [gui] extra")
    from quincy_studio.gui.app import create_app

    return create_app([])


def test_build_lesson_editor_offscreen_shows_quiz_preview_and_slovak_labels(qt_app):
    from PySide6.QtWidgets import QLabel

    from quincy_studio.gui.widgets import build_lesson_editor

    editor = build_lesson_editor()
    labels = [label.text() for label in editor.findChildren(QLabel)]
    joined = " ".join(labels)

    assert "Editor lekcií" in editor.title()
    assert any("[C:" in text and "[a:" in text for text in labels)
    assert any("[b:" in text and "[c:" in text and "[e:" in text for text in labels)
    assert "Odpoveď (QR)" in joined
    assert "HARDWARE_VALIDATION_PENDING" in joined


def test_build_voice_editor_offscreen_gate_disables_add_until_approved(qt_app):
    from PySide6.QtWidgets import QPushButton

    from quincy_studio.gui.widgets import build_voice_editor

    editor = build_voice_editor()
    buttons = {button.objectName(): button for button in editor.findChildren(QPushButton)}

    assert not buttons["voice_add"].isEnabled()
    buttons["voice_synthesize"].click()
    assert not buttons["voice_add"].isEnabled()
    buttons["voice_listen"].click()
    assert not buttons["voice_add"].isEnabled()
    buttons["voice_approve"].click()
    assert buttons["voice_add"].isEnabled()
    buttons["voice_add"].click()
    assert not buttons["voice_add"].isEnabled()
