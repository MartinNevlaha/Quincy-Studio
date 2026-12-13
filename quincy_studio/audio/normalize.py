"""Deterministic conversion of engine audio to headerless 16 kHz int16 LE PCM.

This is the internal signed PCM16 used by speech engines and computer players.
The SD export encodes it with quincy_formats.snd.pcm16_to_snd. Resampling uses a fixed FIR window
(``scipy.signal.resample_poly``) so the same input always produces the same
bytes -- no randomness, no PIL/ffmpeg version dependence.
"""

from __future__ import annotations

from math import gcd

from .base import AudioBuffer

DEFAULT_TARGET_RATE = 16000
_RESAMPLE_WINDOW = ("kaiser", 5.0)


def _as_float_mono(samples: object, channels: int) -> object:
    """Return a 1-D numpy float64 array, mixing channels down to mono."""
    import numpy as np

    if isinstance(samples, (bytes, bytearray, memoryview)):
        raw = np.frombuffer(bytes(samples), dtype="<i2").astype(np.float64)
        array = raw / 32768.0
    else:
        array = np.asarray(samples, dtype=np.float64)

    if array.ndim == 2:
        if array.shape[1] != channels:
            raise ValueError(
                f"sample matrix has {array.shape[1]} columns but buffer "
                f"declares {channels} channels"
            )
        array = array.mean(axis=1)
    elif array.ndim != 1:
        raise ValueError(f"expected 1-D or 2-D samples, got {array.ndim} dimensions")
    return array


def to_snd_pcm(buffer: AudioBuffer, *, target_rate: int = DEFAULT_TARGET_RATE) -> bytes:
    """Normalize ``buffer`` into headerless 16 kHz mono int16 LE bytes.

    If the input already is int16 LE bytes at ``target_rate`` it is returned
    unchanged, which guarantees byte-for-byte determinism for passthrough.
    """
    import numpy as np
    from scipy.signal import resample_poly

    samples = buffer.samples
    if (
        buffer.sample_rate == target_rate
        and buffer.sample_width == 2
        and isinstance(samples, (bytes, bytearray, memoryview))
    ):
        return bytes(samples)

    array = _as_float_mono(samples, buffer.channels)
    if array.size == 0:
        return b""

    if buffer.sample_rate != target_rate:
        divisor = gcd(buffer.sample_rate, target_rate)
        up = target_rate // divisor
        down = buffer.sample_rate // divisor
        array = resample_poly(array, up, down, window=_RESAMPLE_WINDOW)

    clipped = np.clip(array, -1.0, 1.0)
    int16 = np.rint(clipped * 32767.0).astype("<i2")
    return int16.tobytes()
