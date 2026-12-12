"""Factory registry selecting a TTS/STT engine by name.

Adapter classes are imported lazily so selecting one engine never loads the
other engines' dependencies. Unknown names fail with :class:`AudioEngineError`
carrying the requested name, which lets callers drive the GPU -> CPU fallback.
"""

from __future__ import annotations

from .base import AudioEngineError, Synthesizer, Transcriber

SYNTHESIZER_NAMES = ("omni_voice", "piper")
TRANSCRIBER_NAMES = ("whisper_sk",)


def get_synthesizer(name: str) -> Synthesizer:
    """Return a synthesizer instance for a known engine name."""
    if name == "omni_voice":
        from .omni_voice import OmniVoiceSynthesizer

        return OmniVoiceSynthesizer()
    if name == "piper":
        from .piper import PiperSynthesizer

        return PiperSynthesizer()
    known = ", ".join(SYNTHESIZER_NAMES)
    raise AudioEngineError(
        f"unknown synthesizer {name!r}; known engines: {known}", engine=name
    )


def get_transcriber(name: str) -> Transcriber:
    """Return a transcriber instance for a known engine name."""
    if name == "whisper_sk":
        from .whisper_sk import WhisperTranscriber

        return WhisperTranscriber()
    known = ", ".join(TRANSCRIBER_NAMES)
    raise AudioEngineError(
        f"unknown transcriber {name!r}; known engines: {known}", engine=name
    )
