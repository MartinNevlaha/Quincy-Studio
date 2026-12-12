"""Localize an original drawing card into Slovak by reusing its binary assets.

A drawing card's ``.ias`` program and ``.pmd`` drawings are language-neutral:
the ``.ias`` is a fixed script of paths and the ``.pmd`` are motor angles. Only
the ``.snd`` clips carry spoken language. Localization therefore reuses the
original ``.ias`` and every ``.pmd`` byte-for-byte and replaces only the
``.snd`` clips with human-approved Slovak speech.

Shared firmware effects referenced by the card (``/Effects/NL.snd`` quiz
prompt, ``/Effects/WS.snd`` wrong answer, ``/Effects/Tips/Tip*.snd`` hints) are
localized too, so the card stays self-contained and its Slovak overlay wins
when assembled onto a base card.

HARDWARE_VALIDATION_PENDING: the reused ``.ias``/``.pmd`` and generated quiz
tokens must be confirmed on the physical robot before publication. This module
imports only the offline core; synthesis happens through the caller-supplied
approved clips or synthesizer, never at import time.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from quincy_formats import (
    Card,
    ContentSet,
    IasProgram,
    Lesson,
    QuizItem,
    build_manifest,
    parse_ias,
    serialize_ias,
    write_ias,
    write_snd,
)
from quincy_formats.errors import IasSyntaxError, QuincyError
from quincy_studio.audio import ClipReview, Synthesizer, add_to_set, to_snd_pcm
from quincy_studio.content.build import MissingApprovedClipError, _resolve_clip
from quincy_studio.qr.payload import format_payload

from .models import ReviewedClip

_IAS_FILENAME = "01.ias"


class OriginalCardError(QuincyError):
    """The supplied original card is missing a required asset."""

    def __init__(self, card: Path, detail: str) -> None:
        super().__init__(f"original card {card}: {detail}")


def _copy_asset(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())


def _lessons_from_program(program: IasProgram) -> tuple:
    """Recover lessons from a reused ``.ias`` program (metadata for the card).

    Every quiz block (a line carrying a ``C:`` token and ``a/b/c/e`` paths)
    becomes a :class:`QuizItem`; all quizzes on a card are grouped into one
    lesson, since the reused program already defines the real flow. This keeps
    the card's quiz answers visible and lets validation check they are ASCII.
    """
    quizzes: list[QuizItem] = []
    for line in program.lines:
        by_op = {instruction.op: instruction for instruction in line.instructions}
        if "C" not in by_op or not ({"a", "b", "c", "e"} & set(by_op)):
            continue
        quizzes.append(QuizItem(
            answer=by_op["C"].arg,
            correct_snd=by_op["a"].path or "",
            wrong_snd=by_op["b"].path or "",
            correct_drawing_pmd=by_op["c"].path or "",
            tip_snd=by_op["e"].path or "",
        ))
    if not quizzes:
        return ()
    # prompt_snd/drawing_pmd are left unspecified; the reused .ias defines flow.
    return (Lesson("", 0, None, None, tuple(quizzes)),)


def localize_original_card(
    original_card: Path,
    translations: dict[str, str],
    *,
    synthesizer: Synthesizer | None = None,
    approved_clips: dict[str, ClipReview | ReviewedClip] | None = None,
    language: str = "sk",
    staging_root: Path | None = None,
) -> ContentSet:
    """Build a Slovak :class:`ContentSet` from one original card.

    ``original_card`` is the path to the original card folder (its name becomes
    the 7-char folder, e.g. ``apple00``). ``translations`` maps SD-root-absolute
    ``.snd`` paths to Slovak speech text; it must cover every ``.snd`` the
    original ``.ias`` references (card clips and shared effects alike). Each
    path needs an entry in ``approved_clips`` (a human-approved
    :class:`ClipReview`, synthesized by ``synthesizer`` if no audio is present,
    or a :class:`ReviewedClip` carrying the approved PCM). The original ``.ias``
    and every ``.pmd`` are copied verbatim.
    """
    original_card = Path(original_card)
    folder = original_card.name
    ias_source = original_card / _IAS_FILENAME
    if not ias_source.is_file():
        raise OriginalCardError(original_card, f"missing '{_IAS_FILENAME}'")
    if not original_card.is_dir():
        raise OriginalCardError(original_card, "not a directory")

    root = Path(staging_root) if staging_root is not None else Path(
        tempfile.mkdtemp(prefix="quincy-localize-"))
    root.mkdir(parents=True, exist_ok=True)
    target_folder = root / folder

    # 1. Reuse the language-neutral binary assets byte-for-byte.
    _copy_asset(ias_source, target_folder / _IAS_FILENAME)
    for path in sorted(original_card.glob("*.pmd")):
        _copy_asset(path, target_folder / path.name)

    # 2. Replace every referenced .snd with approved Slovak speech.
    approvals = dict(approved_clips or {})
    missing = sorted(set(translations) - set(approvals))
    if missing:
        raise MissingApprovedClipError(
            missing[0], f"{len(missing)} clip(s) lack approval")
    clips: dict[str, object] = {}
    for path, text in translations.items():
        clip = _resolve_clip(path, text, approvals[path], synthesizer, language=language)
        target = root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        write_snd(target, clip)

    # 3. Reuse the original program verbatim and recover its lessons.
    try:
        program = parse_ias(ias_source.read_text(encoding="utf-8"), source_name=f"{folder}/{_IAS_FILENAME}")
        lessons = _lessons_from_program(program)
    except IasSyntaxError:
        # A malformed original .ias (e.g. a dropped brace, as in the shipped
        # zoo0000 card) must not block localization: the .ias is reused
        # byte-for-byte and quiz lessons are best-effort metadata only.
        program = IasProgram(f"{folder}/{_IAS_FILENAME}", (), False)
        lessons = ()
    card = Card(
        folder=folder,
        payload=format_payload("A", folder),
        program=serialize_ias(program),
        lessons=lessons,
        assets=tuple(sorted({
            f"/{folder}/{_IAS_FILENAME}",
            *(f"/{folder}/{p.name}" for p in original_card.glob("*.pmd")),
            *translations,
        })),
    )
    return ContentSet(
        language, root, (card,), build_manifest(root, language=language)
    )
