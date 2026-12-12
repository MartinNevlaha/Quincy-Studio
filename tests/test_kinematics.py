"""TDD tests for the forward-kinematics port and the precomputed inverse LUT."""

from __future__ import annotations

import math
import sys

import pytest

from quincy_formats import (
    AngleLut,
    UnreachablePointError,
    angles_to_coord,
    build_angle_lut,
    coord_to_angles,
    coord_to_angles_lut,
    get_angle_lut,
)

# Reference forward map: formulas copied verbatim from coordcalc.py:13-70,
# with math.* standing in for the numpy.* calls. The library must not import
# coordcalc (it prints at import time), so the oracle lives here instead.
def _reference_forward(left_deg: float, right_deg: float) -> tuple[float, float]:
    left_rad = left_deg * (math.pi / 180)
    right_rad = (180 - right_deg) * (math.pi / 180)

    opp_left = math.cos(left_rad) * 11
    adj_left = math.sin(left_rad) * 11
    opp_left = -(opp_left + 2.5 / 2)

    opp_right = math.cos(right_rad) * 11
    adj_right = math.sin(right_rad) * 11
    opp_right = opp_right + 2.5 / 2

    a = abs(opp_right - opp_left)
    b = abs(adj_right - adj_left)
    base = math.sqrt(a**2 + b**2)

    height = math.sqrt(11**2 - (base / 2) ** 2) if 11 > base / 2 else math.sqrt((base / 2) ** 2 - 11**2)

    mid_x = (opp_right + opp_left) / 2
    mid_y = (adj_right + adj_left) / 2
    end_angle = math.atan(mid_x / mid_y)
    return mid_x + math.sin(end_angle) * height, mid_y + math.cos(end_angle) * height


def _reference_inverse(x_cm: float, y_cm: float) -> tuple[float, float] | None:
    """Literal brute-force loop from coordcalc.py:73-102 (returns None if stuck)."""
    x, y = round(x_cm, 1), round(y_cm, 1)
    for i in range(500):
        left = 10.0 + i * 0.2
        for j in range(500):
            right = 70.0 + j * 0.2
            xx, yy = _reference_forward(left, right)
            rx, ry = round(xx, 1), round(yy, 1)
            if rx - 0.2 <= x <= rx + 0.2 and ry - 0.2 <= y <= ry + 0.2:
                return left, right
    return None


@pytest.mark.parametrize(
    ("left", "right", "expected_x", "expected_y"),
    [
        (45, 45, -15.50596535108889, 15.50596535108889),
        (50, 120, -1.482122197939729, 16.940734241534706),
        (64.95, 139.46, 3.4724368159399894, 16.05387361210053),
    ],
)
def test_angles_to_coord_matches_reference_golden_values(left, right, expected_x, expected_y):
    x, y = angles_to_coord(left, right)

    assert x == pytest.approx(expected_x, abs=1e-9)
    assert y == pytest.approx(expected_y, abs=1e-9)


def test_angles_to_coord_matches_bruteforce_reference_on_grid():
    for left in (10.0, 42.48, 64.95, 109.8):
        for right in (70.0, 117.02, 139.46, 169.8):
            expected = _reference_forward(left, right)
            actual = angles_to_coord(left, right)
            assert actual == pytest.approx(expected, abs=1e-12)


def test_build_angle_lut_is_deterministic():
    first = build_angle_lut(l_range=(40.0, 42.0), r_range=(110.0, 112.0))
    second = build_angle_lut(l_range=(40.0, 42.0), r_range=(110.0, 112.0))

    assert isinstance(first, AngleLut)
    assert first.grid == second.grid
    assert first.grid, "a populated grid is expected for the sampled domain"
    assert first.l_range == (40.0, 42.0)
    assert first.r_range == (110.0, 112.0)
    assert first.step == 0.2
    assert first.margin_cm == 0.2


def test_get_angle_lut_is_cached_and_uses_observed_domain():
    lut = get_angle_lut()

    assert get_angle_lut() is lut
    assert lut.l_range == (10.0, 110.0)
    assert lut.r_range == (70.0, 170.0)
    assert lut.step == 0.2
    assert len(lut.grid) > 1000


def test_import_kinematics_does_not_load_coordcalc():
    import quincy_formats.kinematics  # noqa: F401

    assert "coordcalc" not in sys.modules


@pytest.mark.parametrize(
    "point",
    [(-5.0, 10.0), (0.0, 10.0), (3.5, 15.2), (-2.9, 16.2), (5.0, 15.0), (-10.0, 13.0), (10.0, 13.0), (0.0, 16.0)],
)
def test_coord_to_angles_lut_matches_bruteforce_on_sample_points(point):
    x_cm, y_cm = point
    expected = _reference_inverse(x_cm, y_cm)

    if expected is None:
        with pytest.raises(UnreachablePointError):
            coord_to_angles_lut(x_cm, y_cm)
        return

    left, right = coord_to_angles_lut(x_cm, y_cm)
    assert (left, right) == pytest.approx(expected, abs=1e-9)

    # The reported pair must really land inside the reference's 0.2 cm margin.
    xx, yy = _reference_forward(left, right)
    assert abs(round(xx, 1) - round(x_cm, 1)) <= 0.2 + 1e-9
    assert abs(round(yy, 1) - round(y_cm, 1)) <= 0.2 + 1e-9


def test_coord_to_angles_unreachable_point_raises_unreachable_point_error():
    with pytest.raises(UnreachablePointError) as excinfo:
        coord_to_angles(100.0, -100.0)

    assert excinfo.value.x_cm == 100.0
    assert excinfo.value.y_cm == -100.0
    assert "100.0" in str(excinfo.value)


def test_coord_to_angles_uses_explicit_lut():
    lut = build_angle_lut(l_range=(40.0, 45.0), r_range=(110.0, 115.0))
    x_cm, y_cm = (round(value, 1) for value in _reference_forward(42.0, 112.0))

    left, right = coord_to_angles(x_cm, y_cm, lut=lut)

    assert 40.0 <= left < 45.0
    assert 110.0 <= right < 115.0
    assert coord_to_angles_lut(x_cm, y_cm, lut=lut) == (left, right)
