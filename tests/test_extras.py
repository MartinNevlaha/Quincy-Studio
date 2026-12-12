"""Christmas pack and personalized greetings/praise (TDD, HVP).

All robot-facing effects (romanized answers, folders, drawn geometry) remain
HARDWARE_VALIDATION_PENDING; only the offline declarations are verified here.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from quincy_formats import ContentSet, SndClip, validate_content_set
from quincy_studio.audio import ClipReview
from quincy_studio.content import build_content, required_clip_paths
from quincy_studio.content.extras import (
    GREETING_TEMPLATES,
    PRAISE_TEMPLATES,
    generate_christmas_pack,
    greeting_templates,
    personalize,
    personalized_card_id,
    praise_templates,
)
from quincy_studio.content.models import ContentCategory, ReviewedClip
from quincy_studio.content.scripts import script_path
from quincy_studio.qr.payload import format_payload, sk_answer_to_ascii

_PCM = b"\x00\x00" * 16


def _approved(paths) -> dict[str, ReviewedClip]:
    approvals: dict[str, ReviewedClip] = {}
    for path in paths:
        review = ClipReview(path)
        review.start_synthesis()
        review.mark_generated(engine="fake", model="fake-model")
        review.mark_listened()
        review.approve(timestamp="2026-11-27T00:00:00+00:00")
        approvals[path] = ReviewedClip(review, SndClip(path, _PCM))
    return approvals


def _assert_bilingual(node: object, path: str = "root") -> None:
    """Every ``*_sk`` field in the script has a non-empty ``*_en`` counterpart."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key.endswith("_sk"):
                english = node.get(key.replace("_sk", "_en"))
                assert isinstance(english, str) and english.strip(), (
                    f"{path}: missing EN equivalent for {key}"
                )
            _assert_bilingual(value, f"{path}.{key}")
    elif isinstance(node, list):
        for index, item in enumerate(node):
            _assert_bilingual(item, f"{path}[{index}]")


def test_generate_christmas_pack_uses_seven_char_folder_and_ascii_answers():
    project = generate_christmas_pack()

    assert isinstance(project.category, ContentCategory)
    assert len(project.card_folder) == 7
    assert format_payload("A", project.card_folder).value == project.card_folder
    assert len(project.lesson_specs) == 3
    answers = [quiz.answer for lesson in project.lesson_specs for quiz in lesson.quizzes]
    assert answers == ["v", "s", "s"]
    assert all(len(answer) == 1 and answer.isascii() for answer in answers)
    assert "Vianoce" in project.title_sk
    assert "Christmas" in project.title_en
    assert all(
        lesson.prompt and lesson.steps and all(step.prompt for step in lesson.steps)
        for lesson in project.lesson_specs
    )


def test_generate_christmas_pack_builds_valid_content_set(tmp_path: Path):
    project = generate_christmas_pack()

    content = build_content(
        project, approved_clips=_approved(required_clip_paths(project)), staging_root=tmp_path
    )

    assert isinstance(content, ContentSet)
    assert (tmp_path / project.card_folder / "01.ias").is_file()
    report = validate_content_set(content)
    assert report.ok, report.issues
    assert not [issue for issue in report.issues if issue.severity == "error"]


def test_christmas_script_is_original_bilingual_slovak_inventory():
    path = script_path("christmas")
    assert path.name == "christmas.json"
    rows = path.read_text(encoding="utf-8")
    assert "Vianočný stromček" in rows and "Snehulák" in rows and "Šťastné" in rows
    data = json.loads(rows)
    _assert_bilingual(data)

    raw_answers = [lesson["quiz"]["answer"] for lesson in data]
    assert "Š" in raw_answers, "diacritic answer must be romanized by the generator"
    assert sk_answer_to_ascii("Š") == "s"


def test_personalize_preserves_slovak_diacritics_in_name():
    assert personalize("Skvelá práca, {name}!", "Ľuboš") == "Skvelá práca, Ľuboš!"
    assert personalize("Ďakujeme, {name}.", "Žaneta") == "Ďakujeme, Žaneta."


def test_personalize_rejects_empty_name():
    with pytest.raises(ValueError, match="name"):
        personalize("Skvelá práca, {name}!", "   ")


def test_personalize_supports_english_and_rejects_unknown_language():
    assert personalize("Well done, {name}!", "Ana", language="en") == "Well done, Ana!"
    with pytest.raises(ValueError, match="language"):
        personalize("Skvelá práca, {name}!", "Ana", language="de")


def test_praise_templates_are_bilingual_wholesome_and_immutable():
    assert praise_templates() == PRAISE_TEMPLATES["sk"]
    assert isinstance(PRAISE_TEMPLATES["sk"], tuple)
    assert set(PRAISE_TEMPLATES) >= {"sk", "en"}
    for language, templates in PRAISE_TEMPLATES.items():
        assert templates, f"no {language} praise templates"
        for text in templates:
            assert "{name}" in text
            assert not any(word in text.casefold() for word in ("hlup", "idiot", "stupid"))
    with pytest.raises(TypeError):
        PRAISE_TEMPLATES["sk"][0] = "zmena"  # type: ignore[index]


def test_greeting_templates_have_english_equivalents():
    assert greeting_templates() == GREETING_TEMPLATES["sk"]
    assert greeting_templates(language="en") == GREETING_TEMPLATES["en"]
    assert set(GREETING_TEMPLATES) >= {"sk", "en"}
    assert all("{name}" in text for text in GREETING_TEMPLATES["en"])


def test_personalized_card_id_is_seven_ascii_alphanumeric_chars():
    for name, expected in (("Ľuboš", "lubos00"), ("Žaneta Kováčová", "zanetak")):
        card_id = personalized_card_id(name)
        assert card_id == expected
        assert len(card_id) == 7
        assert format_payload("A", card_id).value == card_id


def test_personalized_card_id_rejects_empty_or_unromanizable_names():
    for name in ("", "   ", "世界"):
        with pytest.raises(ValueError, match="name"):
            personalized_card_id(name)
