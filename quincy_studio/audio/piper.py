"""Piper CPU TTS fallback (Slovak Lili, medium) via sherpa-onnx.

The voice bundle is provisioned once, explicitly, into
``models/piper/sk_SK-lili-medium`` (or a directory named by
``QUINCY_PIPER_MODEL_DIR``). ADR-011 pins the sherpa-onnx tarball and its
SHA-256; the bundled ``MODEL_CARD`` declares the voice dataset licence CC0.
This adapter never downloads anything at runtime.

Generated audio is normalized from the engine's own sample rate (read from
``GeneratedAudio.sample_rate``) to headerless 16 kHz int16 LE ``.snd`` PCM.
Heavy imports stay inside methods.
"""

from __future__ import annotations

import os
from pathlib import Path

from .base import (
    DEFAULT_LANGUAGE,
    DEFAULT_SAMPLE_RATE,
    AudioBuffer,
    AudioEngineError,
)
from .normalize import to_snd_pcm

PIPER_MODEL_ID = "vits-piper-sk_SK-lili-medium"
PIPER_VOICE = "sk_SK-lili-medium"
PIPER_MODEL_FILENAME = f"{PIPER_VOICE}.onnx"
# Documented native rate of this voice; the actual rate always comes from the
# generated audio and is never silently assumed (ADR-011).
PIPER_SAMPLE_RATE = 22050
REQUIRED_MODEL_FILES = (PIPER_MODEL_FILENAME, "tokens.txt")
REQUIRED_MODEL_DIRS = ("espeak-ng-data",)
_MODEL_DIR_ENV = "QUINCY_PIPER_MODEL_DIR"
_VENDORED_MODEL_DIR = (
    Path(__file__).resolve().parents[2] / "models" / "piper" / PIPER_VOICE
)


def default_piper_model_path() -> Path:
    """Resolve the local Piper voice directory (never downloads)."""
    configured = os.environ.get(_MODEL_DIR_ENV, "").strip()
    if configured:
        return Path(configured).expanduser()
    return _VENDORED_MODEL_DIR


class PiperSynthesizer:
    """CPU TTS adapter implementing :class:`~quincy_studio.audio.base.Synthesizer`."""

    name = "piper"

    def __init__(self, model_path: Path | None = None) -> None:
        self._tts = None
        self.model_path = (
            Path(model_path) if model_path is not None else default_piper_model_path()
        )

    def _model_files_present(self) -> bool:
        return all(
            (self.model_path / name).is_file() for name in REQUIRED_MODEL_FILES
        ) and all((self.model_path / name).is_dir() for name in REQUIRED_MODEL_DIRS)

    @staticmethod
    def _import_backend() -> object:
        try:
            import sherpa_onnx
        except ImportError as exc:
            raise AudioEngineError(
                "sherpa-onnx is not installed; install the [audio-cpu] extra to "
                "use the Piper fallback",
                engine="piper",
            ) from exc
        return sherpa_onnx

    def _build_tts(self, backend: object) -> object:
        config = backend.OfflineTtsConfig(
            model=backend.OfflineTtsModelConfig(
                vits=backend.OfflineTtsVitsModelConfig(
                    model=str(self.model_path / PIPER_MODEL_FILENAME),
                    tokens=str(self.model_path / "tokens.txt"),
                    data_dir=str(self.model_path / "espeak-ng-data"),
                    # Keep letter names and short Slovak hints consistent across takes.
                    noise_scale=0.25,
                    noise_scale_w=0.10,
                ),
                num_threads=1,
                provider="cpu",
            )
        )
        return backend.OfflineTts(config)

    def available(self) -> bool:
        if not self._model_files_present():
            return False
        try:
            self._import_backend()
        except AudioEngineError:
            return False
        return True

    def synthesize(
        self, text: str, *, voice: str = PIPER_VOICE, language: str = DEFAULT_LANGUAGE
    ) -> AudioBuffer:
        if not self._model_files_present():
            required = ", ".join((*REQUIRED_MODEL_FILES, *REQUIRED_MODEL_DIRS))
            raise AudioEngineError(
                f"Piper model {PIPER_MODEL_ID} is incomplete at {self.model_path} "
                f"(required: {required}); provision the pinned bundle once "
                f"(ADR-011) and set {_MODEL_DIR_ENV} if it lives outside "
                f"{_VENDORED_MODEL_DIR} -- no automatic download is performed",
                engine=self.name,
            )
        try:
            if self._tts is None:
                self._tts = self._build_tts(self._import_backend())
            audio = self._tts.generate(text, sid=0, speed=1.0)
        except AudioEngineError:
            raise
        except Exception as exc:
            raise AudioEngineError(
                f"Piper synthesis failed for {language!r} text: {exc}",
                engine=self.name,
            ) from exc

        try:
            sample_rate = int(audio.sample_rate)
        except (AttributeError, TypeError, ValueError) as exc:
            raise AudioEngineError(
                f"Piper backend returned no valid sample rate for {language!r} "
                f"text; cannot normalize to {DEFAULT_SAMPLE_RATE} Hz",
                engine=self.name,
            ) from exc
        if sample_rate <= 0:
            raise AudioEngineError(
                f"Piper backend returned an invalid sample rate ({sample_rate}); "
                f"cannot normalize to {DEFAULT_SAMPLE_RATE} Hz",
                engine=self.name,
            )

        import numpy as np

        samples = np.asarray(audio.samples, dtype=np.float32)
        raw = AudioBuffer(samples=samples, sample_rate=sample_rate)
        pcm = to_snd_pcm(raw, target_rate=DEFAULT_SAMPLE_RATE)
        return AudioBuffer(
            samples=pcm,
            sample_rate=DEFAULT_SAMPLE_RATE,
            channels=1,
            sample_width=2,
        )
