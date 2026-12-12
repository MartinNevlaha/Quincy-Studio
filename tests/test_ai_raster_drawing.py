import math

import pytest

from quincy_studio.ai.raster_drawing import NoRecognizableDrawingError, RasterDrawingModel, trace_ink
from quincy_studio.ai.onnx_drawing import load_drawing_model
from quincy_studio.authoring.validation import validate_drawing


def test_trace_ink_preserves_closed_outline_and_separate_eye():
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    ink = np.zeros((32, 32), dtype=np.float32)
    cv2.circle(ink, (16, 16), 10, 1.0, 3)
    cv2.circle(ink, (16, 14), 1, 1.0, -1)

    strokes = trace_ink(ink)

    assert len(strokes) == 2
    loop, eye = sorted(strokes, key=len, reverse=True)
    assert len(loop) > 5 and loop[0] == loop[-1]
    assert len(eye) <= 3
    assert trace_ink(np.zeros_like(ink)) == []


def test_raster_model_returns_seeded_polylines_through_existing_gate():
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    signal = np.full((32, 32), -1.0, dtype=np.float32)
    cv2.rectangle(signal, (7, 7), (24, 24), 1.0, 2)

    class Session:
        def run(self, names, inputs):
            assert names == ["velocity"]
            n = inputs["noisy"].shape[0]
            assert n == 4
            assert inputs["class_id"].tolist() == [0, 0, 1, 1]
            t = float(inputs["step"][0])
            a = max(0.0001, (math.cos((t / 256 + 0.008) / 1.008 * math.pi / 2)
                             / math.cos(0.008 / 1.008 * math.pi / 2)) ** 2)
            velocity = (math.sqrt(a) * inputs["noisy"] - signal) / math.sqrt(1 - a)
            return [velocity.astype(np.float32)]

    model = RasterDrawingModel(Session(), {"house": 0}, unconditional_id=1)
    variants = model.generate_drawings("house", count=2, seed=3)

    assert variants == model.generate_drawings("house", count=2, seed=3)
    assert len(variants) == 2 and all(drawing and not validate_drawing(drawing) for drawing in variants)
    with pytest.raises(KeyError, match="cat"):
        model.generate_drawings("cat")


def test_authored_drawing_stays_inside_canvas_after_pmd_round_trip():
    from quincy_formats.pmd import parse_pmd, serialize_pmd
    from quincy_studio.ai.dataset import decode_pmd_to_strokes
    from quincy_studio.authoring.projects import build_card_project

    class Model:
        def generate(self, category, *, seed, count):
            return [[(0.0, 13.6), (6.0, 14.4)]]

    project = build_card_project("mačka", model=Model(), variants=1, seed=3)
    drawing = project.lesson_specs[0].steps[0].drawing
    decoded = decode_pmd_to_strokes(parse_pmd(serialize_pmd(drawing)))
    assert not validate_drawing(decoded)
    assert math.dist(decoded[0][0], decoded[0][-1]) == pytest.approx(math.hypot(6.0, 0.8), abs=0.1)


def test_raster_model_joins_connected_fragments_when_over_stroke_limit(monkeypatch):
    np = pytest.importorskip("numpy")
    from quincy_studio.ai import raster_drawing
    from quincy_studio.authoring.projects import build_card_project

    fragments = [[(i, 0), (i + 1, 0)] for i in range(52)]
    monkeypatch.setattr(raster_drawing, "trace_ink", lambda _: fragments)
    model = RasterDrawingModel(None, {"cat": 0}, unconditional_id=1)
    monkeypatch.setattr(model, "_sample", lambda *_: np.zeros((1, 32, 32)))

    project = build_card_project("mačka", model=model, variants=1, seed=3)

    drawing = project.lesson_specs[0].steps[0].drawing
    assert len(drawing.segments) == 1
    assert len(drawing.segments[0].points) == 53


@pytest.mark.parametrize("guidance,expected", [(None, 3.0), ("5.5", 5.5), ("nan", None), ("-1", None)])
def test_factory_loads_raster_onnx_with_embedded_class_order(tmp_path, guidance, expected):
    onnx = pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    h = onnx.helper
    f, i = onnx.TensorProto.FLOAT, onnx.TensorProto.INT64
    sample_shape = ["batch", 1, 32, 32]
    graph = h.make_graph(
        [h.make_node("Identity", ["noisy"], ["velocity"])], "raster-test",
        [h.make_tensor_value_info("noisy", f, sample_shape),
         h.make_tensor_value_info("step", f, ["batch"]),
         h.make_tensor_value_info("class_id", i, ["batch"])],
        [h.make_tensor_value_info("velocity", f, sample_shape)],
    )
    model = h.make_model(graph, opset_imports=[h.make_opsetid("", 18)], ir_version=9)
    metadata = {
        "quincy.draw.classes": '["house", "cat"]',
        "quincy.draw.backend": "raster_ddim_v1",
    }
    if guidance is not None:
        metadata["quincy.draw.guidance"] = guidance
    h.set_model_props(model, metadata)
    path = tmp_path / "raster.onnx"
    onnx.save(model, path)

    if expected is None:
        with pytest.raises(ValueError, match="guidance"):
            load_drawing_model(path)
        return

    backend = load_drawing_model(path, class_map={"cat": 1})

    assert isinstance(backend, RasterDrawingModel)
    assert backend.class_map == {"cat": 1}
    assert backend.unconditional_id == 2
    assert backend.guidance == expected


def test_raster_warm_start_expands_resolution_and_preserves_known_classes():
    torch = pytest.importorskip("torch")
    from quincy_studio.ai.raster_training import build_raster_denoiser, warm_start_raster

    original = build_raster_denoiser(2, image_size=32, width=8)
    expanded = build_raster_denoiser(3, image_size=64, width=8)
    warm_start_raster(expanded, original.state_dict(), ["cat", "dog"], ["dog", "house", "cat"])

    torch.testing.assert_close(expanded.labels.weight[2], original.labels.weight[0])
    torch.testing.assert_close(expanded.labels.weight[0], original.labels.weight[1])
    torch.testing.assert_close(expanded.labels.weight[3], original.labels.weight[2])
    torch.testing.assert_close(expanded.entry.weight.sum(dim=1, keepdim=True), original.entry.weight)
    assert expanded(torch.zeros(2, 1, 64, 64), torch.tensor([1., 2.]), torch.tensor([2, 3])).shape == (2,1,64,64)


@pytest.mark.parametrize("size", [128, 256])
def test_raster_high_resolution_exports_and_loads_with_the_existing_backend(tmp_path, size):
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnx")
    pytest.importorskip("onnxscript")
    pytest.importorskip("onnxruntime")
    from quincy_studio.ai.raster_training import build_raster_denoiser, export_raster_onnx, warm_start_raster

    original = build_raster_denoiser(1, width=8)
    expanded = build_raster_denoiser(1, image_size=size, width=8)
    warm_start_raster(expanded, original.state_dict(), ["house"], ["house"])

    torch.testing.assert_close(expanded.labels.weight, original.labels.weight)
    torch.testing.assert_close(expanded.entry.weight.sum(dim=1), original.entry.weight.sum(dim=1))
    result = expanded(torch.zeros(2, 1, size, size), torch.tensor([1., 2.]), torch.tensor([0, 1]))
    assert result.shape == (2, 1, size, size)

    path = export_raster_onnx(expanded, tmp_path / "high-res.onnx", ["house"])
    backend = load_drawing_model(path)
    assert backend.image_size == size
    assert backend.class_map == {"house": 0}


def test_raster_model_does_not_return_variants_the_verifier_labels_as_another_class(monkeypatch):
    np = pytest.importorskip("numpy")

    class Session:
        def run(self, names, inputs):
            assert names == ["class_logits"]
            return [np.tile(np.array([[0.0, 5.0]]), (len(inputs["noisy"]), 1))]

    model = RasterDrawingModel(Session(), {"cat": 0, "dog": 1}, unconditional_id=2, rank_by_class=True)
    sample_counts = []

    def fake_sample(class_id, rng, count):
        sample_counts.append(count)
        return np.ones((count, 32, 32))

    monkeypatch.setattr(model, "_sample", fake_sample)
    with pytest.raises(NoRecognizableDrawingError, match="cat"):
        model.generate_drawings("cat", seed=5, count=4)
    assert sample_counts == [4, 4]
