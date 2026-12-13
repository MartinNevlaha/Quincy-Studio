"""Quincy uses unsigned 12-bit samples in 16-bit LE words, at 16 kHz mono.

Keep the raw file representation intact for copies, backups and round trips.
Convert at the boundary with signed PCM16 synthesizers and playback devices.
"""

from __future__ import annotations

from array import array
from pathlib import Path
import sys

from .errors import SndFormatError
from .models import SndClip

DEFAULT_SAMPLE_RATE = 16000
DEFAULT_CHANNELS = 1
DEFAULT_SAMPLE_WIDTH_BYTES = 2


def is_robot_snd(data: bytes) -> bool:
    """All four high bits in every word must be zero on a Quincy 117 card."""
    return bool(data) and len(data) % 2 == 0 and max(data[1::2]) <= 0x0F


def _little_endian(words: array) -> array:
    if sys.byteorder != "little":
        words.byteswap()
    return words


def pcm16_to_snd(pcm: bytes) -> bytes:
    """Quantize signed PCM16 LE, rounding to nearest and mapping silence to 0x0800."""
    parse_snd(pcm)
    samples = _little_endian(array("h", pcm))
    encoded = array("H", (min(4095, (s + 32768 + 8) >> 4) for s in samples))
    return _little_endian(encoded).tobytes()


def snd_to_pcm16(data: bytes) -> bytes:
    """Expand robot samples for playback. Older Studio packages contain signed PCM16."""
    parse_snd(data)
    if not is_robot_snd(data) or not any(data):
        return data
    words = _little_endian(array("H", data))
    decoded = array("h", ((word - 2048) << 4 for word in words))
    return _little_endian(decoded).tobytes()


def ensure_robot_snd(data: bytes) -> bytes:
    """Migrate older signed Studio recordings once when preparing an SD overlay."""
    return data if is_robot_snd(data) and any(data) else pcm16_to_snd(data)


def parse_snd(data: bytes, *, source_name: str | Path | None = None) -> SndClip:
    """Wrap raw PCM bytes in a clip, checking the format invariants."""
    source = str(source_name) if source_name is not None else None
    if not data:
        raise SndFormatError(source, "empty PCM data")
    if len(data) % (DEFAULT_CHANNELS * DEFAULT_SAMPLE_WIDTH_BYTES) != 0:
        raise SndFormatError(
            source,
            f"odd byte count {len(data)}: 16-bit mono PCM needs an even length",
        )
    return SndClip(source, data)


def serialize_snd(clip: SndClip) -> bytes:
    """Return exactly the PCM payload; .snd files carry no header."""
    if clip.sample_rate != DEFAULT_SAMPLE_RATE:
        raise SndFormatError(
            clip.source,
            f"unsupported sample rate {clip.sample_rate}; expected {DEFAULT_SAMPLE_RATE}",
        )
    if clip.channels != DEFAULT_CHANNELS or clip.sample_width_bytes != DEFAULT_SAMPLE_WIDTH_BYTES:
        raise SndFormatError(
            clip.source,
            f"unsupported PCM layout: {clip.channels} channel(s), "
            f"{clip.sample_width_bytes} byte(s) per sample; expected mono 16-bit",
        )
    if len(clip.pcm) % (clip.channels * clip.sample_width_bytes) != 0:
        raise SndFormatError(
            clip.source,
            f"odd byte count {len(clip.pcm)}: 16-bit mono PCM needs an even length",
        )
    return clip.pcm


def read_snd(path: Path | str) -> SndClip:
    """Read a .snd file from the host filesystem."""
    return parse_snd(Path(path).read_bytes(), source_name=str(path))


def write_snd(path: Path | str, clip: SndClip) -> None:
    """Write a .snd file; the caller owns backup and verification safety."""
    Path(path).write_bytes(serialize_snd(clip))
