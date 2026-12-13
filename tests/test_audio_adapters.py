"""TDD tests for audio adapters, registry and the approval gate.

Every heavy backend is mocked through ``sys.modules`` / injected objects; the
tests run without a GPU, model weights, or network access. Written before the
adapter implementations exist.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from quincy_studio.audio.base import (
    AudioBuffer,
    AudioEngineError,
    Synthesizer,
    Transcriber,
)
from quincy_studio.audio.review import (
    ClipReview,
    ClipState,
    InvalidTransitionError,
    UnapprovedClipError,
    add_to_set,
)
from quincy_studio.audio.registry import get_synthesizer, get_transcriber


# --------------------------------------------------------------------------- #
# Fake backends
# --------------------------------------------------------------------------- #
class _FakeOmniModel:
    sampling_rate = 24000

    def __init__(self) -> None:
        self.kwargs: dict = {}

    def generate(self, **kwargs):
        self.kwargs = kwargs
        count = 2400  # 0.1 s at 24 kHz
        t = np.arange(count, dtype=np.float64) / self.sampling_rate
        samples = np.sin(2.0 * np.pi * 440.0 * t).astype(np.float32)
        return [samples]  # real generate() returns a list of 1-D arrays


def _fake_omnivoice_module(model: _FakeOmniModel) -> types.ModuleType:
    """Mirror the published API: OmniVoice.from_pretrained(), not a module fn."""
    module = types.ModuleType("omnivoice")

    class OmniVoice:
        @staticmethod
        def from_pretrained(path, **kwargs):
            module.loaded_path = path
            module.loaded_kwargs = kwargs
            return model

    module.OmniVoice = OmniVoice
    return module


def _fake_sherpa_module(sample_rate: int = 22050) -> types.ModuleType:
    module = types.ModuleType("sherpa_onnx")

    class _Config:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    module.OfflineTtsConfig = _Config
    module.OfflineTtsModelConfig = _Config
    module.OfflineTtsVitsModelConfig = _Config

    class _Tts:
        def __init__(self, config):
            module.created_config = config

        def generate(self, text, **kwargs):
            module.generated_text = text
            module.generated_kwargs = kwargs
            count = round(0.1 * sample_rate)  # 0.1 s at the engine's own rate
            t = np.arange(count, dtype=np.float64) / sample_rate
            samples = np.sin(2.0 * np.pi * 440.0 * t).astype(np.float32)
            return SimpleNamespace(samples=samples.tolist(), sample_rate=sample_rate)

    module.OfflineTts = _Tts
    return module


def _piper_model_dir(tmp_path) -> object:
    """Mirror the pinned sherpa-onnx bundle layout (ADR-011)."""
    directory = tmp_path / "sk_SK-lili-medium"
    directory.mkdir()
    (directory / "sk_SK-lili-medium.onnx").write_bytes(b"fake")
    (directory / "tokens.txt").write_text("a\nb\n", encoding="utf-8")
    (directory / "espeak-ng-data").mkdir()
    (directory / "MODEL_CARD").write_text(
        "dataset licence: CC0\n", encoding="utf-8"
    )
    return directory


def _approved_clip(clip_id: str = "L01") -> ClipReview:
    clip = ClipReview(clip_id=clip_id)
    clip.start_synthesis()
    clip.mark_generated(engine="omni_voice", model="k2-fsa/OmniVoice@3fc979")
    clip.mark_listened()
    clip.approve(timestamp="2026-11-27T12:00:00+00:00")
    return clip


# --------------------------------------------------------------------------- #
# Protocol conformance
# --------------------------------------------------------------------------- #
def test_omni_voice_synthesizer_satisfies_synthesizer_protocol():
    from quincy_studio.audio.omni_voice import OmniVoiceSynthesizer

    assert isinstance(OmniVoiceSynthesizer(), Synthesizer)


def test_piper_synthesizer_satisfies_synthesizer_protocol():
    from quincy_studio.audio.piper import PiperSynthesizer

    assert isinstance(PiperSynthesizer(), Synthesizer)


def test_whisper_transcriber_satisfies_transcriber_protocol():
    from quincy_studio.audio.whisper_sk import WhisperTranscriber

    assert isinstance(WhisperTranscriber(), Transcriber)


# --------------------------------------------------------------------------- #
# OmniVoice adapter
# --------------------------------------------------------------------------- #
def test_omni_voice_synthesize_with_mocked_backend_returns_normalized_buffer(
    tmp_path, monkeypatch
):
    from quincy_studio.audio.omni_voice import OmniVoiceSynthesizer

    model = _FakeOmniModel()
    fake = _fake_omnivoice_module(model)
    weights = tmp_path / "weights"
    weights.mkdir()
    (weights / "model.safetensors").write_bytes(b"fake")
    monkeypatch.setitem(sys.modules, "omnivoice", fake)

    synth = OmniVoiceSynthesizer(model_path=weights)
    buffer = synth.synthesize("Toto je jahoda.", voice="sk-female", language="sk")

    assert isinstance(buffer, AudioBuffer)
    assert buffer.sample_rate == 16000
    assert buffer.sample_width == 2
    assert buffer.channels == 1
    assert isinstance(buffer.samples, bytes)
    assert len(buffer.samples) // 2 == pytest.approx(1600, abs=2)
    assert model.kwargs["text"] == "Toto je jahoda."
    assert model.kwargs["language"] == "sk"
    assert "voice" not in model.kwargs
    assert "sample_rate" not in model.kwargs
    assert model.kwargs["num_step"] == 32
    assert model.kwargs["position_temperature"] == 0.0
    assert model.kwargs["class_temperature"] == 0.0
    assert fake.loaded_kwargs.get("local_files_only") is True
    assert fake.loaded_kwargs.get("device_map") == "cuda:0"
    assert str(fake.loaded_kwargs.get("dtype")) == "torch.float16"


def test_omni_voice_synthesize_without_backend_raises_audio_engine_error(
    tmp_path, monkeypatch
):
    from quincy_studio.audio.omni_voice import OmniVoiceSynthesizer

    weights = tmp_path / "weights"
    weights.mkdir()
    (weights / "model.safetensors").write_bytes(b"fake")
    monkeypatch.setitem(sys.modules, "omnivoice", None)

    with pytest.raises(AudioEngineError) as exc:
        OmniVoiceSynthesizer(model_path=weights).synthesize("text", voice="v")

    assert exc.value.engine == "omni_voice"
    assert "omnivoice" in str(exc.value)


def test_omni_voice_synthesize_without_weights_raises_audio_engine_error(
    tmp_path, monkeypatch
):
    from quincy_studio.audio.omni_voice import OmniVoiceSynthesizer

    fake = _fake_omnivoice_module(_FakeOmniModel())
    monkeypatch.setitem(sys.modules, "omnivoice", fake)

    with pytest.raises(AudioEngineError) as exc:
        OmniVoiceSynthesizer(model_path=tmp_path / "missing").synthesize(
            "text", voice="v"
        )

    assert exc.value.engine == "omni_voice"
    assert "weight" in str(exc.value).lower() or "cache" in str(exc.value).lower()


# --------------------------------------------------------------------------- #
# Piper adapter
# --------------------------------------------------------------------------- #
def test_piper_synthesize_with_mocked_backend_returns_normalized_buffer(
    tmp_path, monkeypatch
):
    from quincy_studio.audio.piper import PiperSynthesizer

    fake = _fake_sherpa_module()
    model_dir = _piper_model_dir(tmp_path)
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)

    synth = PiperSynthesizer(model_path=model_dir)
    buffer = synth.synthesize("Ahoj svet.", voice="sk_SK-lili-medium", language="sk")

    assert isinstance(buffer, AudioBuffer)
    assert buffer.sample_rate == 16000
    assert buffer.sample_width == 2
    assert isinstance(buffer.samples, bytes)
    assert len(buffer.samples) // 2 == pytest.approx(1600, abs=2)
    assert fake.generated_text == "Ahoj svet."
    assert fake.generated_kwargs == {"sid": 0, "speed": 1.0}

    # sherpa-onnx 1.13.8 bundle contract (ADR-011): correct .onnx name,
    # tokens, espeak frontend data and CPU config.
    model_cfg = fake.created_config.kwargs["model"].kwargs
    vits_cfg = model_cfg["vits"].kwargs
    assert Path(vits_cfg["model"]) == model_dir / "sk_SK-lili-medium.onnx"
    assert Path(vits_cfg["tokens"]) == model_dir / "tokens.txt"
    assert Path(vits_cfg["data_dir"]) == model_dir / "espeak-ng-data"
    assert model_cfg["num_threads"] == 1
    assert model_cfg["provider"] == "cpu"


def test_piper_reads_sample_rate_from_generated_audio(tmp_path, monkeypatch):
    from quincy_studio.audio.piper import PiperSynthesizer

    fake = _fake_sherpa_module(sample_rate=24000)
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)

    buffer = PiperSynthesizer(model_path=_piper_model_dir(tmp_path)).synthesize("text")

    # 0.1 s at 24 kHz resampled to 16 kHz: 1600 samples, not the 22.05 kHz
    # hardcode that would yield ~1746.
    assert len(buffer.samples) // 2 == pytest.approx(1600, abs=2)


def test_piper_missing_generated_sample_rate_raises_audio_engine_error(
    tmp_path, monkeypatch
):
    from quincy_studio.audio.piper import PiperSynthesizer

    fake = _fake_sherpa_module()
    original_generate = fake.OfflineTts.generate

    def generate_without_rate(self, text, **kwargs):
        audio = original_generate(self, text, **kwargs)
        return SimpleNamespace(samples=audio.samples)

    fake.OfflineTts.generate = generate_without_rate
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)

    with pytest.raises(AudioEngineError) as exc:
        PiperSynthesizer(model_path=_piper_model_dir(tmp_path)).synthesize("text")
    assert exc.value.engine == "piper"
    assert "sample rate" in str(exc.value).lower()


def test_piper_default_path_honours_env_var(monkeypatch, tmp_path):
    from quincy_studio.audio.piper import default_piper_model_path

    target = tmp_path / "custom-bundle"
    monkeypatch.setenv("QUINCY_PIPER_MODEL_DIR", str(target))
    assert default_piper_model_path() == target


def test_piper_default_path_falls_back_to_vendored_bundle(monkeypatch):
    from quincy_studio.audio.piper import default_piper_model_path

    monkeypatch.delenv("QUINCY_PIPER_MODEL_DIR", raising=False)
    expected = Path(__file__).resolve().parents[1] / "models" / "piper" / "sk_SK-lili-medium"
    assert default_piper_model_path() == expected


def test_piper_synthesize_without_model_files_raises_audio_engine_error(
    tmp_path, monkeypatch
):
    from quincy_studio.audio.piper import PiperSynthesizer

    fake = _fake_sherpa_module()
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)

    with pytest.raises(AudioEngineError) as exc:
        PiperSynthesizer(model_path=empty).synthesize("text", voice="lili")

    assert exc.value.engine == "piper"
    assert "model" in str(exc.value).lower()


def test_piper_available_is_false_when_model_files_are_missing(tmp_path, monkeypatch):
    from quincy_studio.audio.piper import PiperSynthesizer

    fake = _fake_sherpa_module()
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)

    assert PiperSynthesizer(model_path=empty).available() is False


# --------------------------------------------------------------------------- #
# Whisper adapter
# --------------------------------------------------------------------------- #
def test_whisper_transcribe_returns_human_correctable_draft():
    from quincy_studio.audio.whisper_sk import WhisperTranscriber

    transcriber = WhisperTranscriber()
    with patch.object(
        WhisperTranscriber,
        "_load_pipeline",
        return_value=lambda audio, **kwargs: {"text": "Toto je jahoda."},
    ):
        text = transcriber.transcribe(
            AudioBuffer(samples=b"\x00\x00" * 1600, sample_rate=16000, sample_width=2)
        )

    assert text == "Toto je jahoda."


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #
def test_get_synthesizer_known_names_return_protocol_conforming_instances():
    for name in ("omni_voice", "piper"):
        synth = get_synthesizer(name)
        assert synth.name == name
        assert isinstance(synth, Synthesizer)


def test_get_synthesizer_unknown_name_raises_audio_engine_error():
    with pytest.raises(AudioEngineError) as exc:
        get_synthesizer("nonexistent-engine")
    assert exc.value.engine == "nonexistent-engine"
    assert "unknown" in str(exc.value).lower()


def test_get_transcriber_known_and_unknown_names():
    transcriber = get_transcriber("whisper_sk")
    assert transcriber.name == "whisper_sk"
    assert isinstance(transcriber, Transcriber)
    with pytest.raises(AudioEngineError):
        get_transcriber("unknown-stt")


def test_import_audio_layer_does_not_load_heavy_modules():
    before = set(sys.modules)
    import quincy_studio.audio  # noqa: F401

    loaded = {
        name
        for name in ("torch", "sherpa_onnx", "transformers")
        if name in sys.modules and name not in before
    }
    assert loaded == set(), f"importing audio layer loaded {sorted(loaded)}"


# --------------------------------------------------------------------------- #
# Approval state machine and gate
# --------------------------------------------------------------------------- #
def test_clip_state_values_match_slovak_labels():
    assert ClipState.NEVYGENEROVANE.value == "NEVYGENEROVANÉ"
    assert ClipState.SYNTETIZUJE.value == "SYNTETIZUJE"
    assert ClipState.NESCHVALENE.value == "NESCHVÁLENÉ"
    assert ClipState.POCUVANE.value == "POČÚVANÉ"
    assert ClipState.SCHVALENE.value == "SCHVÁLENÉ"
    assert ClipState.V_SADE.value == "v sade"


def test_clip_approval_flow_from_generation_to_set():
    clip = ClipReview(clip_id="L01")
    assert clip.state is ClipState.NEVYGENEROVANE

    with pytest.raises(UnapprovedClipError):
        add_to_set(clip)

    clip.start_synthesis()
    assert clip.state is ClipState.SYNTETIZUJE
    clip.mark_generated(engine="omni_voice", model="k2-fsa/OmniVoice@3fc979")
    assert clip.state is ClipState.NESCHVALENE
    with pytest.raises(UnapprovedClipError):
        add_to_set(clip)

    clip.mark_listened()
    assert clip.state is ClipState.POCUVANE
    with pytest.raises(UnapprovedClipError):
        add_to_set(clip)

    clip.approve(timestamp="2026-11-27T12:00:00+00:00")
    assert clip.state is ClipState.SCHVALENE
    add_to_set(clip)
    assert clip.state is ClipState.V_SADE


def test_approval_records_engine_model_and_timestamp():
    clip = _approved_clip()

    assert clip.engine == "omni_voice"
    assert clip.model == "k2-fsa/OmniVoice@3fc979"
    assert clip.approved_at == "2026-11-27T12:00:00+00:00"


def test_regeneration_resets_approval_to_neschvalene():
    clip = _approved_clip()

    clip.regenerate()

    assert clip.state is ClipState.NESCHVALENE
    assert clip.approved_at is None
    assert clip.engine is None
    assert clip.model is None
    with pytest.raises(UnapprovedClipError):
        add_to_set(clip)


def test_invalid_transition_raises_invalid_transition_error():
    clip = ClipReview(clip_id="L02")
    with pytest.raises(InvalidTransitionError):
        clip.mark_listened()
    with pytest.raises(InvalidTransitionError):
        clip.approve()


# --------------------------------------------------------------------------- #
# Canonical AudioEngineError (shared with the format library / CLI)
# --------------------------------------------------------------------------- #
def test_base_audio_engine_error_is_the_canonical_error():
    from quincy_formats import AudioEngineError as CanonicalAudioEngineError

    assert AudioEngineError is CanonicalAudioEngineError


def test_audio_engine_error_accepts_both_constructor_styles():
    keyword = AudioEngineError("adapter message", engine="piper")
    positional = AudioEngineError("piper", "adapter detail")

    assert keyword.engine == "piper"
    assert positional.engine == "piper"
    assert "adapter message" in str(keyword)
    assert "adapter detail" in str(positional)


def test_cli_catches_adapter_audio_engine_error(monkeypatch, capsys):
    import argparse

    import quincy_studio.cli as cli

    def boom(args):
        raise AudioEngineError("piper", "model missing")

    class _Parser:
        def parse_args(self, argv=None):
            return argparse.Namespace(handler=boom)

    monkeypatch.setattr(cli, "build_parser", lambda: _Parser())
    assert cli.main([]) == 1
    assert "Chyba:" in capsys.readouterr().err


def test_piper_reuses_model_between_clips_in_one_export(tmp_path, monkeypatch):
    from quincy_studio.audio.piper import PiperSynthesizer

    fake = _fake_sherpa_module()
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)
    synth = PiperSynthesizer(model_path=_piper_model_dir(tmp_path))
    synth.synthesize("Jablko.")
    config = fake.created_config
    synth.synthesize("Banán.")
    assert fake.created_config is config
    assert fake.generated_text == "Banán."
