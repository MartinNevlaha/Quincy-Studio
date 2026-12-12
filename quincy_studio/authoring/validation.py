"""Validation gate for a generated drawing (cm-space strokes).

A drawing is exported only when it is entirely valid: every point must be
reachable by the arm (inverse kinematics does not raise) and inside the
canvas bounds, and the point/stroke counts must stay within limits. Returns a
list of :class:`DrawingIssue`; an empty list means the drawing is valid. Pure
Python + the existing kinematics LUT; no heavy imports.
"""
from __future__ import annotations

from dataclasses import dataclass

from quincy_formats.errors import UnreachablePointError
from quincy_formats.kinematics import coord_to_angles

DEFAULT_MAX_POINTS_PER_STROKE = 500
DEFAULT_MAX_STROKES = 50
MIN_CM = 0.0
MAX_CM = 30.0


@dataclass(frozen=True, slots=True)
class DrawingIssue:
    code: str
    message: str


def validate_drawing(
    strokes: list[list[tuple[float, float]]],
    *,
    max_points: int = DEFAULT_MAX_POINTS_PER_STROKE,
    max_strokes: int = DEFAULT_MAX_STROKES,
) -> list[DrawingIssue]:
    """Return every problem with ``strokes``; empty list means valid."""
    issues: list[DrawingIssue] = []
    if not strokes:
        issues.append(DrawingIssue("EMPTY_DRAWING", "drawing has no strokes"))
        return issues

    if len(strokes) > max_strokes:
        issues.append(
            DrawingIssue(
                "TOO_MANY_STROKES",
                f"{len(strokes)} strokes exceeds the limit of {max_strokes}",
            )
        )

    for index, stroke in enumerate(strokes):
        if len(stroke) > max_points:
            issues.append(
                DrawingIssue(
                    "TOO_MANY_POINTS",
                    f"stroke {index} has {len(stroke)} points, limit {max_points}",
                )
            )
        for x, y in stroke:
            if x < MIN_CM or x > MAX_CM or y < MIN_CM or y > MAX_CM:
                issues.append(
                    DrawingIssue(
                        "OUT_OF_BOUNDS",
                        f"point ({x}, {y}) is outside the canvas (0..30 cm)",
                    )
                )
                continue
            try:
                coord_to_angles(x, y)
            except UnreachablePointError:
                issues.append(
                    DrawingIssue(
                        "OUT_OF_WORKSPACE",
                        f"point ({x}, {y}) is outside the arm's reachable workspace",
                    )
                )
    return issues
