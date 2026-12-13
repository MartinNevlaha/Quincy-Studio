"""Opt-in REAL Slovak TTS synthesis smoke tests (ADR-012, Task 1).

These tests load real model weights and synthesize real audio. They are never
part of the default run:

* the ``real_tts`` marker is registered in ``pyproject.toml``;
* a module-level ``skipif`` gates execution on ``QUINCY_RUN_REAL_TTS=1``.

This is the least invasive way to keep ``python3 -m pytest tests/ -q`` green,
GPU-free and download-free: no ``addopts`` and no ``conftest.py`` change are
needed, because an unset flag skips the tests outright. Use an explicit
``-m real_tts`` selection to run them inside the opt-in ``.venv-audio``
(ADR-010); the base environment is expected to fail on the missing/mismatched
backend until Task 2/3 fix the adapters.

TDD status: written RED on 2026-11-27 and observed failing with
``AudioEngineError: omnivoice backend exposes no from_pretrained() loader``
before the adapter was fixed. The adapter now uses the published
``OmniVoice.from_pretrained`` contract and this test is GREEN in the opt-in
``.venv-audio`` (2 passed). See ``docs/audio-gate-evidence.md``.
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from quincy_formats import SndClip, parse_snd, write_snd
from quincy_formats.snd import is_robot_snd, pcm16_to_snd, snd_to_pcm16
from quincy_studio.audio.base import AudioBuffer
from quincy_studio.audio.registry import get_synthesizer
from quincy_studio.audio.review import ClipReview, ClipState

TEXT = "Žltý vrabec, červená jahoda a šťastné deti v ôsmich kuchyniach."
EXPECTED_RATE = 16000
MIN_DURATION_S = 0.3
MIN_RMS = 0.001

pytestmark = [
    pytest.mark.real_tts,
    pytest.mark.skipif(
        os.environ.get("QUINCY_RUN_REAL_TTS") != "1",
        reason=(
            "real TTS is opt-in: set QUINCY_RUN_REAL_TTS=1 and run inside "
            ".venv-audio -- see docs/decisions/012-real-synthesis-smoke-tests.md"
        ),
    ),
]


def _assert_valid_snd(path: Path) -> bytes:
    """Check robot sample range, then measure the decoded mono waveform."""
    import numpy as np

    data = path.read_bytes()
    assert data, f"{path}: synthesized .snd is empty"
    assert len(data) % 2 == 0, (
        f"{path}: headerless int16 mono PCM needs an even byte length, "
        f"got {len(data)}"
    )
    assert not data.startswith(b"RIFF"), (
        f"{path}: .snd must be headerless PCM, found a RIFF/WAV header"
    )

    # Frame the raw bytes in memory so the stdlib wave module can validate the
    # format; no .wav adapter is assumed.
    assert is_robot_snd(data)
    playback = snd_to_pcm16(data)
    framed = io.BytesIO()
    with wave.open(framed, "wb") as encoded:
        encoded.setnchannels(1)
        encoded.setsampwidth(2)
        encoded.setframerate(EXPECTED_RATE)
        encoded.writeframes(playback)
    framed.seek(0)
    with wave.open(framed, "rb") as decoded:
        assert decoded.getnchannels() == 1, f"{path}: expected mono audio"
        assert decoded.getsampwidth() == 2, f"{path}: expected 16-bit samples"
        assert decoded.getframerate() == EXPECTED_RATE, (
            f"{path}: expected {EXPECTED_RATE} Hz, got {decoded.getframerate()} Hz"
        )
        assert decoded.getnframes() * 2 == len(data), (
            f"{path}: WAV framing disagrees with the raw byte length"
        )

    parse_snd(data, source_name=str(path))

    samples = np.frombuffer(playback, dtype="<i2").astype(np.float64) / 32768.0
    rms = float(np.sqrt(np.mean(np.square(samples))))
    duration_s = len(data) / (EXPECTED_RATE * 2)
    assert duration_s >= MIN_DURATION_S, (
        f"{path}: duration {duration_s:.3f}s < {MIN_DURATION_S}s"
    )
    assert rms > MIN_RMS, f"{path}: RMS {rms:.6f} <= {MIN_RMS} (silent/near-silent)"
    return data


def _write_and_check(buffer: object, path: Path) -> bytes:
    """Write the synthesized buffer through write_snd and validate the file."""
    assert isinstance(buffer, AudioBuffer), (
        f"synthesize() must return an AudioBuffer, got {type(buffer).__name__}"
    )
    assert buffer.sample_rate == EXPECTED_RATE, (
        f"adapter must normalize to {EXPECTED_RATE} Hz, got {buffer.sample_rate}"
    )
    assert buffer.channels == 1, f"adapter must output mono, got {buffer.channels} channels"
    assert buffer.sample_width == 2, (
        f"adapter must output 16-bit PCM, got {buffer.sample_width} bytes/sample"
    )
    clip = SndClip(
        source=str(path),
        pcm=pcm16_to_snd(bytes(buffer.samples)),
        sample_rate=buffer.sample_rate,
        channels=buffer.channels,
        sample_width_bytes=buffer.sample_width,
    )
    write_snd(path, clip)
    return _assert_valid_snd(path)


def _record_evidence(engine: str, model: str, data: bytes) -> None:
    """Record gate evidence: unapproved review state, hash and peak VRAM."""
    review = ClipReview(clip_id=f"real-smoke-{engine}")
    review.start_synthesis()
    review.mark_generated(engine=engine, model=model)
    assert review.state is ClipState.NESCHVALENE, (
        "generated clips must await human listening before approval"
    )
    digest = hashlib.sha256(data).hexdigest()
    print(
        f"[real_tts] engine={engine} model={model} bytes={len(data)} "
        f"sha256={digest} state={review.state.value}"
    )
    if shutil.which("nvidia-smi") is not None:
        try:
            result = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=memory.used",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            print(f"[real_tts] nvidia-smi memory.used MiB: {result.stdout.strip()}")
        except (subprocess.SubprocessError, OSError) as exc:
            print(f"[real_tts] nvidia-smi snapshot unavailable: {exc}")


def test_omni_voice_real_synthesis_writes_valid_slovak_snd(tmp_path, monkeypatch):
    """Real OmniVoice SK speech must become a non-silent 16 kHz mono .snd."""
    synth = get_synthesizer("omni_voice")
    assert synth.name == "omni_voice"

    calls: dict[str, object] = {}
    wrapped: list[object] = []

    # The base env has no omnivoice at all: leave the module untouched so the
    # adapter's own contextual AudioEngineError is the observed failure there.
    try:
        import omnivoice
    except ImportError:
        omnivoice = None

    if omnivoice is not None:
        real_from_pretrained = omnivoice.OmniVoice.from_pretrained

        class _SpyModel:
            """Pass-through proxy recording kwargs and sampling-rate use."""

            def __init__(self, model: object) -> None:
                self._model = model
                self.sampling_rate_accessed = False

            @property
            def sampling_rate(self) -> int:
                self.sampling_rate_accessed = True
                return int(self._model.sampling_rate)

            def generate(self, *args: object, **kwargs: object) -> object:
                calls["generate_args"] = args
                calls["generate_kwargs"] = kwargs
                return self._model.generate(*args, **kwargs)

            def __getattr__(self, name: str) -> object:
                return getattr(self._model, name)

        def _spy_from_pretrained(*args: object, **kwargs: object) -> _SpyModel:
            calls["load_kwargs"] = kwargs
            spy = _SpyModel(real_from_pretrained(*args, **kwargs))
            wrapped.append(spy)
            return spy

        monkeypatch.setattr(
            omnivoice.OmniVoice, "from_pretrained", _spy_from_pretrained
        )

    buffer = synth.synthesize(TEXT, voice="sk-female", language="sk")

    generate_kwargs = calls.get("generate_kwargs", {})
    assert generate_kwargs.get("language") == "sk", (
        "OmniVoice adapter must pass language='sk'; " f"got generate kwargs {generate_kwargs!r}"
    )
    assert wrapped, "OmniVoice adapter must load weights via OmniVoice.from_pretrained"
    assert wrapped[0].sampling_rate_accessed is True, (
        "OmniVoice adapter must derive resampling from model.sampling_rate "
        "instead of a hardcoded constant"
    )

    output = tmp_path / "omni_voice_sk.snd"
    data = _write_and_check(buffer, output)
    _record_evidence("omni_voice", "k2-fsa/OmniVoice", data)


def test_piper_real_synthesis_writes_valid_slovak_snd(tmp_path):
    """Real Piper SK speech must become a non-silent 16 kHz mono .snd."""
    configured = os.environ.get("QUINCY_PIPER_MODEL_DIR", "").strip()
    if not configured:
        pytest.skip(
            "QUINCY_PIPER_MODEL_DIR is unset; point it at the one-time downloaded "
            "sherpa-onnx sk_SK-lili-medium bundle (ADR-011)"
        )
    model_dir = Path(configured).expanduser()
    missing = [name for name in ("tokens.txt", "espeak-ng-data") if not (model_dir / name).exists()]
    if not any(model_dir.glob("*.onnx")):
        missing.append("*.onnx")
    if missing:
        pytest.skip(
            f"Piper bundle at {model_dir} is incomplete (missing: "
            f"{', '.join(missing)})"
        )

    synth = get_synthesizer("piper")
    assert synth.name == "piper"
    buffer = synth.synthesize(TEXT, voice="sk_SK-lili-medium", language="sk")

    output = tmp_path / "piper_sk.snd"
    data = _write_and_check(buffer, output)
    _record_evidence("piper", "vits-piper-sk_SK-lili-medium", data)
