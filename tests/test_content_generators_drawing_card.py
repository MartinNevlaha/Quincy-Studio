"""TDD test for generate_drawing_card: a drawing card with a caller-chosen
folder/title/text, reusing the existing lesson/quiz assembly."""
from __future__ import annotations

from quincy_formats import PmdPoint, PmdSegment
from quincy_studio.authoring.knowledge import CATEGORIES
from quincy_studio.authoring.text_gen import build_card_text
from quincy_studio.content.generators import generate_drawing_card


def _cat():
    return next(c for c in CATEGORIES if c.key == "cat")


def test_generates_card_with_caller_folder_and_title():
    seg = PmdSegment((PmdPoint(50.0, 120.0), PmdPoint(60.0, 130.0)))
    proj = generate_drawing_card(
        _cat(), [seg], folder="cat0000", title_sk="Mačka", text=build_card_text(_cat())
    )
    assert proj.card_folder == "cat0000"
    assert proj.title_sk == "Mačka"
    assert proj.language == "sk"
    assert len(proj.lesson_specs) == 1


def test_quiz_uses_the_given_riddle_and_answer():
    seg = PmdSegment((PmdPoint(50.0, 120.0), PmdPoint(60.0, 130.0)))
    proj = generate_drawing_card(
        _cat(), [seg], folder="cat0000", title_sk="Mačka", text=build_card_text(_cat())
    )
    quiz = proj.lesson_specs[0].quizzes[0]
    assert quiz.prompt_sk == _cat().riddle_sk
    assert quiz.correct_sk == _cat().riddle_answer_sk
