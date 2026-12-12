"""TDD tests for localizing an original drawing card into Slovak.

The localization reuses the original card's ``.ias`` program and ``.pmd``
drawings byte-for-byte (motor angles are language-neutral) and replaces only
the ``.snd`` clips with Slovak speech. HARDWARE_VALIDATION_PENDING: folder
acceptance, quiz tokens and reused motor angles must be confirmed on hardware.
These tests use only synthetic cards and ``tmp_path``; no GPU or SD card.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from quincy_formats import (
    PmdDrawing,
    PmdPoint,
    PmdSegment,
    SndClip,
    serialize_pmd,
    validate_content_set,
)
from quincy_studio.audio import ClipReview
from quincy_studio.content import localize_original_card
from quincy_studio.content.models import ReviewedClip

_PCM = b"\x11\x00" * 8


def _approved(path: str, pcm: bytes = _PCM) -> ReviewedClip:
    review = ClipReview(path)
    review.start_synthesis()
    review.mark_generated(engine="fake", model="fake")
    review.mark_listened()
    review.approve(timestamp="2026-12-09T00:00:00+00:00")
    return ReviewedClip(review, SndClip(path, pcm))


def _pmd(path: Path) -> None:
    path.write_bytes(serialize_pmd(
        PmdDrawing(str(path), (PmdSegment((PmdPoint(50.0, 120.0), PmdPoint(60.0, 130.0))),))
    ))


def _fake_apple_card(base: Path) -> Path:
    """A minimal apple00-style original card: intro + step + one quiz."""
    folder = base / "apple00"
    folder.mkdir(parents=True)
    (folder / "01.ias").write_text(
        "{[P:/apple00/S00.snd][B:]}\n"
        "{[P:/apple00/S01.snd][D:/apple00/S1.pmd][B:]}\n"
        "{[P:/Effects/NL.snd][C:a][a:/apple00/L01.snd]"
        "[b:/Effects/WS.snd][c:/apple00/LA.pmd][e:/Effects/Tips/TipA.snd]}\n",
        encoding="utf-8",
    )
    _pmd(folder / "S1.pmd")
    _pmd(folder / "LA.pmd")
    # Original English .snd (must be overwritten by Slovak translations).
    for name in ("S00.snd", "S01.snd", "L01.snd"):
        (folder / name).write_bytes(b"EN" * 8)
    return folder


# Card-relative + shared-effect .snd clips the IAS references.
_TRANSLATIONS = {
    "/apple00/S00.snd": "Ahoj, dnes sa naučíme nakresliť jablko.",
    "/apple00/S01.snd": "Najprv nakreslíme kruh.",
    "/apple00/L01.snd": "Správne, to je jablko.",
    "/Effects/NL.snd": "Ktoré je správne?",
    "/Effects/WS.snd": "To nie je správne, skús to znova.",
    "/Effects/Tips/TipA.snd": "Pozri sa pozorne na tvar.",
}


def _approved_map() -> dict[str, ReviewedClip]:
    return {path: _approved(path) for path in _TRANSLATIONS}


def test_localize_reuses_ias_and_pmd_verbatim_and_replaces_snd(tmp_path):
    card = _fake_apple_card(tmp_path / "original")
    dest = tmp_path / "SD_sk"
    dest.mkdir()

    result = localize_original_card(
        card, _TRANSLATIONS, approved_clips=_approved_map()
    )

    assert result.language == "sk"
    assert result.cards and result.cards[0].folder == "apple00"
    # .ias and .pmd are copied byte-for-byte (language-neutral).
    assert (result.staging_root / "apple00" / "01.ias").read_bytes() == (
        card / "01.ias").read_bytes()
    assert (result.staging_root / "apple00" / "S1.pmd").read_bytes() == (
        card / "S1.pmd").read_bytes()
    assert (result.staging_root / "apple00" / "LA.pmd").read_bytes() == (
        card / "LA.pmd").read_bytes()
    # .snd clips are replaced with the approved Slovak PCM.
    assert (result.staging_root / "apple00" / "S00.snd").read_bytes() == _PCM
    assert (result.staging_root / "Effects" / "NL.snd").read_bytes() == _PCM
    assert (result.staging_root / "Effects" / "Tips" / "TipA.snd").read_bytes() == _PCM
    # Original English audio is gone.
    assert (result.staging_root / "apple00" / "S00.snd").read_bytes() != b"EN" * 8
    # No hard errors; a lone card carries no root Version.txt (the base image
    # supplies it during build_complete_sd_image), so VERSION_TXT_MISSING is ok.
    assert validate_content_set(result).ok


def test_localize_lessons_are_parsed_from_original_quiz_blocks(tmp_path):
    card = _fake_apple_card(tmp_path / "original")
    result = localize_original_card(card, _TRANSLATIONS, approved_clips=_approved_map())

    lessons = result.cards[0].lessons
    quizzes = [quiz for lesson in lessons for quiz in lesson.quiz]
    assert len(quizzes) == 1
    assert quizzes[0].answer == "a"                 # ASCII token, maps to TipA
    assert quizzes[0].correct_drawing_pmd == "/apple00/LA.pmd"
    assert quizzes[0].tip_snd == "/Effects/Tips/TipA.snd"


def test_localize_requires_approval_for_every_referenced_clip(tmp_path):
    card = _fake_apple_card(tmp_path / "original")
    partial = {"/apple00/S00.snd": _approved("/apple00/S00.snd")}  # missing the rest

    with pytest.raises(Exception) as exc:
        localize_original_card(card, _TRANSLATIONS, approved_clips=partial)
    assert "approval" in str(exc.value).lower() or "clip" in str(exc.value).lower()


def test_localize_missing_original_ias_is_a_clear_error(tmp_path):
    empty = tmp_path / "empty00"
    empty.mkdir()
    with pytest.raises(Exception) as exc:
        localize_original_card(empty, {}, approved_clips={})
    assert "01.ias" in str(exc.value)


def test_localize_tolerates_unterminated_ias_line(tmp_path):
    """A dropped closing brace in the original .ias (as in the shipped
    zoo0000 card) must not block localization: the .ias is reused
    byte-for-byte and quiz lessons are best-effort metadata only."""
    folder = tmp_path / "zoo0000"
    folder.mkdir(parents=True)
    (folder / "01.ias").write_text(
        "{[P:/zoo0000/S01.snd][D:/zoo0000/S1.pmd]}\n"
        "{[P:/zoo0000/S02.snd]\n"  # unterminated: missing closing '}'
        "{[P:/Effects/NL.snd][C:a][a:/zoo0000/L01.snd]"
        "[b:/Effects/WS.snd][c:/zoo0000/LA.pmd][e:/Effects/Tips/TipA.snd]}\n",
        encoding="utf-8",
    )
    _pmd(folder / "S1.pmd")
    _pmd(folder / "LA.pmd")
    for name in ("S01.snd", "S02.snd", "L01.snd"):
        (folder / name).write_bytes(b"EN" * 8)
    translations = {
        "/zoo0000/S01.snd": "Prvý krok.",
        "/zoo0000/S02.snd": "Druhý krok.",
        "/zoo0000/L01.snd": "Správne, to je zoo.",
        "/Effects/NL.snd": "Ktoré je správne?",
        "/Effects/WS.snd": "To nie je správne, skús to znova.",
        "/Effects/Tips/TipA.snd": "Pozri sa pozorne na tvar.",
    }
    approved = {path: _approved(path) for path in translations}

    result = localize_original_card(folder, translations, approved_clips=approved)

    # The malformed .ias is still reused byte-for-byte (localization never
    # rewrites the drawing program; a dropped brace is the source's own state).
    assert (result.staging_root / "zoo0000" / "01.ias").read_bytes() == (
        folder / "01.ias").read_bytes()
    # Lessons are best-effort: nothing recoverable from the broken program.
    quizzes = [quiz for lesson in result.cards[0].lessons for quiz in lesson.quiz]
    assert quizzes == []
    # Localization itself adds no problems: the only hard issue is the source's
    # own pre-existing IAS_SYNTAX error on the reused program (the firmware
    # tolerates it; our strict validator reports it faithfully).
    codes = {i.code for i in validate_content_set(result).issues if i.severity == "error"}
    assert codes == {"IAS_SYNTAX"}
