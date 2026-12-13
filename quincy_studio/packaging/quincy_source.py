"""Versioned editable ContentProject source for a .quincy archive."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable
from dataclasses import asdict

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment, QuincyError, parse_snd, serialize_ias, serialize_pmd
from quincy_studio.content.build import plan_content
from quincy_studio.content.models import ContentProject, LessonSpec, QuizSpec, StepSpec, StoryBranch

SOURCE_MEMBER = "source/projects.v1.json"
_VERSION = 1
_QUIZ_KEYS = ("answer", "prompt_sk", "correct_sk", "tip_sk", "wrong_sk")
_BRANCH_KEYS = ("answer", "label_sk", "label_en", "next_step")


def _drawing_record(value):
    if value is None:
        return None
    segments = (value,) if isinstance(value, PmdSegment) else value.segments
    return {
        "type": "segment" if isinstance(value, PmdSegment) else "drawing",
        "segments": [
            [[point.left_angle_deg, point.right_angle_deg] for point in segment.points]
            for segment in segments
        ],
    }


def _quiz_record(quiz: QuizSpec) -> dict:
    values = {key: getattr(quiz, key) for key in _QUIZ_KEYS}
    if quiz.drawing is not None:
        values["drawing"] = _drawing_record(quiz.drawing)
    if quiz.private_tip:
        values["private_tip"] = True
    return values


def _project_record(project: ContentProject) -> dict:
    return {
        "language": project.language, "category": project.category.value, "card_folder": project.card_folder,
        "title_sk": project.title_sk, "title_en": project.title_en,
        "audio_paths": sorted(path.lstrip("/") for path in plan_content(project).audio_texts),
        "lessons": [
            {
                "prompt": lesson.prompt, "drawing": _drawing_record(lesson.drawing),
                "steps": [{"prompt": step.prompt, "drawing": _drawing_record(step.drawing)} for step in lesson.steps],
                "quizzes": [_quiz_record(quiz) for quiz in lesson.quizzes],
                "branches": [asdict(branch) for branch in lesson.branches],
            }
            for lesson in project.lesson_specs
        ],
    }


def _record(value, label, keys: tuple[str, ...]) -> dict:
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise ValueError(f"invalid {label} fields")
    return value


def _list(value, label) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list")
    return value


def _text(value, label, *, optional=False) -> str | None:
    if optional and value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text")
    value.encode("utf-8")
    return value


def _decode_drawing(value, *, allow_segment=False) -> PmdDrawing | PmdSegment | None:
    if value is None:
        return None
    data = _record(value, "drawing", ("type", "segments"))
    kind = data["type"]
    if kind != "drawing" and not (kind == "segment" and allow_segment):
        raise ValueError("unsupported drawing type")
    segments = []
    for raw_segment in _list(data["segments"], "drawing segments"):
        points = []
        for pair in _list(raw_segment, "drawing points"):
            if not isinstance(pair, list) or len(pair) != 2 or not all(
                type(angle) in (float, int) and math.isfinite(angle) for angle in pair
            ):
                raise ValueError("drawing points need two finite motor angles")
            points.append(PmdPoint(float(pair[0]), float(pair[1])))
        segments.append(PmdSegment(tuple(points)))
    drawing = PmdDrawing(None, tuple(segments))
    serialize_pmd(drawing)
    if kind == "segment":
        if len(segments) != 1:
            raise ValueError("drawing segment must contain exactly one segment")
        return segments[0]
    return drawing


def _decode_step(value) -> StepSpec:
    data = _record(value, "step", ("prompt", "drawing"))
    return StepSpec(_text(data["prompt"], "step prompt", optional=True), _decode_drawing(data["drawing"], allow_segment=True))


def _decode_quiz(value) -> QuizSpec:
    fields = (*_QUIZ_KEYS, "private_tip") if isinstance(value, dict) and "private_tip" in value else _QUIZ_KEYS
    if isinstance(value, dict) and "drawing" in value:
        fields = (*fields, "drawing")
    data = _record(value, "quiz", fields)
    private_tip = data.get("private_tip", False)
    if type(private_tip) is not bool:
        raise ValueError("private_tip must be a boolean")
    return QuizSpec(*(_text(data[key], key, optional=key == "wrong_sk") for key in _QUIZ_KEYS),
                    private_tip=private_tip, drawing=_decode_drawing(data.get("drawing")))


def _decode_branch(value) -> StoryBranch:
    data = _record(value, "story branch", _BRANCH_KEYS)
    target = data["next_step"]
    if type(target) is not int or target < 0:
        raise ValueError("story branch target must be a nonnegative integer")
    return StoryBranch(*(_text(data[key], key) for key in _BRANCH_KEYS[:-1]), target)


def _decode_lesson(value) -> LessonSpec:
    data = _record(value, "lesson", ("prompt", "steps", "quizzes", "branches", "drawing"))
    return LessonSpec(
        _text(data["prompt"], "lesson prompt", optional=True),
        tuple(map(_decode_step, _list(data["steps"], "lesson steps"))),
        tuple(map(_decode_quiz, _list(data["quizzes"], "lesson quizzes"))),
        tuple(map(_decode_branch, _list(data["branches"], "lesson branches"))),
        _decode_drawing(data["drawing"]),
    )


def _decode_project(value) -> ContentProject:
    fields = ("language", "category", "card_folder", "title_sk", "title_en")
    data = _record(value, "project", (*fields, "audio_paths", "lessons"))
    project = ContentProject(
        *(_text(data[key], key) for key in fields),
        tuple(map(_decode_lesson, _list(data["lessons"], "project lessons"))),
    )
    if data["audio_paths"] != sorted(path.lstrip("/") for path in plan_content(project).audio_texts):
        raise ValueError(f"{project.card_folder}: audio paths differ from the content plan")
    return project


def _unique_cards(projects: list[ContentProject] | tuple[ContentProject, ...]) -> None:
    if not projects or len({project.card_folder.casefold() for project in projects}) != len(projects):
        raise ValueError("editable source needs at least one project and unique card folders")


def encode_projects(projects: Iterable[ContentProject]) -> bytes:
    """Encode portable text, PMD geometry and planned relative audio references."""
    projects = tuple(projects)
    _unique_cards(projects)
    records = [_project_record(project) for project in projects]
    payload = json.dumps({"version": _VERSION, "projects": records}, ensure_ascii=False, indent=2, allow_nan=False)
    return (payload + "\n").encode("utf-8")


def decode_projects(source: bytes) -> tuple[ContentProject, ...]:
    """Rehydrate a v1 source document without reading any files from its contents."""
    try:
        data = _record(json.loads(source.decode("utf-8")), "source", ("version", "projects"))
        if type(data["version"]) is not int or data["version"] != _VERSION:
            raise ValueError(f"unsupported editable source version {data['version']!r}")
        projects = tuple(map(_decode_project, _list(data["projects"], "projects")))
        _unique_cards(projects)
    except (QuincyError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError(f"invalid editable source: {exc}") from exc
    return projects


def validate_staged_projects(projects: Iterable[ContentProject], read: Callable[[str], bytes], *, language: str) -> None:
    """Compare a source with staged in-archive outputs from its content plan."""
    for project in projects:
        if project.language != language:
            raise ValueError(f"{project.card_folder}: source language differs from the package language")
        plan = plan_content(project)
        ias = f"{project.card_folder}/01.ias"
        try:
            if read(ias) != serialize_ias(plan.program).encode("ascii"):
                raise ValueError(f"{ias}: staged program differs from the editable source")
            for rel, drawing in plan.drawings.items():
                if read(rel.lstrip("/")) != serialize_pmd(drawing):
                    raise ValueError(f"{rel}: staged drawing differs from the editable source")
            for rel in plan.audio_texts:
                parse_snd(read(rel.lstrip("/")), source_name=rel)
        except KeyError as exc:
            raise ValueError(f"missing staged asset {exc}") from exc
        except QuincyError as exc:
            raise ValueError(f"invalid staged asset: {exc}") from exc
