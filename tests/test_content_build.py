"""build_content assembly, approval gate, IAS grammar and staged assets (TDD).

HARDWARE_VALIDATION_PENDING: generated IAS quiz lines, romanized ``!B`` answer
tokens and motor angles must be checked on the physical robot before use.
"""
from __future__ import annotations

import pytest

from quincy_formats import (
    ContentSet,
    PmdDrawing,
    PmdPoint,
    PmdSegment,
    SndClip,
    parse_ias,
    read_pmd,
    read_snd,
    validate_content_set,
)
from quincy_studio.audio import AudioBuffer, ClipReview, ClipState, UnapprovedClipError
from quincy_studio.content import build_content, required_clip_paths
from quincy_studio.content.build import MissingApprovedClipError
from quincy_studio.content.generators import (
    generate_drawing,
    generate_english,
    generate_fairy_tales,
    generate_mathematics,
    generate_slovak_alphabet,
)
from quincy_studio.content.models import ReviewedClip

_PCM = b"\x00\x00" * 16


def _sample_drawing(segments: int = 3) -> PmdDrawing:
    return PmdDrawing("sample.pmd", tuple(
        PmdSegment((PmdPoint(40.0 + index, 120.0), PmdPoint(60.0 + index, 130.0)))
        for index in range(segments)
    ))


def _reviews(paths, *, pcm: bytes = _PCM) -> dict[str, ClipReview]:
    result: dict[str, ClipReview] = {}
    for path in paths:
        review = ClipReview(path)
        review.start_synthesis()
        review.mark_generated(engine="fake", model="fake-model")
        review.mark_listened()
        review.approve(timestamp="2026-11-27T00:00:00+00:00")
        result[path] = review
    return result


def _clips(paths, *, pcm: bytes = _PCM) -> dict[str, ReviewedClip]:
    return {
        path: ReviewedClip(review, SndClip(path, pcm))
        for path, review in _reviews(paths).items()
    }


def _unapproved(path: str) -> ReviewedClip:
    review = ClipReview(path)
    review.start_synthesis()
    review.mark_generated(engine="fake", model="fake-model")
    return ReviewedClip(review, SndClip(path, _PCM))


class _FakeSynth:
    name = "fake-tts"

    def __init__(self, pcm: bytes) -> None:
        self.pcm = pcm

    def synthesize(self, text, *, voice, language="sk"):
        assert isinstance(text, str) and text
        return AudioBuffer(self.pcm, 16000, channels=1, sample_width=2)

    def available(self) -> bool:
        return True


def test_build_content_rejects_unapproved_clip(tmp_path):
    project = generate_english()
    paths = required_clip_paths(project)
    approvals = _clips(paths)
    approvals[paths[0]] = _unapproved(paths[0])

    with pytest.raises(UnapprovedClipError):
        build_content(project, approved_clips=approvals, staging_root=tmp_path)


def test_build_content_rejects_missing_approval(tmp_path):
    project = generate_english()
    paths = required_clip_paths(project)

    with pytest.raises(MissingApprovedClipError):
        build_content(project, approved_clips=_clips(paths[:-1]), staging_root=tmp_path)


def test_build_content_review_without_audio_requires_synthesizer(tmp_path):
    project = generate_english()
    paths = required_clip_paths(project)

    with pytest.raises(MissingApprovedClipError):
        build_content(project, approved_clips=_reviews(paths), staging_root=tmp_path)


def test_build_content_slovak_alphabet_is_valid_and_ascii(tmp_path):
    project = generate_slovak_alphabet()

    result = build_content(
        project, approved_clips=_clips(required_clip_paths(project)), staging_root=tmp_path
    )

    assert isinstance(result, ContentSet)
    assert len(result.cards) == 1
    assert len(result.cards[0].folder) == 7
    assert parse_ias(result.cards[0].program, source_name="01.ias").lines
    assert all(
        quiz.answer.isascii()
        for card in result.cards
        for lesson in card.lessons
        for quiz in lesson.quiz
    )
    assert validate_content_set(result).issues == ()


def test_build_content_slovak_quiz_tips_follow_uppercase_convention(tmp_path):
    """Firmware maps a lowercase C: token to an UPPERCASE tip file (apple00: C:a -> TipA)."""
    project = generate_slovak_alphabet()

    result = build_content(
        project, approved_clips=_clips(required_clip_paths(project)), staging_root=tmp_path
    )

    quizzes = [
        quiz
        for card in result.cards
        for lesson in card.lessons
        for quiz in lesson.quiz
    ]
    assert quizzes
    for quiz in quizzes:
        assert quiz.tip_snd == f"/Effects/Tips/Tip{quiz.answer.upper()}.snd"
    tip_files = sorted(p.name for p in (tmp_path / "Effects" / "Tips").iterdir())
    assert tip_files
    assert all(name[3:4].isupper() for name in tip_files)
    assert not any(name[3:4].islower() for name in tip_files)


@pytest.mark.parametrize(
    "name,project",
    [
        ("alphabet", generate_slovak_alphabet()),
        ("math", generate_mathematics()),
        ("english", generate_english()),
        ("drawing", generate_drawing(_sample_drawing(2))),
        ("fairy", generate_fairy_tales()),
    ],
    ids=["alphabet", "math", "english", "drawing", "fairy"],
)
def test_build_content_for_each_category_is_clean(tmp_path, name, project):
    result = build_content(
        project, approved_clips=_clips(required_clip_paths(project)), staging_root=tmp_path
    )

    report = validate_content_set(result)
    assert report.ok and report.issues == (), (name, report.issues)
    assert (tmp_path / "Version.txt").is_file()
    for asset in result.cards[0].assets:
        assert (tmp_path / asset.lstrip("/")).is_file()
    on_disk = {path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*") if path.is_file()}
    assert set(result.manifest.entries) == on_disk


def test_build_content_writes_drawing_assets_from_supplied_drawing(tmp_path):
    drawing = _sample_drawing(3)
    project = generate_drawing(drawing)
    result = build_content(
        project, approved_clips=_clips(required_clip_paths(project)), staging_root=tmp_path
    )

    pmd_paths = [asset for asset in result.cards[0].assets if asset.endswith(".pmd")]
    assert len(pmd_paths) >= 3
    assert all(read_pmd(tmp_path / path.lstrip("/")).segments for path in pmd_paths)


def test_build_content_with_synthesizer_uses_generated_audio_and_gates(tmp_path):
    project = generate_english()
    paths = required_clip_paths(project)
    pcm = b"\x01\x00" * 8
    reviews = _reviews(paths)

    result = build_content(
        project, _FakeSynth(pcm), approved_clips=reviews, staging_root=tmp_path
    )

    assert read_snd(tmp_path / paths[0].lstrip("/")).pcm == b"\x00\x08" * 8
    assert all(review.state is ClipState.V_SADE for review in reviews.values())
    assert validate_content_set(result).issues == ()


def test_build_content_with_synthesizer_rejects_unapproved_review(tmp_path):
    project = generate_english()
    paths = required_clip_paths(project)
    reviews = _reviews(paths)
    fresh = ClipReview(paths[1])
    fresh.start_synthesis()
    fresh.mark_generated(engine="fake", model="fake-model")
    reviews[paths[1]] = fresh

    with pytest.raises(UnapprovedClipError):
        build_content(
            project, _FakeSynth(_PCM), approved_clips=reviews, staging_root=tmp_path
        )


def test_build_content_fairy_tale_ias_has_one_quiz_line_per_chapter(tmp_path):
    project = generate_fairy_tales()
    result = build_content(
        project, approved_clips=_clips(required_clip_paths(project)), staging_root=tmp_path
    )

    program = parse_ias(result.cards[0].program, source_name="01.ias")
    quiz_lines = [
        line for line in program.lines if any(instruction.op == "C" for instruction in line.instructions)
    ]
    expected = sum(len(lesson.quiz) for lesson in result.cards[0].lessons)
    assert len(quiz_lines) == expected
