"""Structured, CLI-friendly diffs of SD images, IAS programs and PMD drawings."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .ias import parse_ias
from .models import IasProgram, PmdDrawing, SdImage
from .pmd import read_pmd
from .sdimage import scan_sd_image


@dataclass(frozen=True, slots=True)
class DiffEntry:
    """One path-level change: added, removed or modified, with context."""

    kind: Literal["added", "removed", "modified"]
    path: str
    detail: str = ""


@dataclass(frozen=True, slots=True)
class PmdDiff:
    """Segment/point count deltas and the largest motor-angle difference."""

    segment_delta: int
    point_delta: int
    max_angle_delta_deg: float


def _is_path(value: object) -> bool:
    return isinstance(value, (str, Path))


def diff_sd_images(a: SdImage | Path, b: SdImage | Path) -> tuple[DiffEntry, ...]:
    """Compare two SD roots (or scanned images); paths are case-sensitive."""
    left = scan_sd_image(a) if _is_path(a) else a
    right = scan_sd_image(b) if _is_path(b) else b
    entries: list[DiffEntry] = []
    for relative, entry in sorted(left.files.items()):
        other = right.files.get(relative)
        if other is None:
            entries.append(DiffEntry("removed", relative, f"{entry.size} B, {entry.sha256[:12]}"))
        elif entry.sha256 != other.sha256 or entry.size != other.size:
            entries.append(DiffEntry(
                "modified", relative, f"{entry.sha256[:12]} -> {other.sha256[:12]}"
            ))
    for relative, entry in sorted(right.files.items()):
        if relative not in left.files:
            entries.append(DiffEntry("added", relative, f"{entry.size} B, {entry.sha256[:12]}"))
    return tuple(sorted(entries, key=lambda item: (item.path, item.kind)))


def _ias_lines(program: IasProgram) -> dict[int, tuple[tuple[str, str, str | None], ...]]:
    return {
        line.number: tuple((item.op, item.arg, item.path) for item in line.instructions)
        for line in program.lines
    }


def _source_name(program: IasProgram) -> str:
    return Path(program.source).name if program.source else "program.ias"


def diff_ias(a: IasProgram | Path, b: IasProgram | Path) -> tuple[DiffEntry, ...]:
    """Compare IAS programs line by line, retaining physical line numbers."""
    left = parse_ias(a, source_name=Path(a).name) if _is_path(a) else a
    right = parse_ias(b, source_name=Path(b).name) if _is_path(b) else b
    left_lines, right_lines = _ias_lines(left), _ias_lines(right)
    name_a, name_b = _source_name(left), _source_name(right)
    entries: list[DiffEntry] = []
    for number in sorted(left_lines):
        if number not in right_lines:
            entries.append(DiffEntry("removed", f"{name_a}:{number}", str(left_lines[number])))
        elif left_lines[number] != right_lines[number]:
            entries.append(DiffEntry(
                "modified", f"{name_a}:{number}",
                f"{left_lines[number]} -> {right_lines[number]}",
            ))
    for number in sorted(right_lines):
        if number not in left_lines:
            entries.append(DiffEntry("added", f"{name_b}:{number}", str(right_lines[number])))
    return tuple(entries)


def diff_pmd(a: PmdDrawing | Path, b: PmdDrawing | Path) -> PmdDiff:
    """Compare PMD drawings by segment/point counts and aligned angle deltas."""
    left = read_pmd(a) if _is_path(a) else a
    right = read_pmd(b) if _is_path(b) else b
    left_points = [point for segment in left.segments for point in segment.points]
    right_points = [point for segment in right.segments for point in segment.points]
    max_delta = max(
        (
            max(
                abs(first.left_angle_deg - second.left_angle_deg),
                abs(first.right_angle_deg - second.right_angle_deg),
            )
            for first, second in zip(left_points, right_points)
        ),
        default=0.0,
    )
    return PmdDiff(
        len(right.segments) - len(left.segments),
        len(right_points) - len(left_points),
        max_delta,
    )
