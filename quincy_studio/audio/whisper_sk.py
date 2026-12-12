"""Optional authoring-time Slovak STT via cached Whisper large-v3-turbo-sk.

This engine is NEVER on the robot path. It transcribes original reference
audio into *drafts* that a human must correct before they are used as TTS
input or shipped in a content set. The product uses the cached
``kinit/whisper-large-v3-turbo-sk`` snapshot (the ``matoog/...-ct2`` name in
``.stratus.json`` is a tooling artifact, not project source).

Heavy imports (transformers, torch) stay inside methods; no network access.
"""

from __future__ import annotations

import os
from pathlib import Path

from .base import DEFAULT_LANGUAGE, AudioBuffer, AudioEngineError

WHISPER_MODEL_ID = "kinit/whisper-large-v3-turbo-sk"


def default_whisper_path() -> Path:
    """Resolve the local HF cache snapshot for the Slovak Whisper model."""
    snapshots = (
        Path.home()
        / ".cache"
        / "huggingface"
        / "hub"
        / "models--kinit--whisper-large-v3-turbo-sk"
        / "snapshots"
    )
    candidates = sorted(path for path in snapshots.glob("*") if path.is_dir())
    return candidates[-1] if candidates else snapshots.parent


class WhisperTranscriber:
    """Authoring-only STT adapter implementing the ``Transcriber`` protocol."""

    name = "whisper_sk"

    def __init__(
        self,
        model_path: Path | None = None,
        *,
        device: str | int | None = None,
    ) -> None:
        self.model_path = (
            Path(model_path) if model_path is not None else default_whisper_path()
        )
        # ``device`` None -> auto: CUDA when available, else CPU. -1 / "cpu"
        # forces CPU. A GPU device makes transcription of many clips fast.
        self.device = device if device is not None else ("cuda:0" if self._cuda_available() else -1)

    @staticmethod
    def _cuda_available() -> bool:
        try:
            import torch

            return torch.cuda.is_available()
        except Exception:
            return False

    def _load_pipeline(self) -> object:
        try:
            from transformers import pipeline
        except ImportError as exc:
            raise AudioEngineError(
                "transformers is not installed; install the [audio-gpu] extra "
                "to use optional authoring-time STT",
                engine=self.name,
            ) from exc
        # Force offline through the canonical HF env vars *before* the pipeline
        # loads, so no download is attempted. ``local_files_only`` is NOT passed
        # to ``pipeline()``: transformers 5.x forwards unknown pipeline kwargs
        # into ``model.generate()``, which then rejects it (verified on 5.3.0).
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        return pipeline(
            "automatic-speech-recognition",
            model=str(self.model_path),
            device=self.device,
        )

    def available(self) -> bool:
        if not (self.model_path / "config.json").is_file():
            return False
        try:
            self._load_pipeline()
        except AudioEngineError:
            return False
        return True

    @staticmethod
    def _as_float_array(audio: AudioBuffer) -> object:
        import numpy as np

        samples = audio.samples
        if isinstance(samples, (bytes, bytearray, memoryview)):
            return np.frombuffer(bytes(samples), dtype="<i2").astype(np.float32) / 32768.0
        return np.asarray(samples, dtype=np.float32)

    def transcribe(
        self, audio: AudioBuffer, *, language: str = DEFAULT_LANGUAGE
    ) -> str:
        """Return a draft transcript that MUST be human-corrected."""
        pipeline = self._load_pipeline()
        result = pipeline(self._as_float_array(audio), language=language)
        if isinstance(result, dict):
            text = result.get("text", "")
        elif isinstance(result, list) and result and isinstance(result[0], dict):
            text = result[0].get("text", "")
        else:
            text = str(result)
        return str(text).strip()
