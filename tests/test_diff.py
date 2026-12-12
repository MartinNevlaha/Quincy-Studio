"""TDD tests for structured SD-image, IAS and PMD diffs."""

from __future__ import annotations

from pathlib import Path

import pytest

from quincy_formats import (
    PmdDrawing,
    PmdPoint,
    PmdSegment,
    PmdStructureError,
)
from quincy_formats.diff import (
    DiffEntry,
    PmdDiff,
    diff_ias,
    diff_pmd,
    diff_sd_images,
)
from quincy_formats.pmd import write_pmd
from quincy_formats.sdimage import scan_sd_image

PROGRAM_A = "{[B:]}\n{[P:/mini000/S1.pmd][B:]}\n"
PROGRAM_B = "{[B:]}\n{[P:/mini000/S2.PMD][B:]}\n{[D:/mini000/S1.pmd][B:]}\n"


@pytest.fixture
def roots(tmp_path: Path) -> tuple[Path, Path]:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    for root in (a, b):
        (root / "Version.txt").write_bytes(b"117\n")
        card = root / "mini000"
        card.mkdir()
        (card / "01.ias").write_bytes(PROGRAM_A.encode("ascii"))
        (card / "S1.pmd").write_bytes(b"\x01original")
    (b / "mini000" / "S1.pmd").write_bytes(b"\x01modified")
    (b / "mini000" / "S2.PMD").write_bytes(b"\x01added")
    (a / "mini000" / "old.txt").write_bytes(b"removed")
    return a, b


def _by_kind(entries: tuple[DiffEntry, ...], kind: str) -> list[DiffEntry]:
    return [entry for entry in entries if entry.kind == kind]


def test_diff_sd_images_root_paths_report_added_removed_modified(roots: tuple[Path, Path]):
    a, b = roots
    entries = diff_sd_images(a, b)
    assert all(isinstance(entry, DiffEntry) for entry in entries)
    assert [e.path for e in _by_kind(entries, "added")] == ["mini000/S2.PMD"]
    assert [e.path for e in _by_kind(entries, "removed")] == ["mini000/old.txt"]
    assert [e.path for e in _by_kind(entries, "modified")] == ["mini000/S1.pmd"]
    assert "->" in _by_kind(entries, "modified")[0].detail


def test_diff_sd_images_accepts_sd_image_objects(roots: tuple[Path, Path]):
    a, b = roots
    assert diff_sd_images(scan_sd_image(a), scan_sd_image(b)) == diff_sd_images(a, b)


def test_diff_sd_images_identical_roots_have_no_entries(tmp_path: Path):
    a, b = tmp_path / "a", tmp_path / "b"
    for root in (a, b):
        root.mkdir()
        (root / "readme.txt").write_bytes(b"same\n")
    assert diff_sd_images(a, b) == ()


def test_diff_sd_images_is_case_sensitive(tmp_path: Path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "S1.pmd").write_bytes(b"x")
    (b / "S1.PMD").write_bytes(b"x")
    entries = diff_sd_images(a, b)
    assert [e.path for e in _by_kind(entries, "added")] == ["S1.PMD"]
    assert [e.path for e in _by_kind(entries, "removed")] == ["S1.pmd"]


def test_diff_ias_paths_reports_modified_and_added_lines(tmp_path: Path):
    a, b = tmp_path / "a.ias", tmp_path / "b.ias"
    a.write_text(PROGRAM_A, encoding="ascii")
    b.write_text(PROGRAM_B, encoding="ascii")
    entries = diff_ias(a, b)
    modified = _by_kind(entries, "modified")
    added = _by_kind(entries, "added")
    assert len(modified) == 1
    assert modified[0].path.endswith(":2")
    assert "/mini000/S1.pmd" in modified[0].detail
    assert "/mini000/S2.PMD" in modified[0].detail
    assert len(added) == 1
    assert added[0].path.endswith(":3")


def test_diff_ias_programs_accepts_objects_and_reports_removed_lines(tmp_path: Path):
    from quincy_formats import parse_ias

    a, b = tmp_path / "a.ias", tmp_path / "b.ias"
    a.write_text(PROGRAM_B, encoding="ascii")
    b.write_text(PROGRAM_A, encoding="ascii")
    entries = diff_ias(parse_ias(PROGRAM_B), parse_ias(PROGRAM_A))
    assert len(_by_kind(entries, "removed")) == 1
    assert _by_kind(entries, "removed")[0].path.endswith(":3")


def test_diff_ias_identical_programs_have_no_entries(tmp_path: Path):
    a, b = tmp_path / "a.ias", tmp_path / "b.ias"
    a.write_text(PROGRAM_A, encoding="ascii")
    b.write_text(PROGRAM_A, encoding="ascii")
    assert diff_ias(a, b) == ()


def _drawing(points: tuple[tuple[float, float], ...]) -> PmdDrawing:
    return PmdDrawing("/mini000/S1.pmd", (PmdSegment(tuple(PmdPoint(l, r) for l, r in points)),))


def test_diff_pmd_paths_reports_segment_point_and_angle_deltas(tmp_path: Path):
    a, b = tmp_path / "a.pmd", tmp_path / "b.pmd"
    write_pmd(a, _drawing(((50.0, 120.0), (51.0, 121.0))))
    second = PmdDrawing("/mini000/S1.pmd", (
        PmdSegment((PmdPoint(50.0, 120.0), PmdPoint(55.0, 125.0))),
        PmdSegment((PmdPoint(70.0, 130.0),)),
    ))
    write_pmd(b, second)
    result = diff_pmd(a, b)
    assert isinstance(result, PmdDiff)
    assert result.segment_delta == 1
    assert result.point_delta == 1
    assert result.max_angle_delta_deg == 4.0


def test_diff_pmd_accepts_objects_and_is_zero_for_identical_drawings():
    drawing = _drawing(((50.0, 120.0),))
    assert diff_pmd(drawing, drawing) == PmdDiff(0, 0, 0.0)


def test_diff_pmd_bad_file_raises_pmd_structure_error(tmp_path: Path):
    bad = tmp_path / "bad.pmd"
    bad.write_bytes(b"\x02no-magic")
    with pytest.raises(PmdStructureError, match="magic"):
        diff_pmd(bad, bad)
