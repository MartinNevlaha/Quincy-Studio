"""Generator declarations for the five SK content categories (TDD).

All robot-facing learning outcomes are HARDWARE_VALIDATION_PENDING; these
tests verify the offline, human-editable declarations only.
"""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment
from quincy_studio.content.generators import (
    generate_drawing,
    generate_english,
    generate_english_content,
    generate_fairy_tales,
    generate_mathematics,
    generate_slovak_alphabet,
)
from quincy_studio.content.models import ContentCategory


def _sample_drawing(segments: int = 3) -> PmdDrawing:
    return PmdDrawing("sample.pmd", tuple(
        PmdSegment((PmdPoint(40.0 + index, 120.0), PmdPoint(60.0 + index, 130.0)))
        for index in range(segments)
    ))


def test_generate_slovak_alphabet_romanizes_all_diacritic_answers():
    project = generate_slovak_alphabet()

    assert project.category is ContentCategory.SLOVAK_ALPHABET
    assert len(project.card_folder) == 7
    assert len(project.lesson_specs) == 5
    answers = [quiz.answer for lesson in project.lesson_specs for quiz in lesson.quizzes]
    assert answers == ["a", "c", "l", "s", "z"]
    assert all(answer.isascii() for answer in answers)


def test_generate_mathematics_uses_single_ascii_digit_answers():
    project = generate_mathematics()

    assert project.category is ContentCategory.MATHEMATICS
    assert len(project.card_folder) == 7
    assert len(project.lesson_specs) == 4
    answers = [quiz.answer for lesson in project.lesson_specs for quiz in lesson.quizzes]
    assert answers == ["2", "4", "6", "9"]
    assert all(len(answer) == 1 and answer.isdigit() for answer in answers)
    assert any(any(ord(char) > 127 for char in lesson.prompt) for lesson in project.lesson_specs)


def test_generate_english_uses_ascii_letter_answers():
    project = generate_english()

    assert project.category is ContentCategory.ENGLISH
    assert len(project.card_folder) == 7
    assert len(project.lesson_specs) == 4
    answers = [quiz.answer for lesson in project.lesson_specs for quiz in lesson.quizzes]
    assert answers == ["c", "d", "s", "f"]
    assert all(answer.isascii() and answer.isalpha() for answer in answers)


def test_generate_english_content_is_explicitly_tagged_english():
    project = generate_english_content()

    assert project.language == "en"
    assert project.category is ContentCategory.ENGLISH
    assert [quiz.answer for lesson in project.lesson_specs for quiz in lesson.quizzes] == [
        "c", "d", "s", "f"
    ]


def test_generate_drawing_splits_supplied_drawing_into_ordered_steps():
    drawing = _sample_drawing(3)
    project = generate_drawing(drawing)

    assert project.category is ContentCategory.DRAWING
    assert len(project.card_folder) == 7
    assert len(project.lesson_specs) == 1
    lesson = project.lesson_specs[0]
    assert len(lesson.steps) == 3
    assert [step.drawing for step in lesson.steps] == list(drawing.segments)
    assert all(step.prompt for step in lesson.steps)


def test_generate_fairy_tales_has_two_branches_per_chapter_with_valid_targets():
    project = generate_fairy_tales()

    assert project.category is ContentCategory.FAIRY_TALES
    assert len(project.card_folder) == 7
    assert len(project.lesson_specs) == 3
    count = len(project.lesson_specs)
    for position, lesson in enumerate(project.lesson_specs):
        assert len(lesson.branches) == 2
        assert {branch.answer for branch in lesson.branches} == {"a", "b"}
        assert all(branch.answer.isascii() for branch in lesson.branches)
        assert all(0 <= branch.next_step < count for branch in lesson.branches)
        assert any(branch.next_step != position for branch in lesson.branches)
        assert all(branch.label_sk and branch.label_en for branch in lesson.branches)


def test_generated_lesson_specs_are_frozen():
    project = generate_english()

    with pytest.raises(FrozenInstanceError):
        project.lesson_specs[0].prompt = "Zmena"
