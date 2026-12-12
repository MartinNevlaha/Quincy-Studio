"""TDD tests for the canonical .pmd reader/writer."""

from __future__ import annotations

import math
import struct
from pathlib import Path

import pytest

from quincy_formats import PmdStructureError, parse_pmd, read_pmd, serialize_pmd, write_pmd


def test_parse_pmd_synthetic_fixture_returns_two_float32_points(synthetic_fixture_dir: Path):
    data = (synthetic_fixture_dir / "mini.pmd").read_bytes()

    drawing = parse_pmd(data, source_name="/mini/mini.pmd")

    assert drawing.source == "/mini/mini.pmd"
    assert len(drawing.segments) == 1
    assert len(drawing.segments[0].points) == 2
    assert drawing.segments[0].points[0].left_angle_deg == pytest.approx(50.0)
    assert drawing.segments[0].points[0].right_angle_deg == pytest.approx(120.0)
    assert drawing.segments[0].points[1].left_angle_deg == pytest.approx(51.5)
    assert drawing.segments[0].points[1].right_angle_deg == pytest.approx(121.25)


def test_read_pmd_accepts_host_path(synthetic_fixture_dir: Path):
    drawing = read_pmd(synthetic_fixture_dir / "mini.pmd")

    assert str(drawing.source).endswith("mini.pmd")
    assert len(drawing.segments) == 1


def test_parse_pmd_bad_magic_raises_pmd_structure_error_with_offset():
    with pytest.raises(PmdStructureError) as excinfo:
        parse_pmd(b"\x02\x00\x00\x00\x00", source_name="/bad.pmd")

    error = excinfo.value
    assert error.offset == 0
    assert error.segment_index is None
    assert error.path == "/bad.pmd"
    assert "magic" in str(error)


def test_parse_pmd_truncated_pair_raises_pmd_structure_error_with_offset(synthetic_fixture_dir: Path):
    truncated = (synthetic_fixture_dir / "mini.pmd").read_bytes()[:20]

    with pytest.raises(PmdStructureError) as excinfo:
        parse_pmd(truncated, source_name="/trunc.pmd")

    error = excinfo.value
    assert error.offset == 17
    assert error.segment_index == 0
    assert "offset 17" in str(error)


def test_parse_pmd_negative_count_raises_pmd_structure_error():
    data = b"\x01" + struct.pack("<i", -1)

    with pytest.raises(PmdStructureError) as excinfo:
        parse_pmd(data, source_name="/neg.pmd")

    assert excinfo.value.offset == 1
    assert "negative" in str(excinfo.value)


def test_parse_pmd_trailing_bytes_raises_pmd_structure_error_with_offset(synthetic_fixture_dir: Path):
    data = (synthetic_fixture_dir / "mini.pmd").read_bytes() + b"\x00"

    with pytest.raises(PmdStructureError) as excinfo:
        parse_pmd(data, source_name="/trail.pmd")

    assert excinfo.value.offset == 25
    assert "trailing" in str(excinfo.value)


def test_parse_pmd_non_finite_angle_raises_pmd_structure_error():
    data = b"\x01" + struct.pack("<i", 1) + struct.pack("<i", 1) + struct.pack("<ff", math.nan, 0.0)

    with pytest.raises(PmdStructureError) as excinfo:
        parse_pmd(data, source_name="/nan.pmd")

    assert excinfo.value.offset == 9
    assert "finite" in str(excinfo.value)


def test_write_pmd_roundtrip_is_byte_identical(synthetic_fixture_dir: Path, tmp_path: Path):
    path = synthetic_fixture_dir / "mini.pmd"
    original = path.read_bytes()

    write_pmd(tmp_path / "copy.pmd", read_pmd(path))

    assert (tmp_path / "copy.pmd").read_bytes() == original
    assert serialize_pmd(parse_pmd(original)) == original


def test_parse_pmd_reference_strawbe_s1_has_401_points(reference_roots: list[Path]):
    candidates = [root / "strawbe" / "S1.pmd" for root in reference_roots if (root / "strawbe" / "S1.pmd").is_file()]
    if not candidates:
        pytest.skip("reference strawbe/S1.pmd not present")
    data = candidates[0].read_bytes()
    assert len(data) == 3217

    drawing = parse_pmd(data, source_name="strawbe/S1.pmd")

    assert len(drawing.segments) == 1
    assert len(drawing.segments[0].points) == 401
    assert serialize_pmd(drawing) == data
