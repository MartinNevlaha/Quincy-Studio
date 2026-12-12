import hashlib
import json

import pytest

from mobile.benchmark.quality import word_error_counts


def test_slovak_wer_ignores_punctuation_and_preserves_accents():
    report = word_error_counts(["Dobrý deň, koľko je hodín?"], ["dobry deň koľko je hodín"])
    assert report == {"words": 5, "substitutions": 1, "deletions": 0, "insertions": 0, "wer": 0.2}


def test_word_error_counts_aggregates_edits_across_utterances():
    report = word_error_counts(["malý hnedý pes", "mám červené jablko"], ["malý pes", "ja mám veľké jablko"])
    assert report == {"words": 6, "substitutions": 1, "deletions": 1, "insertions": 1, "wer": 0.5}


def test_vision_comparison_rejects_mismatched_weights_or_fixtures(tmp_path):
    from mobile.benchmark.run_android import _verify_vision_artifacts

    artifacts = {name: tmp_path / name for name in ("onnx_fp32", "onnx_int8", "litert_fp32", "litert_int8", "inputs")}
    for path in artifacts.values():
        path.write_text(path.name, encoding="ascii")
    manifest = tmp_path / "vision-validation.json"
    manifest.write_text(json.dumps({
        "sha256": {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in artifacts.items()},
    }))
    _verify_vision_artifacts(manifest, artifacts)
    artifacts["onnx_fp32"].write_text("different weights", encoding="ascii")
    with pytest.raises(ValueError, match="onnx_fp32"):
        _verify_vision_artifacts(manifest, artifacts)


def test_vision_reads_machine_result_separately_from_device_diagnostics(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from mobile.benchmark import run_android

    fields = {
        "load_ms": 1.0, "first_ms": 0.3, "median_ms": 0.1, "p95_ms": 0.15,
        "base_pss_kib": 20, "loaded_pss_kib": 30, "active_pss_kib": 34, "top1": [1, 2],
    }
    args = SimpleNamespace(workspace=tmp_path, vision_model=tmp_path / 'vision.onnx',
                           rounds=1, threads=2, iterations=10)
    assets = tmp_path / 'assets'
    assets.mkdir()
    for path in (args.vision_model, assets / 'vision-fp32.tflite',
                 assets / 'vision-int8.onnx', assets / 'vision-int8.tflite'):
        path.write_bytes(b'checked model')
    monkeypatch.setattr(run_android, '_verify_vision_artifacts',
                        lambda manifest, artifacts: {name: 'verified' for name in artifacts})

    class Device:
        def push(self, path, remote):
            pass

        def shell(self, *command):
            if command[:2] == ('sh', '-c'):
                assert 'toybox' in command and 'time' in command
                return 'Native logs interleaved with timing diagnostics\nMax RSS (KiB): 4096'
            if command[0] == 'cat' and command[1].endswith('.json'):
                return json.dumps(fields, separators=(',', ':'))
            raise AssertionError(f'Expected separate benchmark result file: {command[0]}')

    assert run_android._vision(Device(), '/local/temp', args, 'x86_64')['litert_int8']['median_ms'] == 0.1
