"""Reusable word -> ContentProject core for the Quincy AI Engine.

``build_card_project`` is the single drawing-selection path shared by the
engine service (:func:`quincy_studio.authoring.service.create_card`) and the
theme-pack generator: NLP match, gate-validated variant selection, cm->PMD
conversion, and card-text/lesson assembly. There is one implementation, never
two. No audio and no export happen here -- those are the service's job.

The two export-safety exceptions and the variant-selection helper live here so
the service can import them without a cycle (projects imports nothing from
service).
"""
from __future__ import annotations

from itertools import groupby
from math import ceil, dist

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment
from quincy_formats.kinematics import angles_to_coord
from quincy_formats.errors import QuincyError
from quincy_formats.pmd import parse_pmd, serialize_pmd
from quincy_studio.authoring.knowledge import Category
from quincy_studio.authoring.nlp import CategoryMatch, match_category
from quincy_studio.authoring.quincydraw import DrawingModel, MultiStrokeDrawingModel, PathPoints
from quincy_studio.authoring.text_gen import CardText, build_card_text
from quincy_studio.authoring.validation import DEFAULT_MAX_POINTS_PER_STROKE, validate_drawing
from quincy_studio.content.generators import generate_drawing_card
from quincy_studio.content.models import ContentProject
from quincy_studio.importers.trace_to_pmd import paths_to_pmd


_PMD_LEFT_INSET_CM = 0.1


class UnknownObjectError(QuincyError):
    """The word names no known drawable object; nothing was drawn or exported."""

    def __init__(self, word: str) -> None:
        self.word = word
        super().__init__(
            f"unknown object: {word!r} is not in the knowledge base; "
            "add the category first, never draw something else"
        )


class NoDrawableVariantError(QuincyError):
    """No generated drawing variant passed the reachability/validation gate."""

    def __init__(self, category: Category, count: int) -> None:
        self.category = category
        self.variants_tried = count
        super().__init__(
            f"no variant of {category.name_sk!r} is drawable: "
            f"{count} generated stroke set(s) all failed the validation gate "
            "(unreachable or out of the arm's workspace)"
        )


def _word_seed(word: str, *, offset: int = 0) -> int:
    """Deterministic per-word seed (no process-randomized builtin ``hash``)."""
    return offset + sum(ord(ch) for ch in word.strip().lower())


def _drawable(candidate: list[PathPoints]) -> list[PathPoints]:
    if not any(candidate) or validate_drawing(candidate):
        return []
    # A motor-angle lookup can round a point at x=0 outside the canvas.
    left = min(x for stroke in candidate for x, _ in stroke)
    if left < _PMD_LEFT_INSET_CM:
        offset = _PMD_LEFT_INSET_CM - left
        candidate = [[(x + offset, y) for x, y in stroke] for stroke in candidate]
        if validate_drawing(candidate):
            return []
    return candidate


def _best_variant(
    model: DrawingModel,
    category: Category,
    *,
    variants: int,
    seed: int,
) -> tuple[int, list[PathPoints]]:
    """Return ``(index, cm strokes)`` of the first gate-valid variant.

    The model is asked for ``variants`` candidate stroke sets in one call (the
    ``DrawingModel`` contract) and each is validated *before* any conversion to
    motor angles; the first entirely valid one wins.
    """
    count = max(1, variants)
    if isinstance(model, MultiStrokeDrawingModel):
        candidates = model.generate_drawings(category, seed=seed, count=count)
    else:
        candidates = [[path] for path in model.generate(category, seed=seed, count=count)]
    for index, candidate in enumerate(candidates):
        if strokes := _drawable(candidate):
            return index, strokes
    raise NoDrawableVariantError(category, len(candidates))


def build_card_project(
    word: str,
    *,
    model: DrawingModel,
    folder: str | None = None,
    title_sk: str | None = None,
    answer: str = "a",
    variants: int = 4,
    seed: int | None = None,
    match: CategoryMatch | None = None,
) -> ContentProject:
    """Turn a Slovak ``word`` into a card :class:`ContentProject`.

    Pure authoring: matches the word to a category, keeps the first gate-valid
    drawing variant, converts it to motor-angle PMD segments, and assembles the
    card. Raises :class:`UnknownObjectError` (never silently draws another
    object) or :class:`NoDrawableVariantError` (no variant is drawable). No
    audio, no SD export -- the caller owns those. A pre-computed ``match`` may
    be supplied to skip re-matching (used by the service for injection/testing).
    """
    match = match or match_category(word)
    if match is None:
        raise UnknownObjectError(word)
    category = match.category

    _chosen_index, cm_strokes = _best_variant(
        model, category, variants=variants,
        seed=_word_seed(word) if seed is None else seed,
    )
    drawing = paths_to_pmd(cm_strokes)
    if not drawing.segments:
        # Guard: the gate passed but conversion dropped every point.
        raise NoDrawableVariantError(category, 1)

    return _project(category, drawing, folder=folder, title_sk=title_sk, answer=answer)


def _project(category: Category, drawing: PmdDrawing, *, folder=None, title_sk=None, answer="a"):
    text: CardText = build_card_text(category)
    return generate_drawing_card(
        category,
        list(drawing.segments),
        folder=folder or category.folder_hint,
        title_sk=title_sk or text.name_sk,
        text=text,
        answer=answer,
    )


CARD_CHOICES = 4


def _pen_route(strokes: list[PathPoints]) -> list[PathPoints]:
    """Keep the first contour, then approach the nearest end of a remaining stroke."""
    ordered = [strokes[0]]
    remaining = strokes[1:]
    while remaining:
        pen = ordered[-1][-1]
        _, index, reverse = min(
            (dist(pen, line[end]), index, end == -1)
            for index, line in enumerate(remaining) for end in (0, -1)
        )
        line = remaining.pop(index)
        ordered.append(line[::-1] if reverse else line)

    def travel(paths):
        return sum(dist(a[-1], b[0]) for a, b in zip(paths, paths[1:]))

    return min((ordered, strokes), key=travel)


def _robot_drawing(strokes: list[PathPoints]) -> PmdDrawing | None:
    """Interpolate between validated motor positions without rounding each sample to a LUT cell."""
    paths = _pen_route([line for line in strokes if line])
    drawing = paths_to_pmd(paths, refine=True)
    if [len(s.points) for s in drawing.segments] != [len(path) for path in paths]:
        return None

    def position(p):
        return angles_to_coord(p.left_angle_deg, p.right_angle_deg)

    segments = []
    for segment in drawing.segments:
        points = [p for p, _ in groupby(segment.points)]
        sampled = [points[0]]
        for a, b in zip(points, points[1:]):
            count = max(1, ceil(dist(position(a), position(b)) / 0.1))
            for i in range(1, count):
                sampled.append(PmdPoint(
                    a.left_angle_deg + (b.left_angle_deg - a.left_angle_deg) * i / count,
                    a.right_angle_deg + (b.right_angle_deg - a.right_angle_deg) * i / count,
                ))
            sampled.append(b)
        if len(sampled) > DEFAULT_MAX_POINTS_PER_STROKE:
            return None
        segments.append(PmdSegment(tuple(sampled)))
    if validate_drawing([[position(p) for p in s.points] for s in segments]):
        return None
    return PmdDrawing(drawing.source, tuple(segments))


def card_choices(category: Category, model: MultiStrokeDrawingModel, *, seed: int) -> list[ContentProject]:
    """Prepare distinct, drawable projects in memory, using the exact PMD precision of the export."""
    choices = {}
    for attempt in range(3):
        missing = CARD_CHOICES - len(choices)
        candidates = model.generate_drawings(category, seed=seed + attempt * CARD_CHOICES, count=missing)
        for candidate in candidates:
            strokes = _drawable(candidate)
            if not strokes:
                continue
            drawing = _robot_drawing(strokes)
            if drawing is None:
                continue
            data = serialize_pmd(drawing)
            if data not in choices:
                choices[data] = _project(category, parse_pmd(data))
            if len(choices) == CARD_CHOICES:
                return list(choices.values())
    raise QuincyError("Nepodarilo sa získať štyri rôzne kresby pre robota. Skúste nové návrhy.")


# Re-exported so callers may import the project core from one place.
__all__ = [
    "card_choices",
    "UnknownObjectError",
    "NoDrawableVariantError",
    "build_card_project",
]
