"""Read and write the robot's little-endian motor-angle (.pmd) format."""

from __future__ import annotations

import math
import struct
from pathlib import Path

from .errors import PmdStructureError
from .models import PmdDrawing, PmdPoint, PmdSegment

MAGIC = 0x01


def parse_pmd(data: bytes, *, source_name: str | Path | None = None) -> PmdDrawing:
    """Parse a complete .pmd byte string, rejecting malformed or trailing data."""
    source = str(source_name) if source_name is not None else None
    if not data:
        raise PmdStructureError(source, "missing magic byte", offset=0)
    if data[0] != MAGIC:
        raise PmdStructureError(source, f"bad magic byte {data[0]:#04x}", offset=0)

    offset = 1
    if len(data) - offset < 4:
        raise PmdStructureError(source, "truncated segment count", offset=offset)
    (segment_count,) = struct.unpack_from("<i", data, offset)
    if segment_count < 0:
        raise PmdStructureError(source, f"negative segment count {segment_count}", offset=offset)
    offset += 4

    segments: list[PmdSegment] = []
    for segment_index in range(segment_count):
        if len(data) - offset < 4:
            raise PmdStructureError(
                source, f"segment {segment_index}: truncated point count", offset=offset,
                segment_index=segment_index,
            )
        (point_count,) = struct.unpack_from("<i", data, offset)
        if point_count < 0:
            raise PmdStructureError(
                source, f"segment {segment_index}: negative point count {point_count}",
                offset=offset, segment_index=segment_index,
            )
        offset += 4

        points: list[PmdPoint] = []
        for point_index in range(point_count):
            pair_offset = offset
            if len(data) - offset < 8:
                raise PmdStructureError(
                    source, f"segment {segment_index}: truncated point pair {point_index}",
                    offset=pair_offset, segment_index=segment_index,
                )
            left, right = struct.unpack_from("<ff", data, offset)
            if not (math.isfinite(left) and math.isfinite(right)):
                raise PmdStructureError(
                    source,
                    f"segment {segment_index}: non-finite angle in point {point_index}",
                    offset=pair_offset, segment_index=segment_index,
                )
            offset += 8
            points.append(PmdPoint(left, right))
        segments.append(PmdSegment(tuple(points)))

    if offset != len(data):
        raise PmdStructureError(
            source, f"{len(data) - offset} trailing byte(s) after drawing", offset=offset
        )
    return PmdDrawing(source, tuple(segments))


def serialize_pmd(drawing: PmdDrawing) -> bytes:
    """Serialize a drawing with explicit little-endian integers and floats."""
    result = bytearray((MAGIC,))
    result.extend(struct.pack("<i", len(drawing.segments)))
    for segment_index, segment in enumerate(drawing.segments):
        result.extend(struct.pack("<i", len(segment.points)))
        for point_index, point in enumerate(segment.points):
            if not (math.isfinite(point.left_angle_deg) and math.isfinite(point.right_angle_deg)):
                raise PmdStructureError(
                    drawing.source,
                    f"segment {segment_index}: non-finite angle in point {point_index}",
                    offset=len(result), segment_index=segment_index,
                )
            try:
                result.extend(struct.pack("<ff", point.left_angle_deg, point.right_angle_deg))
            except (struct.error, OverflowError) as exc:
                raise PmdStructureError(
                    drawing.source,
                    f"segment {segment_index}: cannot encode point {point_index}: {exc}",
                    offset=len(result), segment_index=segment_index,
                ) from exc
    return bytes(result)


def read_pmd(path: Path | str) -> PmdDrawing:
    """Read a .pmd file from the host filesystem."""
    return parse_pmd(Path(path).read_bytes(), source_name=str(path))


def write_pmd(path: Path | str, drawing: PmdDrawing) -> None:
    """Write a .pmd file; the caller owns backup and verification safety."""
    Path(path).write_bytes(serialize_pmd(drawing))
