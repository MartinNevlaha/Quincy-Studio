"""OmniVoice GPU synthesizer (primary, Slovak).

The published backend API is ``OmniVoice.from_pretrained(...)`` followed by
``model.generate(text=..., language="sk", ...)``; the engine is kept behind
lazy imports so a missing backend never breaks the core suite, and the model
is always loaded from a local cache snapshot (no runtime downloads). Weights
are CC-BY-NC: use is restricted to personal/educational work.

Output is generated at 24 kHz and normalized to headerless 16 kHz int16 LE
``.snd`` PCM. No network access occurs at runtime: the model is loaded from a
local Hugging Face cache snapshot with ``local_files_only=True``.
"""

from __future__ import annotations

from pathlib import Path

from .base import (
    DEFAULT_LANGUAGE,
    DEFAULT_SAMPLE_RATE,
    AudioBuffer,
    AudioEngineError,
)
from .normalize import to_snd_pcm

OMNI_VOICE_MODEL_ID = "k2-fsa/OmniVoice"
OMNI_VOICE_SAMPLE_RATE = 24000


def default_omnivoice_path() -> Path:
    """Resolve the local HF cache snapshot for OmniVoice (never downloads)."""
    snapshots = (
        Path.home()
        / ".cache"
        / "huggingface"
        / "hub"
        / "models--k2-fsa--OmniVoice"
        / "snapshots"
    )
    candidates = sorted(path for path in snapshots.glob("*") if path.is_dir())
    return candidates[-1] if candidates else snapshots.parent


class OmniVoiceSynthesizer:
    """GPU TTS adapter implementing :class:`~quincy_studio.audio.base.Synthesizer`."""

    name = "omni_voice"

    def __init__(
        self,
        model_path: Path | None = None,
        *,
        device: str = "cuda:0",
        model_revision: str = OMNI_VOICE_MODEL_ID,
    ) -> None:
        self.model_path = Path(model_path) if model_path is not None else default_omnivoice_path()
        self.device = device
        self.model_revision = model_revision

    def _weights_present(self) -> bool:
        path = self.model_path
        if path.is_file():
            return path.stat().st_size > 0
        if path.is_dir():
            return any(child.is_file() for child in path.iterdir())
        return False

    @staticmethod
    def _import_backend() -> object:
        try:
            from omnivoice import OmniVoice
        except ImportError as exc:
            raise AudioEngineError(
                "omnivoice.OmniVoice is not importable; install the [audio-gpu] "
                "extra in a matching transformers 5.x environment (ADR-010)",
                engine="omni_voice",
            ) from exc
        return OmniVoice

    def _load_model(self, backend: object) -> object:
        factory = getattr(backend, "from_pretrained", None)
        if factory is None:
            raise AudioEngineError(
                "omnivoice backend exposes no from_pretrained() loader",
                engine=self.name,
            )
        try:
            import torch
        except ImportError as exc:
            raise AudioEngineError(
                "torch is required to load OmniVoice weights in float16",
                engine=self.name,
            ) from exc
        try:
            return factory(
                str(self.model_path),
                device_map=self.device,
                dtype=torch.float16,
                local_files_only=True,
            )
        except AudioEngineError:
            raise
        except Exception as exc:
            raise AudioEngineError(
                f"could not load OmniVoice weights from {self.model_path}: {exc}",
                engine=self.name,
            ) from exc

    @staticmethod
    def _extract_samples(result: object) -> object:
        # generate() returns a batch (list of 1-D arrays); this adapter handles
        # a single utterance, so take the first item.
        if isinstance(result, (list, tuple)) and result:
            result = result[0]
        if isinstance(result, dict):
            for key in ("audio", "samples", "waveform"):
                if key in result:
                    result = result[key]
                    break
        if hasattr(result, "cpu"):
            result = result.cpu()
        if hasattr(result, "numpy"):
            result = result.numpy()
        return result

    def available(self) -> bool:
        try:
            self._import_backend()
        except AudioEngineError:
            return False
        return self._weights_present()

    def synthesize(
        self, text: str, *, voice: str, language: str = DEFAULT_LANGUAGE
    ) -> AudioBuffer:
        """Synthesize one utterance; OmniVoice picks its own voice (``voice`` is
        accepted only to satisfy the shared Synthesizer protocol).
        """
        if not self._weights_present():
            raise AudioEngineError(
                f"OmniVoice weights not found at {self.model_path}; "
                "no download is attempted at runtime -- verify the local HF cache",
                engine=self.name,
            )
        backend = self._import_backend()
        model = self._load_model(backend)
        try:
            result = model.generate(
                text=text,
                language=language,
                num_step=32,
                position_temperature=0.0,
                class_temperature=0.0,
            )
        except AudioEngineError:
            raise
        except Exception as exc:
            raise AudioEngineError(
                f"OmniVoice synthesis failed for {language!r} text: {exc}",
                engine=self.name,
            ) from exc

        samples = self._extract_samples(result)
        sample_rate = getattr(model, "sampling_rate", OMNI_VOICE_SAMPLE_RATE)
        raw = AudioBuffer(samples=samples, sample_rate=sample_rate)
        pcm = to_snd_pcm(raw, target_rate=DEFAULT_SAMPLE_RATE)
        return AudioBuffer(
            samples=pcm,
            sample_rate=DEFAULT_SAMPLE_RATE,
            channels=1,
            sample_width=2,
        )
