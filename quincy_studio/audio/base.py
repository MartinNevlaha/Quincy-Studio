"""Core audio contracts shared by every TTS/STT adapter.

This module is stdlib-only. Heavy libraries (torch, transformers, sherpa_onnx,
numpy, scipy) are imported lazily inside adapter methods, so importing the
audio package never loads them.

``AudioEngineError`` is the canonical error from ``quincy_formats.errors``,
re-exported here so adapters and the CLI catch the same type. Its ``engine``
attribute identifies the responsible adapter ("omni_voice", "piper",
"whisper_sk") so callers can offer the next engine in the fallback chain.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from quincy_formats.errors import AudioEngineError

DEFAULT_SAMPLE_RATE = 16000
DEFAULT_LANGUAGE = "sk"


@dataclass(frozen=True, slots=True)
class AudioBuffer:
    """Engine output (or normalized PCM) plus its format metadata.

    ``samples`` is either an engine-native numpy array (float32) or, once
    normalized, headerless int16 little-endian ``bytes``. ``sample_width`` is
    the byte width of one sample: 4 for float32 arrays, 2 for normalized PCM.
    """

    samples: object
    sample_rate: int
    channels: int = 1
    sample_width: int = 4


@runtime_checkable
class Synthesizer(Protocol):
    """Text-to-speech engine contract."""

    name: str

    def synthesize(
        self, text: str, *, voice: str, language: str = DEFAULT_LANGUAGE
    ) -> AudioBuffer: ...

    def available(self) -> bool: ...


@runtime_checkable
class Transcriber(Protocol):
    """Optional authoring-time speech-to-text contract.

    Transcripts are drafts that MUST be human-corrected before they are used
    as synthesis input or shipped in a content set.
    """

    name: str

    def transcribe(
        self, audio: AudioBuffer, *, language: str = DEFAULT_LANGUAGE
    ) -> str: ...

    def available(self) -> bool: ...
