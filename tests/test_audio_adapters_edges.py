"""Coverage hardening for lazy-import error branches of the audio adapters.

Split out of ``test_audio_adapters.py`` to respect the project's file-size
standard. All heavy backends remain mocked; no GPU/model/network is needed.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from quincy_studio.audio.base import AudioBuffer, AudioEngineError
from tests.test_audio_adapters import (
    _fake_omnivoice_module,
    _fake_sherpa_module,
    _piper_model_dir,
)


# --------------------------------------------------------------------------- #
# Coverage hardening for lazy-import error branches
# --------------------------------------------------------------------------- #
def test_omni_voice_missing_factory_raises_audio_engine_error():
    from quincy_studio.audio.omni_voice import OmniVoiceSynthesizer

    with pytest.raises(AudioEngineError) as exc:
        OmniVoiceSynthesizer()._load_model(object())
    assert exc.value.engine == "omni_voice"


def test_omni_voice_extract_samples_handles_dict_and_tensor():
    from quincy_studio.audio.omni_voice import OmniVoiceSynthesizer

    class _Tensor:
        def cpu(self):
            return self

        def numpy(self):
            return np.array([1.0, 2.0], dtype=np.float32)

    result = OmniVoiceSynthesizer._extract_samples({"audio": _Tensor()})
    assert result.tolist() == [1.0, 2.0]

    # Real generate() returns a batch; the adapter uses the first utterance.
    batched = OmniVoiceSynthesizer._extract_samples([_Tensor()])
    assert batched.tolist() == [1.0, 2.0]


def test_omni_voice_available_is_false_when_backend_missing(monkeypatch):
    from quincy_studio.audio.omni_voice import OmniVoiceSynthesizer

    monkeypatch.setitem(sys.modules, "omnivoice", None)
    assert OmniVoiceSynthesizer().available() is False


def test_omni_voice_synthesize_wraps_backend_failure(tmp_path, monkeypatch):
    from quincy_studio.audio.omni_voice import OmniVoiceSynthesizer

    class _FailingModel:
        def generate(self, **kwargs):
            raise RuntimeError("CUDA out of memory")

    weights = tmp_path / "weights"
    weights.mkdir()
    (weights / "model.safetensors").write_bytes(b"fake")
    monkeypatch.setitem(sys.modules, "omnivoice", _fake_omnivoice_module(_FailingModel()))

    with pytest.raises(AudioEngineError) as exc:
        OmniVoiceSynthesizer(model_path=weights).synthesize("text", voice="v")

    assert exc.value.engine == "omni_voice"
    assert "CUDA out of memory" in str(exc.value)


def test_omni_voice_load_failure_raises_contextual_audio_engine_error():
    from quincy_studio.audio.omni_voice import OmniVoiceSynthesizer

    module = types.ModuleType("omnivoice")

    class _OmniVoice:
        @staticmethod
        def from_pretrained(*args, **kwargs):
            raise RuntimeError("corrupt cached weights")

    module.OmniVoice = _OmniVoice

    with patch.dict(sys.modules, {"omnivoice": module}):
        with pytest.raises(AudioEngineError) as exc:
            OmniVoiceSynthesizer()._load_model(_OmniVoice)

    assert exc.value.engine == "omni_voice"
    assert "corrupt cached weights" in str(exc.value)


def test_omni_voice_default_path_returns_a_path():
    from quincy_studio.audio.omni_voice import default_omnivoice_path

    assert isinstance(default_omnivoice_path(), Path)


def test_piper_available_is_true_with_valid_model(tmp_path, monkeypatch):
    from quincy_studio.audio.piper import PiperSynthesizer

    monkeypatch.setitem(sys.modules, "sherpa_onnx", _fake_sherpa_module())
    assert PiperSynthesizer(model_path=_piper_model_dir(tmp_path)).available() is True


def test_piper_import_backend_missing_raises_audio_engine_error(tmp_path, monkeypatch):
    from quincy_studio.audio.piper import PiperSynthesizer

    monkeypatch.setitem(sys.modules, "sherpa_onnx", None)
    with pytest.raises(AudioEngineError) as exc:
        PiperSynthesizer(model_path=_piper_model_dir(tmp_path)).synthesize(
            "text", voice="lili"
        )
    assert exc.value.engine == "piper"


def test_piper_synthesize_wraps_backend_failure(tmp_path, monkeypatch):
    from quincy_studio.audio.piper import PiperSynthesizer

    fake = _fake_sherpa_module()

    class _FailingTts:
        def __init__(self, config):
            pass

        def generate(self, text, **kwargs):
            raise RuntimeError("decode failed")

    fake.OfflineTts = _FailingTts
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)

    with pytest.raises(AudioEngineError) as exc:
        PiperSynthesizer(model_path=_piper_model_dir(tmp_path)).synthesize(
            "text", voice="lili"
        )
    assert "decode failed" in str(exc.value)


def test_piper_default_path_returns_a_path(monkeypatch):
    from quincy_studio.audio.piper import default_piper_model_path

    monkeypatch.delenv("QUINCY_PIPER_MODEL_DIR", raising=False)
    assert isinstance(default_piper_model_path(), Path)


def test_whisper_load_pipeline_without_transformers_raises(monkeypatch):
    from quincy_studio.audio.whisper_sk import WhisperTranscriber

    monkeypatch.setitem(sys.modules, "transformers", None)
    with pytest.raises(AudioEngineError) as exc:
        WhisperTranscriber()._load_pipeline()
    assert exc.value.engine == "whisper_sk"


def test_whisper_available_reflects_model_files(tmp_path, monkeypatch):
    from quincy_studio.audio.whisper_sk import WhisperTranscriber

    monkeypatch.setattr(
        WhisperTranscriber,
        "_load_pipeline",
        lambda self: lambda audio, **kwargs: {"text": "ok"},
    )
    assert WhisperTranscriber(model_path=tmp_path / "missing").available() is False

    valid = tmp_path / "model"
    valid.mkdir()
    (valid / "config.json").write_text("{}", encoding="utf-8")
    assert WhisperTranscriber(model_path=valid).available() is True


def test_whisper_transcribe_handles_list_and_string_results():
    from quincy_studio.audio.whisper_sk import WhisperTranscriber

    audio = AudioBuffer(samples=b"\x00\x00" * 16, sample_rate=16000, sample_width=2)
    with patch.object(
        WhisperTranscriber,
        "_load_pipeline",
        return_value=lambda audio, **kwargs: [{"text": "  zoznam  "}],
    ):
        assert WhisperTranscriber().transcribe(audio) == "zoznam"
    with patch.object(
        WhisperTranscriber,
        "_load_pipeline",
        return_value=lambda audio, **kwargs: " primer ",
    ):
        assert WhisperTranscriber().transcribe(audio) == "primer"


def test_whisper_transcribe_feeds_float_array_to_pipeline():
    from quincy_studio.audio.whisper_sk import WhisperTranscriber

    seen: dict = {}

    def pipeline(audio_array, **kwargs):
        seen["array"] = audio_array
        return {"text": "draft"}

    audio = AudioBuffer(samples=b"\x00\x00" * 16, sample_rate=16000, sample_width=2)
    with patch.object(WhisperTranscriber, "_load_pipeline", return_value=pipeline):
        WhisperTranscriber().transcribe(audio)

    assert len(seen["array"]) == 16
    assert seen["array"].dtype.kind == "f"


def test_whisper_default_path_returns_a_path():
    from quincy_studio.audio.whisper_sk import default_whisper_path

    assert isinstance(default_whisper_path(), Path)


def test_whisper_load_pipeline_is_offline_only(monkeypatch):
    """A missing cache must never trigger a Hub fetch. Offline is enforced via
    the canonical HF env vars, and ``local_files_only`` is NOT forwarded to the
    pipeline: transformers 5.x passes unknown pipeline kwargs into
    ``model.generate()``, which then rejects them (verified on 5.3.0)."""
    import os
    import types

    from quincy_studio.audio.whisper_sk import WhisperTranscriber

    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_OFFLINE", raising=False)

    seen: dict = {}

    def pipeline(task, **kwargs):
        seen["task"] = task
        seen["kwargs"] = kwargs
        return lambda audio, **kw: {"text": "ok"}

    fake = types.ModuleType("transformers")
    fake.pipeline = pipeline
    monkeypatch.setitem(sys.modules, "transformers", fake)

    WhisperTranscriber()._load_pipeline()

    assert seen["task"] == "automatic-speech-recognition"
    assert "local_files_only" not in seen["kwargs"]
    assert os.environ.get("HF_HUB_OFFLINE") == "1"
    assert os.environ.get("TRANSFORMERS_OFFLINE") == "1"
