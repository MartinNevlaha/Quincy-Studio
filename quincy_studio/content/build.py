"""Assemble a staged :class:`ContentSet` from a :class:`ContentProject`.

Only audio that passed the :class:`ClipReview` listening gate enters a set.
HARDWARE_VALIDATION_PENDING: generated folders, quiz tokens, IAS lines and
motor angles must be validated on the physical robot before publication.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from quincy_formats import (
    Card,
    ContentSet,
    IasProgram,
    Lesson,
    PmdDrawing,
    PmdPoint,
    PmdSegment,
    QuizItem,
    SndClip,
    build_manifest,
    parse_ias,
    serialize_ias,
    write_ias,
    write_pmd,
    write_snd,
)
from quincy_formats.errors import QuincyError
from quincy_formats.snd import ensure_robot_snd, pcm16_to_snd
from quincy_studio.audio import ClipReview, Synthesizer, add_to_set, to_snd_pcm
from quincy_studio.gui.lesson_editor import build_lesson, build_quiz_item, format_quiz_step
from quincy_studio.qr.payload import format_payload

from .models import ContentProject, LessonSpec, ReviewedClip

_WRONG_SND = "/Effects/WS.snd"
_WRONG_TEXT = "To nie je správne, skús to znova."
_DEFAULT_DRAWING = PmdDrawing(
    "default.pmd", (PmdSegment((PmdPoint(60.0, 120.0), PmdPoint(70.0, 130.0))),)
)


class MissingApprovedClipError(QuincyError):
    """A referenced ``.snd`` has no human-approved clip available."""

    def __init__(self, path: str, detail: str = "no approved clip supplied") -> None:
        self.path = path
        super().__init__(f"{path}: {detail}")


@dataclass(frozen=True, slots=True)
class ContentPlan:
    """Pure, materialization-free description of one card program."""

    program: IasProgram
    audio_texts: dict[str, str]
    drawings: dict[str, PmdDrawing]
    lessons: tuple[Lesson, ...]


def _wrap(blocks: str) -> str:
    return "{" + blocks + "}"


def _quiz_drawing(spec: LessonSpec) -> PmdDrawing:
    source = spec.drawing
    if source is not None and source.segments:
        return PmdDrawing(source.source, (source.segments[0],))
    return _DEFAULT_DRAWING


def _as_drawing(value: PmdDrawing | PmdSegment) -> PmdDrawing:
    """Normalize a whole drawing or a single supplied segment to a PMD file."""
    if isinstance(value, PmdDrawing):
        return value
    return PmdDrawing(None, (value,))


def _plan_steps(
    folder: str, index: int, spec: LessonSpec,
    lines: list[str], audio: dict[str, str], drawings: dict[str, PmdDrawing],
) -> str | None:
    first: str | None = None
    for step_index, step in enumerate(spec.steps):
        blocks = ""
        if step.prompt is not None:
            sound = f"/{folder}/L{index}S{step_index}.snd"
            audio[sound] = step.prompt
            blocks = f"[P:{sound}]"
        if step.drawing is not None:
            pmd = f"/{folder}/L{index}D{step_index}.pmd"
            drawings[pmd] = _as_drawing(step.drawing)
            blocks += f"[D:{pmd}]"
            if first is None:
                first = pmd
        if not blocks:
            raise ValueError("a lesson step requires narration or a drawing")
        lines.append(_wrap(blocks + ("[B:]" if step.prompt is not None else "")))
    return first


def _plan_quizzes(
    folder: str, index: int, spec: LessonSpec,
    lines: list[str], audio: dict[str, str], drawings: dict[str, PmdDrawing],
) -> tuple[QuizItem, ...]:
    if spec.prompt is not None:
        intro = f"/{folder}/L{index}I.snd"
        audio[intro] = spec.prompt
        audio[_WRONG_SND] = _WRONG_TEXT
        lines.append(_wrap(f"[P:{intro}]"))
        lines.append("")
    quizzes: list[QuizItem] = []
    for quiz_index, item in enumerate(spec.quizzes):
        prompt = f"/{folder}/L{index}Q{quiz_index}P.snd"
        correct = f"/{folder}/L{index}Q{quiz_index}A.snd"
        drawing = f"/{folder}/L{index}Q{quiz_index}C.pmd"
        token = item.answer
        # Firmware maps a lowercase C: token to an UPPERCASE tip file
        # (apple00: C:a -> e:/Effects/Tips/TipA.snd); keep the spoken token as-is.
        # On spelling cards the previous success clip asks for the next letter.
        if item.prompt_sk or item.drawing is None:
            audio[prompt] = item.prompt_sk
            lines.append(_wrap(f"[P:{prompt}]"))
        audio[correct] = item.correct_sk
        if item.wrong_sk is None:
            wrong = _WRONG_SND
            audio[wrong] = _WRONG_TEXT
            if item.private_tip:
                tip = f"/{folder}/L{index}Q{quiz_index}T.snd"
                audio[tip] = item.tip_sk
            else:
                tip_name = (token if token.isalnum() else "x").upper()
                tip = f"/Effects/Tips/Tip{tip_name}.snd"
                audio[tip] = f"Tip: {item.tip_sk} {token}"
            drawings[drawing] = item.drawing or _quiz_drawing(spec)
        else:
            wrong = f"/{folder}/L{index}Q{quiz_index}B.snd"
            tip = f"/{folder}/L{index}Q{quiz_index}T.snd"
            audio[wrong] = item.wrong_sk
            audio[tip] = item.tip_sk
            drawings[drawing] = item.drawing or spec.drawing or _quiz_drawing(spec)
        quiz = build_quiz_item(item.answer, correct, wrong, drawing, tip)
        lines.append(format_quiz_step(quiz))
        quizzes.append(quiz)
    return tuple(quizzes)


def plan_content(project: ContentProject) -> ContentPlan:
    """Describe the generated IAS program and its required assets without writing."""
    folder = project.card_folder
    intro = f"/{folder}/S00.snd"
    lines = [_wrap(f"[P:{intro}][B:]"), ""]
    audio: dict[str, str] = {intro: project.title_sk}
    drawings: dict[str, PmdDrawing] = {}
    lessons: list[Lesson] = []
    for index, spec in enumerate(project.lesson_specs):
        lesson_drawing = _plan_steps(folder, index, spec, lines, audio, drawings)
        lines.append("")
        quizzes = _plan_quizzes(folder, index, spec, lines, audio, drawings)
        prompt = f"/{folder}/L{index}I.snd" if spec.prompt is not None else None
        lessons.append(build_lesson(folder, index, prompt, lesson_drawing, quizzes))
    program = parse_ias("\n".join(lines) + "\n", source_name=f"{folder}/01.ias")
    return ContentPlan(program, audio, drawings, tuple(lessons))


def required_clip_paths(project: ContentProject) -> tuple[str, ...]:
    """List every ``.snd`` a project needs approval for, before any writing."""
    return tuple(sorted(plan_content(project).audio_texts))


def plan_audio_texts(project: ContentProject) -> dict[str, str]:
    """Map every ``.snd`` path a project references to the text it speaks.

    This is the authoritative clip list: the authoring service synthesizes and
    approves exactly these paths, so nothing the ``.ias`` references is missing
    and nothing extra is generated. It exposes the build plan's own audio map
    rather than re-deriving the naming convention.
    """
    return dict(plan_content(project).audio_texts)


def _resolve_clip(
    path: str, text: str, entry: ClipReview | ReviewedClip,
    synthesizer: Synthesizer | None, *, language: str,
) -> SndClip:
    review, clip = (entry.review, entry.audio) if isinstance(entry, ReviewedClip) else (entry, None)
    add_to_set(review)  # UnapprovedClipError for anything short of SCHVÁLENÉ
    if clip is not None:
        return replace(clip, pcm=ensure_robot_snd(clip.pcm))
    if synthesizer is None:
        raise MissingApprovedClipError(
            path, "the approved review has no audio and no synthesizer was supplied"
        )
    buffer = synthesizer.synthesize(text, voice=f"{language}-female", language=language)
    return SndClip(path, pcm16_to_snd(to_snd_pcm(buffer)))


def _prepare_clips(
    plan: ContentPlan, approvals: dict[str, ClipReview | ReviewedClip],
    synthesizer: Synthesizer | None, *, language: str,
) -> dict[str, SndClip]:
    """Gate and resolve every clip before any file is written to staging."""
    missing = sorted(set(plan.audio_texts) - set(approvals))
    if missing:
        raise MissingApprovedClipError(missing[0], f"{len(missing)} clip(s) lack approval")
    return {
        path: _resolve_clip(path, text, approvals[path], synthesizer, language=language)
        for path, text in plan.audio_texts.items()
    }


def _write_assets(root: Path, plan: ContentPlan, clips: dict[str, SndClip]) -> None:
    for path, drawing in plan.drawings.items():
        target = root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        write_pmd(target, drawing)
    for path, clip in clips.items():
        target = root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        write_snd(target, clip)


def build_content(
    project: ContentProject,
    synthesizer: Synthesizer | None = None,
    *,
    approved_clips: dict[str, ClipReview | ReviewedClip] | None = None,
    staging_root: Path | None = None,
) -> ContentSet:
    """Stage a complete content set through the existing format/editor APIs.

    ``approved_clips`` maps SD-root-absolute ``.snd`` paths to either a
    human-approved :class:`ClipReview` (audio is produced by ``synthesizer``)
    or a :class:`ReviewedClip` carrying the approved PCM. Every clip passes
    ``add_to_set``, so unapproved audio raises :class:`UnapprovedClipError`.
    """
    plan = plan_content(project)
    root = Path(staging_root) if staging_root is not None else Path(tempfile.mkdtemp(prefix="quincy-content-"))
    root.mkdir(parents=True, exist_ok=True)
    clips = _prepare_clips(
        plan, dict(approved_clips or {}), synthesizer, language=project.language
    )
    _write_assets(root, plan, clips)
    ias_path = root / project.card_folder / "01.ias"
    ias_path.parent.mkdir(parents=True, exist_ok=True)
    write_ias(ias_path, plan.program)
    (root / "Version.txt").write_text("quincy-studio-sk 0.1\n", encoding="utf-8")
    card = Card(
        folder=project.card_folder,
        payload=format_payload("A", project.card_folder),
        program=serialize_ias(plan.program),
        lessons=plan.lessons,
        assets=tuple(sorted(set(plan.audio_texts) | set(plan.drawings) | {
            f"/{project.card_folder}/01.ias", "/Version.txt",
        })),
    )
    return ContentSet(
        project.language, root, (card,), build_manifest(root, language=project.language)
    )
