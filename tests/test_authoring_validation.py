"""TDD tests for the drawing validation gate.

A generated drawing is never exported unless it is entirely valid: every
point must lie inside the arm's reachable workspace and the drawing must
respect the point/stroke limits and canvas bounds.
"""
from __future__ import annotations

from quincy_studio.authoring.validation import validate_drawing


def _codes(issues):
    return {i.code for i in issues}


def test_in_workspace_drawing_is_valid():
    # A 1x1 cm square inside the verified reachable workspace (x in [1,2], y in [7,8]).
    square = [[(1, 7), (2, 7), (2, 8), (1, 8), (1, 7)]]
    assert validate_drawing(square) == []


def test_unreachable_point_is_flagged():
    strokes = [[(0.0, 0.0), (0.1, 0.0)]]  # origin is outside the arm workspace
    assert "OUT_OF_WORKSPACE" in _codes(validate_drawing(strokes))


def test_too_many_strokes_is_flagged():
    many = [[(10 + 0.1 * i, 10)] for i in range(51)]
    assert "TOO_MANY_STROKES" in _codes(validate_drawing(many))


def test_empty_drawing_is_flagged():
    assert "EMPTY_DRAWING" in _codes(validate_drawing([]))


def test_too_many_points_is_flagged():
    long_stroke = [[(1, 7)] * 501]  # 501 points at one reachable spot
    assert "TOO_MANY_POINTS" in _codes(validate_drawing(long_stroke))


def test_out_of_bounds_point_is_flagged():
    assert "OUT_OF_BOUNDS" in _codes(validate_drawing([[(31.0, 10.0)]]))
