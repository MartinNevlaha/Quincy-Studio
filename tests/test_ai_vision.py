"""TDD tests for QuincyVision: a drawing classifier that reports an explicit
uncertainty and REJECTS out-of-vocabulary / degenerate input -- it never forces
a confident wrong label and never penalizes a child's free drawing."""
import subprocess
import sys

import pytest

pytest.importorskip("torch")

from quincy_studio.ai.vision import DrawingClassifier, Recognition  # noqa: E402
from quincy_studio.ai.draw_model import train_on_synthetic  # noqa: E402


def test_module_import_is_torch_free():
    code = (
        "import sys; "
        "import quincy_studio.ai.vision; "
        "bad = [m for m in sys.modules if m.startswith('torch')]; "
        "assert not bad, bad"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_classifier_reports_uncertainty_and_rejects_unknown():
    model, _ = train_on_synthetic(epochs=2, classes=["cat", "dog"], hidden=16, seq_len=8)
    clf = DrawingClassifier.from_training(model, class_keys=["cat", "dog"])

    good = [[(1.0, 1.0), (2.0, 1.0), (2.0, 2.0), (1.0, 2.0), (1.0, 1.0)]]
    rec = clf.recognize(good)
    assert isinstance(rec, Recognition)
    assert rec.label is None or rec.label in ("cat", "dog")
    assert 0.0 <= rec.confidence <= 1.0
    assert 0.0 <= rec.uncertainty <= 1.0

    # a single degenerate point is out of vocabulary -> must reject, never assert
    rec_bad = clf.recognize([[(0.0, 0.0)]])
    assert rec_bad.reject is True


@pytest.mark.parametrize("image_size", [32, 64])
def test_onnx_recognizer_loads_labels_and_applies_uncertainty_limit(tmp_path, image_size):
    pytest.importorskip("onnxruntime")
    import onnx
    from onnx import TensorProto, helper

    from quincy_studio.ai.vision import OnnxDrawingClassifier, rasterize_strokes

    graph = helper.make_graph(
        [helper.make_node("Constant", [], ["logits"], value=helper.make_tensor(
            "scores", TensorProto.FLOAT, [1, 2], [2, 0],
        ))],
        "vision",
        [helper.make_tensor_value_info("ink", TensorProto.FLOAT, [1, 1, image_size, image_size])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2])],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=9)
    helper.set_model_props(model, {
        "quincy_vision_labels": '["cat", "dog"]',
        "quincy_vision_temperature": "2",
        "quincy_vision_threshold": "0.7",
    })
    path = tmp_path / "vision.onnx"
    onnx.save(model, path)
    classifier = OnnxDrawingClassifier(path)

    original = [[(0., 0.), (1., 1.), (1., 0.)]]
    shifted = [[(20., 15.), (23., 18.), (23., 15.)]]
    assert (rasterize_strokes(original) == rasterize_strokes(shifted)).all()
    result = classifier.recognize(shifted)
    assert result.label == "cat" and not result.reject
    assert result.confidence == pytest.approx(0.731059, abs=1e-6)
    assert classifier.check_ai_drawing(original, "cat")
    assert not classifier.check_ai_drawing(original, "dog")
    assert classifier.recognize(original, max_uncertainty=0.1).label is None
    assert classifier.recognize([[(0., 0.)]]).uncertainty == 1.0


def test_vision_benchmark_reads_requested_partition_and_counts_abstentions(tmp_path):
    import numpy as np
    import torch

    from scripts.train_quincy_vision import evaluate_scores, load_partition

    for split, first_level in (("train", 3), ("test", 1)):
        lo = np.packbits(np.tile(np.uint8(first_level & 1), 4096))
        hi = np.packbits(np.tile(np.uint8(first_level >> 1), 4096))
        row = np.r_[lo, hi, np.uint8(1)]
        rejected = np.r_[lo, hi, np.uint8(0)]
        (tmp_path / f"cat.{split}.bits").write_bytes(rejected.tobytes() + row.tobytes())
    ink, keys = load_partition(tmp_path, ["cat"], "test", 1, seed=10)
    assert ink.shape == (1, 32, 32) and keys.tolist() == [0]
    assert np.all(ink == 4)

    report = evaluate_scores(
        torch.tensor([[4., 0.], [0.1, 0.2], [4., 0.]]), torch.tensor([0, 1, 1]),
        temperature=1., threshold=0.8,
    )
    assert report["correct_top1"] == 2
    assert report["accepted"] == 2 and report["correct_accepted"] == 1
    assert report["coverage"] == pytest.approx(2 / 3)


def test_vision_calibration_consumes_scores_from_evaluation_path():
    import torch

    from scripts.train_quincy_vision import _calibrate, _score

    model = torch.nn.Sequential(torch.nn.Flatten(), torch.nn.Linear(4, 2))
    with torch.no_grad():
        model[1].weight.zero_()
        model[1].bias.copy_(torch.tensor([2., 0.]))
    scores = _score(model, torch.zeros((4, 2, 2)), batch=2)
    temperature, threshold = _calibrate(scores, torch.tensor([0, 0, 0, 1]), 0.75)
    assert temperature == pytest.approx(2 / 1.098612, rel=0.01)
    assert threshold == pytest.approx(0.75, rel=0.01)


def test_dense_pmd_parallel_strokes_remain_distinguishable():
    import numpy as np
    from quincy_studio.ai.vision import rasterize_strokes

    # In the normalized raster the pen centers are 4.5 pixels apart.
    strokes = [[(x, y) for x in np.linspace(0, 52, 401)] for y in (-2.25, 2.25)]
    ink = rasterize_strokes(strokes, image_size=64)
    assert ink[29, 30] > 0.9 and ink[34, 30] > 0.9
    assert ink[31:33, 30].max() <= 0.6
