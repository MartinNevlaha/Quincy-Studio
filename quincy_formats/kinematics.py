"""Forward kinematics port and a cached angle-to-coordinate inverse LUT.

The formulas are a literal, stdlib-only port of ``coordcalc.py:13-70``; that
script is never imported because it prints a sample at import time. The
inverse reproduces the original brute-force rounding/margin semantics without
re-evaluating the ~250 000 angle pairs for every requested point. Drawing export
can select the closest decoded position within the same coordinate cells.
"""

from __future__ import annotations

import math
from functools import lru_cache

from .errors import UnreachablePointError
from .models import AngleLut

ARM_CM = 11.0
MOTOR_SPACE_CM = 2.5
COORD_STEP = 0.1
DEFAULT_L_RANGE = (10.0, 110.0)
DEFAULT_R_RANGE = (70.0, 170.0)
DEFAULT_STEP = 0.2
DEFAULT_MARGIN_CM = 0.2


def angles_to_coord(left_deg: float, right_deg: float) -> tuple[float, float]:
    """Return the (x, y) canvas position in cm for a pair of motor angles."""
    left_rad = left_deg * (math.pi / 180)
    right_rad = (180 - right_deg) * (math.pi / 180)

    opp_left = math.cos(left_rad) * ARM_CM
    adj_left = math.sin(left_rad) * ARM_CM
    opp_left = -(opp_left + MOTOR_SPACE_CM / 2)

    opp_right = math.cos(right_rad) * ARM_CM
    adj_right = math.sin(right_rad) * ARM_CM
    opp_right = opp_right + MOTOR_SPACE_CM / 2

    a = abs(opp_right - opp_left)
    b = abs(adj_right - adj_left)
    base = math.sqrt(a**2 + b**2)
    half_base = base / 2
    height = (
        math.sqrt(ARM_CM**2 - half_base**2)
        if ARM_CM > half_base
        else math.sqrt(half_base**2 - ARM_CM**2)
    )

    mid_x = (opp_right + opp_left) / 2
    mid_y = (adj_right + adj_left) / 2
    end_angle = math.atan(mid_x / mid_y)
    return mid_x + math.sin(end_angle) * height, mid_y + math.cos(end_angle) * height


def build_angle_lut(
    *,
    l_range: tuple[float, float] = DEFAULT_L_RANGE,
    r_range: tuple[float, float] = DEFAULT_R_RANGE,
    step: float = DEFAULT_STEP,
    margin_cm: float = DEFAULT_MARGIN_CM,
) -> AngleLut:
    """Precompute the first angle pair that rounds to each canvas cell."""
    l_count = int(round((l_range[1] - l_range[0]) / step))
    r_count = int(round((r_range[1] - r_range[0]) / step))
    grid: dict[tuple[float, float], tuple[float, float]] = {}
    for i in range(l_count):
        left = l_range[0] + i * step
        for j in range(r_count):
            right = r_range[0] + j * step
            x, y = angles_to_coord(left, right)
            # setdefault preserves the brute-force scan order: first pair wins.
            grid.setdefault((round(x, 1), round(y, 1)), (left, right))
    return AngleLut(grid, l_range, r_range, step, margin_cm)


@lru_cache(maxsize=4)
def get_angle_lut(
    l_range: tuple[float, float] = DEFAULT_L_RANGE,
    r_range: tuple[float, float] = DEFAULT_R_RANGE,
    step: float = DEFAULT_STEP,
    margin_cm: float = DEFAULT_MARGIN_CM,
) -> AngleLut:
    """Return a lazily built, shared LUT for the observed angle domain."""
    return build_angle_lut(l_range=l_range, r_range=r_range, step=step, margin_cm=margin_cm)


def _nearest_pair(
    lut: AngleLut, x_cm: float, y_cm: float, margin_cm: float, *, closest: bool = False,
) -> tuple[float, float]:
    x, y = round(x_cm, 1), round(y_cm, 1)
    span = math.ceil(margin_cm / COORD_STEP + 1e-9)
    candidates: list[tuple[float, float]] = []
    for dx in range(-span, span + 1):
        key_x = round(x + dx * COORD_STEP, 1)
        if abs(key_x - x) > margin_cm + 1e-9:
            continue
        for dy in range(-span, span + 1):
            key_y = round(y + dy * COORD_STEP, 1)
            if abs(key_y - y) > margin_cm + 1e-9:
                continue
            pair = lut.grid.get((key_x, key_y))
            if pair is not None:
                candidates.append(pair)
    if not candidates:
        raise UnreachablePointError(x_cm, y_cm)
    if closest:
        target = (x_cm, y_cm)
        pair = min(candidates, key=lambda pair: math.dist(angles_to_coord(*pair), target))
        best_error = math.dist(angles_to_coord(*pair), target)
        # A cell stores only its first pair. Adjacent motor steps can land closer
        # to the requested point even when the LUT has an entry for its cell.
        def nearby(angle, limits):
            low, high = limits
            center = round((angle - low) / lut.step)
            extent = round((high - low) / lut.step)
            return (low + index * lut.step for index in range(max(0, center - 2), min(extent, center + 3)))

        right_candidates = tuple(nearby(pair[1], lut.r_range))
        for left in nearby(pair[0], lut.l_range):
            for right in right_candidates:
                xx, yy = angles_to_coord(left, right)
                error = math.dist((xx, yy), target)
                if (error < best_error
                        and abs(round(xx, 1) - x) <= margin_cm + 1e-9
                        and abs(round(yy, 1) - y) <= margin_cm + 1e-9):
                    pair, best_error = (left, right), error
        return pair
    return min(candidates)


def coord_to_angles(
    x_cm: float, y_cm: float, lut: AngleLut | None = None, *, margin_cm: float = DEFAULT_MARGIN_CM
) -> tuple[float, float]:
    """Return the first brute-force-equivalent angle pair reaching (x, y)."""
    return _nearest_pair(lut if lut is not None else get_angle_lut(), x_cm, y_cm, margin_cm)


def coord_to_angles_lut(
    x_cm: float, y_cm: float, lut: AngleLut | None = None, *,
    margin_cm: float = DEFAULT_MARGIN_CM, closest: bool = False,
) -> tuple[float, float]:
    """Find angles within the LUT margin, optionally minimizing position error."""
    return _nearest_pair(lut if lut is not None else get_angle_lut(), x_cm, y_cm, margin_cm, closest=closest)
