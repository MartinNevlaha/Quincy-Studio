"""Audio synthesis, transcription, normalization and approval gate.

Importing this package loads no heavy ML dependencies; engine backends are
imported lazily inside adapter methods.
"""

from .base import (
    AudioBuffer,
    AudioEngineError,
    Synthesizer,
    Transcriber,
)
from .normalize import to_snd_pcm
from .registry import get_synthesizer, get_transcriber
from .review import (
    ClipReview,
    ClipState,
    InvalidTransitionError,
    ReviewError,
    UnapprovedClipError,
    add_to_set,
)

__all__ = [
    "AudioBuffer",
    "AudioEngineError",
    "Synthesizer",
    "Transcriber",
    "to_snd_pcm",
    "get_synthesizer",
    "get_transcriber",
    "ClipReview",
    "ClipState",
    "ReviewError",
    "InvalidTransitionError",
    "UnapprovedClipError",
    "add_to_set",
]
