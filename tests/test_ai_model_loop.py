import json
from pathlib import Path
import subprocess
import sys

import pytest


def _review(review_id, *, phase="base", split="train", decision="approved", height=1.0):
    return {
        "id": review_id,
        "class_key": "cat",
        "decision": decision,
        "phase": phase,
        "split": split,
        "origin": "synthetic",
        "source_ref": f"synthetic:{review_id}",
        "license": "CC0-1.0",
        "reviewed": True,
        "contains_personal_data": False,
        "strokes": [[[2, 12], [3, 12 + height], [4, 12], [4, 11], [2, 11], [2, 12]]],
    }


def _corpus(root):
    from quincy_studio.ai.reviewed_drawings import record_review

    for data in (
        _review("cat-v1", height=1.1),
        _review("cat-v2", height=1.2),
        _review("cat-fixed", phase="feedback", decision="corrected", height=1.5),
        _review("cat-rejected", phase="feedback", decision="rejected", height=1.6),
        _review("cat-validation", split="validation", height=1.3),
        _review("cat-test", split="test", height=1.4),
    ):
        record_review(root, data)


@pytest.mark.parametrize("field,value", [
    ("origin", "child"),
    ("contains_personal_data", True),
    ("reviewed", False),
    ("license", "unknown"),
    ("source_ref", ""),
    ("photo", "private-path.jpg"),
    ("strokes", [[[2, 12], [float("nan"), 13]]]),
    ("strokes", [[[2, 12]]]),
    ("strokes", [[[2, 12], [31, 12]]]),
])
def test_review_rejects_unlicensed_unreviewed_or_unusable_data(tmp_path, field, value):
    from quincy_studio.ai.reviewed_drawings import record_review

    with pytest.raises(ValueError):
        record_review(tmp_path / "reviews", {**_review("blocked"), field: value})
    assert not list(tmp_path.rglob("*.json"))


def test_preparation_preserves_review_receipts_but_excludes_rejected_vectors(tmp_path):
    from quincy_studio.ai.reviewed_drawings import prepare_dataset, record_review

    reviews = tmp_path / "reviews"
    _corpus(reviews)
    with pytest.raises(FileExistsError):
        record_review(reviews, _review("cat-v1"))
    one = prepare_dataset(reviews, tmp_path / "dataset-v1")
    two = prepare_dataset(reviews, tmp_path / "dataset-v2")
    assert (one / "index.json").read_bytes() == (two / "index.json").read_bytes()
    catalog = json.loads((one / "index.json").read_text())
    assert catalog["classes"] == ["cat"]
    assert {row["review_id"] for row in catalog["records"]} == {
        "cat-v1", "cat-v2", "cat-fixed", "cat-validation", "cat-test",
    }
    fixed = next(row for row in catalog["records"] if row["review_id"] == "cat-fixed")
    assert fixed["source"] == "reviewed-feedback" and fixed["license"] == "CC0-1.0"
    receipts = json.loads((one / "reviews.json").read_text())["reviews"]
    rejected = next(receipt for receipt in receipts if receipt["id"] == "cat-rejected")
    assert rejected["decision"] == "rejected" and "strokes" not in rejected
    assert len(list((one / "strokes").glob("*.json"))) == 5
    with pytest.raises(FileExistsError):
        prepare_dataset(reviews, one)


def test_preparation_refuses_cross_split_drawing_overlap(tmp_path):
    from quincy_studio.ai.reviewed_drawings import prepare_dataset, record_review

    reviews = tmp_path / "reviews"
    _corpus(reviews)
    record_review(reviews, _review("cat-leak", split="test", height=1.1))
    with pytest.raises(ValueError, match="duplicate drawing"):
        prepare_dataset(reviews, tmp_path / "dataset")
    assert not (tmp_path / "dataset").exists()


def _vision(path, *, abstain=False):
    from onnx import TensorProto, helper

    logits = helper.make_tensor("scores", TensorProto.FLOAT, [1, 2], [0, 0] if abstain else [5, 0])
    graph = helper.make_graph(
        [helper.make_node("Constant", [], ["logits"], value=logits)], "synthetic-vision",
        [helper.make_tensor_value_info("ink", TensorProto.FLOAT, [1, 1, 32, 32])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2])],
    )
    model = helper.make_model(graph, ir_version=9, opset_imports=[helper.make_opsetid("", 18)])
    helper.set_model_props(model, {
        "quincy_vision_labels": '["cat", "dog"]',
        "quincy_vision_temperature": "1.0",
        "quincy_vision_threshold": "0.6",
    })
    path.write_bytes(model.SerializeToString())
    return path


@pytest.fixture(scope="module")
def synthetic_loop(tmp_path_factory):
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("cv2")
    from quincy_studio.ai.reviewed_drawings import prepare_dataset, record_review
    from quincy_studio.ai.train import train_on_dataset

    root = tmp_path_factory.mktemp("model-loop")
    _corpus(root / "reviews")
    dataset = prepare_dataset(root / "reviews", root / "dataset")
    for data in (_review("cat-v1", height=1.1), _review("cat-v2", height=1.2)):
        record_review(root / "baseline-reviews", data)
    original = prepare_dataset(root / "baseline-reviews", root / "baseline-dataset")
    baseline = root / "baseline.onnx"
    previous_threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        train_on_dataset(original, baseline, epochs=1, hidden=8, seq_len=8, seed=2)
        yield dataset, baseline, _vision(root / "vision.onnx"), _vision(root / "abstains.onnx", abstain=True)
    finally:
        torch.set_num_threads(previous_threads)


def test_synthetic_candidate_is_reproducible_and_promotion_can_be_rolled_back(synthetic_loop, tmp_path):
    from quincy_studio.ai.model_loop import active_model_path, promote, rollback, train_candidate
    from quincy_studio.ai.onnx_drawing import load_drawing_model

    dataset, baseline, vision, _ = synthetic_loop
    registry = tmp_path / "registry"
    options = dict(epochs=1, fine_tune_epochs=3, hidden=8, seq_len=8, seed=2)
    first = train_candidate(registry, "candidate-1", dataset, baseline, vision, **options)
    repeat = train_candidate(registry, "candidate-repeat", dataset, baseline, vision, **options)
    assert first.passed and repeat.passed
    assert first.path.read_bytes() == repeat.path.read_bytes()
    report = json.loads(first.report_path.read_text())
    assert report["training"]["selected_epoch"][0] == "fine-tune"
    assert report["training"]["test_loss"] is not None
    assert report["comparison"]["candidate"]["cat"]["vision"] == len(report["comparison"]["seeds"])
    assert active_model_path(registry) is None
    assert promote(registry, "candidate-1") == first.path
    assert load_drawing_model(active_model_path(registry)).class_map == {"cat": 0}
    with pytest.raises(ValueError, match="active baseline"):
        promote(registry, "candidate-repeat")
    assert rollback(registry).read_bytes() == baseline.read_bytes()
    assert active_model_path(registry).read_bytes() == baseline.read_bytes()
    with pytest.raises(ValueError, match="no previous"):
        rollback(registry)


def test_abstentions_cannot_promote_even_if_baseline_also_abstains(synthetic_loop, tmp_path):
    from quincy_studio.ai.model_loop import active_model_path, promote, train_candidate

    dataset, baseline, _, abstains = synthetic_loop
    result = train_candidate(
        tmp_path, "candidate", dataset, baseline, abstains,
        epochs=1, fine_tune_epochs=3, hidden=8, seq_len=8, seed=2,
    )
    assert not result.passed
    report = json.loads(result.report_path.read_text())
    assert report["comparison"]["candidate"]["cat"]["vision"] == 0
    with pytest.raises(ValueError, match="validation"):
        promote(tmp_path, "candidate")
    assert active_model_path(tmp_path) is None


def test_rollback_still_works_after_an_activation_process_exits(synthetic_loop, tmp_path):
    from quincy_studio.ai.model_loop import (
        _locked_registry, active_model_path, promote, rollback, train_candidate,
    )

    dataset, baseline, vision, _ = synthetic_loop
    result = train_candidate(
        tmp_path, "candidate", dataset, baseline, vision,
        epochs=1, fine_tune_epochs=3, hidden=8, seq_len=8, seed=2,
    )
    assert result.passed
    promote(tmp_path, "candidate")
    process = [sys.executable, "-c", """
import os
import sys
from pathlib import Path
from quincy_studio.ai.model_loop import _locked_registry

with _locked_registry(Path(sys.argv[1])):
    os._exit(23)
""", str(tmp_path)]
    repo = Path(__file__).resolve().parents[1]
    with _locked_registry(tmp_path):
        blocked = subprocess.run(process, cwd=repo, timeout=10, capture_output=True, text=True)
        assert blocked.returncode == 1
        assert "model registry is locked" in blocked.stderr
    interrupted = subprocess.run(process, cwd=repo, timeout=10)
    assert interrupted.returncode == 23
    assert active_model_path(tmp_path) == result.path
    assert rollback(tmp_path).read_bytes() == baseline.read_bytes()


def test_candidate_rejects_an_edited_snapshot(synthetic_loop, tmp_path):
    from shutil import copytree

    from quincy_studio.ai.model_loop import train_candidate

    dataset, baseline, vision, _ = synthetic_loop
    edited = Path(copytree(dataset, tmp_path / "edited"))
    sample = next((edited / "strokes").glob("*.json"))
    sample.write_text('{"strokes": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="integrity"):
        train_candidate(tmp_path / "registry", "candidate", edited, baseline, vision)


def test_model_integrity_is_rechecked_before_activation(synthetic_loop, tmp_path):
    from quincy_studio.ai.model_loop import active_model_path, promote, train_candidate

    dataset, baseline, vision, _ = synthetic_loop
    result = train_candidate(
        tmp_path, "candidate", dataset, baseline, vision,
        epochs=1, fine_tune_epochs=3, hidden=8, seq_len=8, seed=2,
    )
    assert result.passed
    result.path.write_bytes(b"corrupt model")
    with pytest.raises(ValueError, match="integrity"):
        promote(tmp_path, "candidate")
    assert active_model_path(tmp_path) is None


def test_activation_refuses_version_with_an_edited_review_snapshot(synthetic_loop, tmp_path):
    from quincy_studio.ai.model_loop import promote, train_candidate

    dataset, baseline, vision, _ = synthetic_loop
    result = train_candidate(
        tmp_path, "candidate", dataset, baseline, vision,
        epochs=1, fine_tune_epochs=3, hidden=8, seq_len=8, seed=2,
    )
    assert result.passed
    sample = next((result.path.parent / "dataset" / "strokes").glob("*.json"))
    sample.unlink()
    with pytest.raises(ValueError, match="integrity"):
        promote(tmp_path, "candidate")


def test_command_exposes_review_and_explicit_activation(synthetic_loop, tmp_path, capsys):
    from quincy_studio.ai.model_loop import main

    dataset, baseline, vision, _ = synthetic_loop
    registry = str(tmp_path / "registry")
    review_dir = str(tmp_path / "reviews")
    version_dir = str(tmp_path / "base-only")
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps(_review("cat-v3")), encoding="utf-8")
    assert main(["record", review_dir, str(receipt)]) == 0
    assert main(["prepare", review_dir, version_dir]) == 0
    assert main(["active", registry]) == 1
    assert main([
        "candidate", registry, "v1", str(dataset), "--baseline", str(baseline), "--vision", str(vision),
        "--epochs", "1", "--fine-tune-epochs", "3", "--hidden", "8", "--seq-len", "8", "--seed", "2",
    ]) == 0
    assert main(["active", registry]) == 1
    assert main(["promote", registry, "v1"]) == 0
    capsys.readouterr()
    assert main(["active", registry]) == 0
    assert capsys.readouterr().out.strip() == str(Path(registry) / "versions" / "v1" / "drawing.onnx")
    assert main(["rollback", registry]) == 0
    assert capsys.readouterr().out.strip() == str(Path(registry) / "versions" / "v1" / "baseline.onnx")
