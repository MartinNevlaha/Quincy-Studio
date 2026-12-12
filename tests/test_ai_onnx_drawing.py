"""TDD test for the ONNX DrawingModel backend: it honours the DrawingModel
contract (generate -> cm polylines) using only the exported graph, and fails
loudly on a missing/invalid model."""
from pathlib import Path
from types import SimpleNamespace

import pytest

ort = pytest.importorskip("onnxruntime")

from quincy_studio.authoring.knowledge import Category  # noqa: E402
from quincy_studio.ai.draw_model import export_onnx, train_on_synthetic  # noqa: E402
from quincy_studio.ai.onnx_drawing import OnnxDrawingModel, load_drawing_model  # noqa: E402
from quincy_studio.authoring.projects import build_card_project  # noqa: E402
from quincy_studio.authoring.validation import validate_drawing  # noqa: E402
from quincy_studio.ai.stroke_sequence import PEN_DOWN, PEN_UP, STOP  # noqa: E402


def test_onnx_model_honours_drawing_contract(tmp_path):
    model, _ = train_on_synthetic(epochs=3, classes=["cat", "dog"], hidden=16, seq_len=8)
    path = export_onnx(model, tmp_path / "m.onnx")
    backend = load_drawing_model(path, class_map={"cat": 0, "dog": 1})
    assert isinstance(backend, OnnxDrawingModel)

    cat = Category("cat", "mačka", (), "cat0000", "desc", "riddle", "answer")
    strokes = backend.generate(cat, seed=1, count=3)
    assert len(strokes) == 3
    assert all(len(s) >= 2 for s in strokes)          # each is a real cm polyline
    # deterministic for a fixed seed
    assert backend.generate(cat, seed=1, count=3) == strokes


def test_generate_unknown_class_raises(tmp_path):
    model, _ = train_on_synthetic(epochs=2, classes=["cat"], hidden=16, seq_len=8)
    backend = load_drawing_model(export_onnx(model, tmp_path / "m.onnx"), class_map={"cat": 0})
    rabbit = Category("rabbit", "zajac", (), "rabbit0", "d", "r", "a")
    with pytest.raises(KeyError):
        backend.generate(rabbit, seed=0, count=1)      # not in the trained classes


def test_load_missing_model_raises():
    with pytest.raises(FileNotFoundError):
        load_drawing_model(Path("/nonexistent/model.onnx"), class_map={})


def test_generate_drawings_preserves_pen_lifts_and_authoring_converts_both_strokes():
    import numpy as np

    states = [PEN_DOWN, PEN_UP, PEN_DOWN, PEN_UP, STOP]
    means = [(0, 0), (1, 0), (1, 1), (0, 1), (100, 100)]

    class Session:
        def get_inputs(self):
            return [SimpleNamespace(name="pen_input", shape=[1, 5])]

        def run(self, names, inputs):
            pen_input = inputs["pen_input"][0]
            logits = np.eye(3)[states].copy()
            # Raise if inference uses dummy inputs at a completed pen step.
            if pen_input[1] == PEN_DOWN:
                np.testing.assert_array_equal(pen_input[:2], [PEN_DOWN, PEN_DOWN])
            if pen_input[3] == PEN_DOWN:
                np.testing.assert_array_equal(pen_input[:4], [PEN_DOWN, PEN_DOWN, PEN_UP, PEN_DOWN])
            return (
                np.zeros((1, 5, 1)), np.full((1, 5, 1, 2), -20.0), np.zeros((1, 5, 1)),
                np.reshape(means, (1, 5, 1, 2)), logits[None, ...],
            )

    backend = OnnxDrawingModel(Session(), {"cat": 0}, pen_lifts=True)
    [drawing] = backend.generate_drawings("cat", seed=1, count=1)
    assert [len(stroke) for stroke in drawing] == [2, 2]
    np.testing.assert_allclose(drawing, [[(0, 11), (3, 11)], [(6, 14), (6, 17)]], atol=2e-5)
    assert not validate_drawing(drawing)
    project = build_card_project("mačka", model=backend, seed=1)
    assert len(project.lesson_specs[0].steps[0].drawing.segments) == 2


def test_default_box_is_covered_by_inverse_kinematics():
    from quincy_formats.kinematics import get_angle_lut

    grid = get_angle_lut().grid
    assert all((x / 10, y / 10) in grid for x in range(61) for y in range(110, 171))


def test_calibrated_stroke_at_left_edge_passes_strict_bounds():
    session = SimpleNamespace(
        get_inputs=lambda: [SimpleNamespace(name="pen_input", shape=[1, 2])],
    )
    model = OnnxDrawingModel(session, {"apple": 0})

    strokes = model._to_cm([[(-0.23755358874331614, -1.9), (3.143961607252011, -0.3)]])

    assert strokes[0][0][0] == 0.0
    assert not validate_drawing(strokes)


def test_generate_drawings_feeds_previous_sampled_moves_back_to_session():
    import numpy as np

    calls = []

    class Session:
        def get_inputs(self):
            return [SimpleNamespace(name="pen_input", shape=[1, 3]),
                    SimpleNamespace(name="move_input", shape=[1, 3, 2])]

        def run(self, names, inputs):
            calls.append(inputs["move_input"].copy())
            return (
                np.zeros((1, 3, 1)), np.full((1, 3, 1, 2), -20.0), np.zeros((1, 3, 1)),
                np.array([[[(0, 0)], [(0.3, 0.2)], [(0, 0)]]]),
                np.eye(3)[[PEN_DOWN, PEN_UP, STOP]][None, ...] * 30,
            )

    model = OnnxDrawingModel(Session(), {"cat": 0}, pen_lifts=True)
    [drawing] = model.generate_drawings("cat", seed=1, count=1)
    assert [len(stroke) for stroke in drawing] == [2]
    np.testing.assert_array_equal(calls[0], 0)
    np.testing.assert_allclose(calls[2][0, 2], (0.3, 0.2), atol=2e-5)
