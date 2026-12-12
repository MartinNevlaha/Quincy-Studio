"""Drawing-model interface and offline backends for the authoring tool.

A :class:`DrawingModel` turns a :class:`Category` into line-drawing strokes in
**cm canvas space** -- exactly what ``trace_to_pmd`` consumes, so model output
flows into the existing inverse-kinematics pipeline with no new format.

``FakeModel`` is a deterministic stand-in for tests; ``GalleryModel`` reads
real stroke sets the data-prep step writes to ``<root>/gallery/<key>.json``.
Neither imports torch/numpy: the model runtime (Plan 3) is loaded lazily by a
separate backend, never here.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol, runtime_checkable

PathPoints = list[tuple[float, float]]


def fit_drawing_to_cm(strokes: list[PathPoints], target_cm: float) -> list[PathPoints]:
    """Uniformly fit all paths into the calibrated software drawing box."""
    points = [point for stroke in strokes for point in stroke]
    if not points:
        return []
    xs, ys = zip(*points, strict=True)
    min_x, min_y = min(xs), min(ys)
    width, height = max(xs) - min_x, max(ys) - min_y
    extent = max(width, height, 1e-6)
    scale = target_cm / extent
    half_box = target_cm / 2
    # HARDWARE_VALIDATION_PENDING: the default 6 cm box fits the software LUT.
    left = 3.0 - half_box + (extent - width) * scale / 2
    top = 14.0 - half_box + (extent - height) * scale / 2
    return [
        [((x - min_x) * scale + left, (y - min_y) * scale + top) for x, y in stroke]
        for stroke in strokes
    ]


class DrawingModel(Protocol):
    """Turns a category into ``count`` cm-space stroke polylines."""

    def generate(
        self, category: object, *, seed: int | None = None, count: int = 4
    ) -> list[PathPoints]: ...


@runtime_checkable
class MultiStrokeDrawingModel(DrawingModel, Protocol):
    """Whole-drawing candidates with one polyline per pen-down stroke."""

    def generate_drawings(
        self, category: object, *, seed: int | None = None, count: int = 4
    ) -> list[list[PathPoints]]: ...


class FakeModel:
    """Deterministic synthetic strokes inside a verified-reachable canvas band
    (x in [2,4], y in [11,12] cm); the seed shifts the square a little so
    variants differ. Used for tests and previews -- no torch/numpy."""

    def generate(
        self, category, *, seed: int | None = None, count: int = 4
    ) -> list[PathPoints]:
        offset = ((seed or 0) % 4) * 0.25  # 0..0.75 cm; stays within the reachable band
        strokes: list[PathPoints] = []
        for _ in range(count):
            x0 = 2.0 + offset
            strokes.append([
                (x0, 11.0),
                (x0 + 1.0, 11.0),
                (x0 + 1.0, 12.0),
                (x0, 12.0),
                (x0, 11.0),
            ])
        return strokes


class GalleryModel:
    """Serves pre-extracted cm stroke sets from ``<root>/gallery/<key>.json``."""

    def __init__(self, root) -> None:
        self.root = Path(root)

    def _strokes(self, category) -> list[PathPoints]:
        path = self.root / "gallery" / f"{category.key}.json"
        if not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return [[tuple(point) for point in stroke] for stroke in data]

    def generate(self, category, *, seed: int | None = None, count: int = 4) -> list[PathPoints]:
        return [tuple(stroke) for stroke in self._strokes(category)][:count]

    def generate_drawings(self, category, *, seed: int | None = None, count: int = 4) -> list[list[PathPoints]]:
        """Return the complete prepared drawing as a single variant."""
        drawing = self._strokes(category)
        return [drawing] if drawing else []
