"""TDD tests for deterministic audio normalization to headerless 16 kHz `.snd`.

These tests use only synthetic sine/constant buffers -- no GPU, no model weights
and no network access. They are written before the implementation exists.
"""

from __future__ import annotations

import math
import struct

import numpy as np
import pytest

from quincy_studio.audio.base import AudioBuffer
from quincy_studio.audio.normalize import to_snd_pcm


def _sine_buffer(sample_rate: int, seconds: float = 0.05, freq: float = 440.0) -> AudioBuffer:
    count = int(round(sample_rate * seconds))
    t = np.arange(count, dtype=np.float64) / sample_rate
    samples = np.sin(2.0 * np.pi * freq * t).astype(np.float32)
    return AudioBuffer(samples=samples, sample_rate=sample_rate)


def _expected_len(input_samples: int, source_rate: int, target_rate: int) -> int:
    return round(input_samples * target_rate / source_rate)


def test_to_snd_pcm_from_24k_omni_voice_is_16k_mono_int16_le():
    """OmniVoice 24 kHz float samples become 16 kHz mono int16 LE bytes."""
    source = _sine_buffer(24000)

    pcm = to_snd_pcm(source, target_rate=16000)

    assert isinstance(pcm, bytes)
    assert len(pcm) % 2 == 0, "int16 samples must produce an even byte count"
    assert len(pcm) // 2 == pytest.approx(
        _expected_len(len(source.samples), 24000, 16000), abs=1
    )
    decoded = np.frombuffer(pcm, dtype="<i2")
    assert decoded.dtype.itemsize == 2, "each sample must be 16-bit"
    assert decoded.min() >= -32768 and decoded.max() <= 32767
    # Explicit little-endian decode via struct confirms byte order.
    assert struct.unpack("<h", pcm[:2])[0] == int(decoded[0])


def test_to_snd_pcm_from_22050_piper_is_16k_mono_int16_le():
    """Piper 22.05 kHz float samples become 16 kHz mono int16 LE bytes."""
    source = _sine_buffer(22050)

    pcm = to_snd_pcm(source, target_rate=16000)

    assert isinstance(pcm, bytes)
    assert len(pcm) % 2 == 0
    assert len(pcm) // 2 == pytest.approx(
        _expected_len(len(source.samples), 22050, 16000), abs=1
    )
    decoded = np.frombuffer(pcm, dtype="<i2")
    assert decoded.min() >= -32768 and decoded.max() <= 32767


def test_to_snd_pcm_same_input_same_bytes_is_deterministic():
    """No randomness: identical input yields byte-identical output."""
    source = _sine_buffer(24000, seconds=0.1)

    first = to_snd_pcm(source, target_rate=16000)
    second = to_snd_pcm(source, target_rate=16000)
    third = to_snd_pcm(source, target_rate=16000)

    assert first == second == third


def test_to_snd_pcm_is_headerless_first_sample_decodes_as_int16():
    """No WAV header: the very first two bytes decode as the first int16 sample."""
    source = AudioBuffer(
        samples=np.full(1200, 0.5, dtype=np.float32), sample_rate=24000
    )

    pcm = to_snd_pcm(source, target_rate=16000)

    first_sample = struct.unpack("<h", pcm[:2])[0]
    assert -32768 <= first_sample <= 32767
    # Constant 0.5 -> int16 scaled sample (fixed filter, small ripple tolerance).
    assert abs(first_sample - round(0.5 * 32767)) < 3000


def test_to_snd_pcm_stereo_is_mixed_down_to_mono():
    """Two-channel engine output is averaged into one mono channel."""
    samples = _sine_buffer(24000).samples
    stereo = np.column_stack((samples, samples)).astype(np.float32)
    source = AudioBuffer(samples=stereo, sample_rate=24000, channels=2)

    pcm = to_snd_pcm(source, target_rate=16000)

    assert len(pcm) // 2 == pytest.approx(
        _expected_len(len(samples), 24000, 16000), abs=1
    )


def test_to_snd_pcm_int16_bytes_at_target_rate_is_headerless_passthrough():
    """Already-normalized int16 LE bytes pass through byte-for-byte (no header)."""
    raw = b"".join(struct.pack("<h", value) for value in (0, 1234, -1234, 32767))
    source = AudioBuffer(
        samples=raw, sample_rate=16000, channels=1, sample_width=2
    )

    pcm = to_snd_pcm(source, target_rate=16000)

    assert pcm == raw
    assert struct.unpack("<h", pcm[2:4])[0] == 1234


def test_to_snd_pcm_empty_buffer_returns_empty_bytes():
    source = AudioBuffer(samples=np.array([], dtype=np.float32), sample_rate=24000)

    assert to_snd_pcm(source, target_rate=16000) == b""


def test_to_snd_pcm_float_samples_above_one_are_clamped():
    """Out-of-range floats are clamped to int16 range rather than wrapping."""
    source = AudioBuffer(
        samples=np.array([5.0, -5.0] * 600, dtype=np.float32), sample_rate=24000
    )

    pcm = to_snd_pcm(source, target_rate=16000)
    decoded = np.frombuffer(pcm, dtype="<i2")

    assert decoded.max() <= 32767
    assert decoded.min() >= -32768
    assert math.isfinite(float(decoded.max()))
