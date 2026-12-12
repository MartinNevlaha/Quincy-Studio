"""TDD tests for headerless 16 kHz mono PCM (.snd) handling."""

from __future__ import annotations

from pathlib import Path

import pytest

from quincy_formats import SndClip, SndFormatError, parse_snd, read_snd, serialize_snd, write_snd


def test_read_snd_synthetic_fixture_computes_sample_count_and_duration(synthetic_fixture_dir: Path):
    clip = read_snd(synthetic_fixture_dir / "mini.snd")

    assert clip.sample_rate == 16000
    assert clip.channels == 1
    assert clip.sample_width_bytes == 2
    assert clip.sample_count == 160
    assert clip.duration_ms == 10
    assert str(clip.source).endswith("mini.snd")


def test_parse_snd_empty_raises_snd_format_error():
    with pytest.raises(SndFormatError) as excinfo:
        parse_snd(b"", source_name="/empty.snd")

    assert excinfo.value.path == "/empty.snd"
    assert "empty" in str(excinfo.value)


def test_parse_snd_odd_byte_count_raises_snd_format_error():
    with pytest.raises(SndFormatError) as excinfo:
        parse_snd(b"\x01\x02\x03", source_name="/odd.snd")

    assert "odd" in str(excinfo.value).lower()
    assert "3" in str(excinfo.value)


def test_write_snd_roundtrip_is_byte_identical(synthetic_fixture_dir: Path, tmp_path: Path):
    original = (synthetic_fixture_dir / "mini.snd").read_bytes()

    write_snd(tmp_path / "copy.snd", parse_snd(original, source_name="/mini.snd"))

    assert (tmp_path / "copy.snd").read_bytes() == original
    assert serialize_snd(SndClip(None, original)) == original


def test_serialize_snd_rejects_non_standard_audio_metadata():
    clip = SndClip("/x.snd", b"\x00\x00", sample_rate=44100)

    with pytest.raises(SndFormatError) as excinfo:
        serialize_snd(clip)

    assert "44100" in str(excinfo.value)
    assert "16000" in str(excinfo.value)


def test_read_snd_reference_strawbe_s00_has_55396_samples(reference_roots: list[Path]):
    candidates = [
        root / "strawbe" / "S00.snd"
        for root in reference_roots
        if (root / "strawbe" / "S00.snd").is_file()
    ]
    if not candidates:
        pytest.skip("reference strawbe/S00.snd not present")
    data = candidates[0].read_bytes()
    assert len(data) == 110792

    clip = parse_snd(data, source_name="strawbe/S00.snd")

    assert clip.sample_count == 55396
    assert clip.duration_ms == 3462
    assert serialize_snd(clip) == data
