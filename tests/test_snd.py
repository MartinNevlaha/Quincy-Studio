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


def test_quincy_117_bias_quantization_and_playback():
    from struct import pack
    from quincy_formats.snd import ensure_robot_snd, pcm16_to_snd, snd_to_pcm16

    pcm = pack("<6h", -32768, -16, 0, 16, 32752, 32767)
    card = pack("<6H", 0, 2047, 2048, 2049, 4095, 4095)
    assert pcm16_to_snd(pcm) == card
    assert ensure_robot_snd(pcm) == ensure_robot_snd(card) == card
    assert snd_to_pcm16(card) == pack("<6h", -32768, -16, 0, 16, 32752, 32752)
    assert snd_to_pcm16(pcm) == pcm
    assert pcm16_to_snd(b"\x00\x00") == b"\x00\x08"
    for invalid in (b"", b"\x00"):
        with pytest.raises(SndFormatError):
            pcm16_to_snd(invalid)


def test_quincy_117_card_validator_catches_signed_audio_even_after_first_chunk(tmp_path):
    from quincy_formats import validate_sd_image, validate_snd

    (tmp_path / "Version.txt").write_bytes(b"117\n")
    (tmp_path / "Effects").mkdir()
    file = tmp_path / "Effects/ChargeModeSound.snd"
    file.write_bytes(b"\x00\x08" * 65536 + b"\xff\xff")
    assert [i.code for i in validate_sd_image(tmp_path).issues] == ["SND_SAMPLE_RANGE"]
    assert [i.code for i in validate_snd(read_snd(file), path=file.name)] == ["SND_SAMPLE_RANGE"]
    file.write_bytes(b"\x00\x08\xff\x07\xff\x0f")
    assert not validate_sd_image(tmp_path).issues
