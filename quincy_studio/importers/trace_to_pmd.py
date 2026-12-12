"""Convert cm polylines into PMD strokes via the cached inverse-kinematics LUT."""

from __future__ import annotations

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment
from quincy_formats.errors import UnreachablePointError
from quincy_formats.kinematics import coord_to_angles_lut
from quincy_studio.authoring.validation import DEFAULT_MAX_POINTS_PER_STROKE

PathPoints = list[tuple[float, float]]


def join_junctions(paths: list[PathPoints]) -> list[PathPoints]:
    """Reduce pen lifts by joining polylines at their exact shared endpoints."""
    remaining = sorted(paths, key=len)
    joined = []
    while remaining:
        path = remaining.pop()
        if len(path) < 2:
            joined.append(path)
            continue
        for _ in range(2):
            while path[0] != path[-1]:
                match = next(
                    (
                        (index, line if line[0] == path[-1] else line[::-1])
                        for index, line in enumerate(remaining)
                        if len(line) > 1 and line[0] != line[-1]
                        and path[-1] in (line[0], line[-1])
                        and len(path) + len(line) - 1 <= DEFAULT_MAX_POINTS_PER_STROKE
                    ),
                    None,
                )
                if match is None:
                    break
                index, extension = match
                path = path + extension[1:]
                remaining.pop(index)
            path = path[::-1]
        joined.append(path)
    return joined


def paths_to_pmd(paths: list[PathPoints], *, scale_cm: float = 1.0) -> PmdDrawing:
    """Map each cm polyline to one ``PmdSegment`` of motor-angle points.

    Each angle pair is chosen by its decoded distance to the requested point.
    ``scale_cm`` is a calibration multiplier applied to the incoming cm
    coordinates (default 1.0 = already in cm). Unreachable points are skipped
    rather than raised: the canvas bounds are HARDWARE_VALIDATION_PENDING, so
    the GUI must receive a drawing plus a warning, never an import failure.
    """
    if not isinstance(scale_cm, (int, float)) or isinstance(scale_cm, bool) or scale_cm <= 0:
        raise ValueError(f"scale_cm must be a positive number, got {scale_cm!r}")

    segments: list[PmdSegment] = []
    for path in paths:
        points: list[PmdPoint] = []
        for x_cm, y_cm in path:
            try:
                left, right = coord_to_angles_lut(x_cm * scale_cm, y_cm * scale_cm, closest=True)
            except UnreachablePointError:
                continue
            points.append(PmdPoint(left, right))
        if points:
            segments.append(PmdSegment(tuple(points)))
    return PmdDrawing("import", tuple(segments))
