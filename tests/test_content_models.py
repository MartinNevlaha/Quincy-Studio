"""Content project models and the human-editable script inventory (TDD).

Robot-facing behaviour is HARDWARE_VALIDATION_PENDING; these tests cover only
the offline authoring contracts.
"""
from __future__ import annotations

import json
from dataclasses import FrozenInstanceError

import pytest

from quincy_formats import QrPayloadError, SndClip
from quincy_studio.audio import ClipReview
from quincy_studio.content import UnknownScriptError, load_scripts, script_path
from quincy_studio.content.models import (
    AudioScript,
    ContentCategory,
    ContentProject,
    ReviewedClip,
)


def _review(clip_id: str, *, approved: bool = False) -> ClipReview:
    review = ClipReview(clip_id)
    review.start_synthesis()
    review.mark_generated(engine="fake", model="fake-model")
    if approved:
        review.mark_listened()
        review.approve(timestamp="2026-11-27T00:00:00+00:00")
    return review


def test_content_project_rejects_folder_that_is_not_seven_ascii_characters():
    with pytest.raises(QrPayloadError):
        ContentProject("sk", ContentCategory.ENGLISH, "englongg", "T", "T", ())


def test_content_project_rejects_unsupported_language():
    with pytest.raises(ValueError):
        ContentProject("de", ContentCategory.ENGLISH, "eng0000", "T", "T", ())


def test_content_project_normalizes_category_and_keeps_fields_frozen():
    project = ContentProject("sk", "english", "eng0000", "Angličtina", "English", ())

    assert project.category is ContentCategory.ENGLISH
    assert project.card_folder == "eng0000"
    assert project.title_sk == "Angličtina"
    with pytest.raises(FrozenInstanceError):
        project.title_sk = "Zmena"


def test_audio_script_stringifies_as_tts_input_text():
    script = AudioScript("Á, á, Č, č", language="sk")

    assert str(script) == "Á, á, Č, č"
    assert script.language == "sk"


def test_reviewed_clip_keeps_review_and_pcm_together():
    review = _review("S00.snd", approved=True)
    audio = SndClip("S00.snd", b"\x00\x00" * 8)

    held = ReviewedClip(review, audio)

    assert held.review is review
    assert held.audio is audio


def test_script_inventory_files_are_valid_utf8_with_slovak_diacritics():
    directory = script_path("sk_alphabet").parent
    names = {path.name for path in directory.glob("*.json")}
    assert {"sk_alphabet.json", "math.json", "english.json", "fairy_tales.json"} <= names
    for path in sorted(directory.glob("*.json")):
        rows = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(rows, list) and rows
        assert all(isinstance(row, dict) for row in rows)
    alphabet = json.loads(script_path("sk_alphabet").read_text(encoding="utf-8"))
    assert any(any(ord(char) > 127 for char in row["letter"]) for row in alphabet)
    assert all(row["prompt_sk"] and row["prompt_en"] for row in alphabet)


def test_script_inventory_math_and_fairy_tales_keep_answers_and_branch_targets():
    math = json.loads(script_path("math").read_text(encoding="utf-8"))
    assert all(len(row["answer"]) == 1 and row["answer"].isdigit() for row in math)
    tales = json.loads(script_path("fairy_tales").read_text(encoding="utf-8"))
    assert all(len(chapter["branches"]) == 2 for chapter in tales)
    assert all(
        branch["answer"].isascii() and isinstance(branch["next_step"], int)
        for chapter in tales
        for branch in chapter["branches"]
    )


def test_load_scripts_unknown_name_raises_lookup_error():
    with pytest.raises(UnknownScriptError):
        load_scripts("neexistuje")


def test_load_scripts_rejects_malformed_inventory(tmp_path):
    (tmp_path / "bad.json").write_text('{"not": "a list"}', encoding="utf-8")

    with pytest.raises(ValueError):
        load_scripts("bad", scripts_dir=tmp_path)


def test_load_scripts_returns_fresh_data_each_call():
    first = load_scripts("math")
    first.clear()

    assert load_scripts("math")
