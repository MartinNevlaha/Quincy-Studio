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

from quincy_formats import PmdSegment
from quincy_formats.errors import QuincyError
from quincy_studio.authoring.knowledge import Category
from quincy_studio.authoring.nlp import CategoryMatch, match_category
from quincy_studio.authoring.quincydraw import DrawingModel, MultiStrokeDrawingModel, PathPoints
from quincy_studio.authoring.text_gen import CardText, build_card_text
from quincy_studio.authoring.validation import validate_drawing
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
        if not any(candidate) or validate_drawing(candidate):
            continue
        # A motor-angle lookup can round a point at x=0 outside the canvas.
        left = min(x for stroke in candidate for x, _ in stroke)
        if left < _PMD_LEFT_INSET_CM:
            offset = _PMD_LEFT_INSET_CM - left
            candidate = [[(x + offset, y) for x, y in stroke] for stroke in candidate]
            if validate_drawing(candidate):
                continue
        return index, candidate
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

    text: CardText = build_card_text(category)
    return generate_drawing_card(
        category,
        list(drawing.segments),
        folder=folder or category.folder_hint,
        title_sk=title_sk or text.name_sk,
        text=text,
        answer=answer,
    )


# Re-exported so callers may import the project core from one place.
__all__ = [
    "UnknownObjectError",
    "NoDrawableVariantError",
    "build_card_project",
]
