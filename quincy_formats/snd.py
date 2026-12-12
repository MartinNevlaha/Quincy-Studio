"""Read and write headerless signed 16-bit little-endian mono PCM (.snd)."""

from __future__ import annotations

from pathlib import Path

from .errors import SndFormatError
from .models import SndClip

DEFAULT_SAMPLE_RATE = 16000
DEFAULT_CHANNELS = 1
DEFAULT_SAMPLE_WIDTH_BYTES = 2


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
