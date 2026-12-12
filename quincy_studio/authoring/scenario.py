"""Compile an ordered block scenario into the existing Quincy content model."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from quincy_formats import serialize_ias
from quincy_studio.content.build import plan_content
from quincy_studio.content.models import ContentCategory, ContentProject, LessonSpec, QuizSpec, StepSpec
from quincy_studio.importers.trace_to_pmd import PathPoints
from quincy_studio.importers.vectorize import compile_robot_drawing
from quincy_studio.qr.payload import sk_answer_to_ascii


@dataclass(frozen=True, slots=True)
class Narrate:
    text: str


@dataclass(frozen=True, slots=True)
class Draw:
    strokes: list[PathPoints]


@dataclass(frozen=True, slots=True)
class Ask:
    question: str
    answer: str
    correct: str
    wrong: str
    tip: str


@dataclass(frozen=True, slots=True)
class Repeat:
    count: int
    blocks: tuple[Block, ...]


@dataclass(frozen=True, slots=True)
class End:
    pass


Block = Narrate | Draw | Ask | Repeat | End


def _expand(blocks: Sequence[Block], depth: int = 0):
    if depth > 8:
        raise ValueError("a scenario cannot nest more than eight repeats")
    for block in blocks:
        if isinstance(block, Repeat):
            if not 2 <= block.count <= 10 or not block.blocks:
                raise ValueError("repeat requires 2 to 10 repetitions and at least one block")
            for _ in range(block.count):
                yield from _expand(block.blocks, depth + 1)
        elif isinstance(block, End) and depth:
            raise ValueError("end belongs at the end of the outer scenario")
        else:
            yield block


def _say(text: str) -> str:
    trimmed = text.strip()
    if not trimmed or len(trimmed) > 400:
        raise ValueError("spoken text must contain between 1 and 400 characters")
    return trimmed


def compile_scenario(title: str, folder: str, blocks: Sequence[Block]) -> ContentProject:
    """Use native play, draw and card-capture instructions through ContentProject."""
    title = _say(title)
    lessons = []
    steps = []
    drawing = None
    ended = False
    for index, block in enumerate(_expand(blocks)):
        if index >= 64:
            raise ValueError("a scenario is limited to 64 expanded blocks")
        if ended:
            raise ValueError("no blocks can follow the end block")
        if isinstance(block, End):
            ended = True
        elif isinstance(block, Narrate):
            steps.append(StepSpec(_say(block.text)))
        elif isinstance(block, Draw):
            drawing = compile_robot_drawing(block.strokes)
            steps.append(StepSpec(None, drawing))
        elif isinstance(block, Ask):
            if drawing is None:
                raise ValueError("a quiz requires an earlier drawing for the answer feedback")
            answer = sk_answer_to_ascii(block.answer.strip())
            if not answer.isalnum():
                raise ValueError("the quiz card token must be an ASCII letter or digit")
            quiz = QuizSpec(answer, _say(block.question), _say(block.correct), _say(block.tip), _say(block.wrong))
            lessons.append(LessonSpec(None, tuple(steps), (quiz,), drawing=drawing))
            steps.clear()
        else:
            raise TypeError(f"unknown scenario block {type(block).__name__}")
    if steps:
        lessons.append(LessonSpec(None, tuple(steps)))
    if not lessons:
        raise ValueError("the scenario must contain at least one action")
    return ContentProject("sk", ContentCategory.DRAWING, folder, title, title, tuple(lessons))


def preview_scenario(project: ContentProject) -> str:
    """Render the real IAS file that packaging will write for the project."""
    return serialize_ias(plan_content(project).program)


def export_scenario(project: ContentProject, destination: Path, *, synth) -> Path:
    """Package the scenario with its generated audio and drawings."""
    from quincy_formats import validate_content_set
    from quincy_studio.authoring.service import approve_project_audio
    from quincy_studio.content.build import build_content
    from quincy_studio.packaging.builder import ContentValidationError
    from quincy_studio.packaging.quincy_pkg import pack

    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"scenario export already exists: {destination}")
    with TemporaryDirectory(prefix=".quincy-scenario-", dir=destination.parent) as temp:
        working = Path(temp)
        content = build_content(project, approved_clips=approve_project_audio(project, synth),
                                staging_root=working / "content")
        report = validate_content_set(content)
        if not report.ok:
            raise ContentValidationError(report.issues)
        staged = pack(
            content.staging_root, working / "scenar.quincy", title=project.title_sk,
            language=project.language, projects=(project,),
        )
        destination.touch(exist_ok=False)
        try:
            staged.replace(destination)
        except OSError:
            destination.unlink()
            raise
    return destination
