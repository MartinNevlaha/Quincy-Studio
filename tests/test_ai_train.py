import json
import math
import subprocess
import sys

import pytest

from quincy_studio.ai.dataset import ingest_quickdraw
from quincy_studio.ai.train import normalize_strokes, train_on_dataset
from quincy_studio.ai.onnx_drawing import load_drawing_model
from quincy_studio.authoring.projects import build_card_project
from quincy_studio.authoring.validation import validate_drawing


def test_normalize_strokes_preserves_geometry_and_pen_lifts():
    np = pytest.importorskip("numpy")
    strokes = [[(10, 5), (12, 5)], [], [(13, 7), (14, 9)], [(14, 8)]]
    sequence = np.concatenate(normalize_strokes(strokes))
    np.testing.assert_array_equal(sequence[:, 2], [2, 1, 2, 1, 1, 0])
    np.testing.assert_allclose(
        sequence[:-1, :2].cumsum(axis=0),
        [[0, 0], [.5, 0], [.75, .5], [1, 1], [1, .75]],
    )
    transformed = [[(2 * x - 5, 2 * y + 3) for x, y in path] for path in strokes]
    np.testing.assert_array_equal(np.concatenate(normalize_strokes(transformed)), sequence)
    assert sequence.dtype == np.float32


@pytest.mark.parametrize("strokes", [[], [[]], [[(0, 0), (0, 0)]], [[(0, 0), (math.nan, 1)]]])
def test_normalize_strokes_rejects_unusable_drawing(strokes):
    pytest.importorskip("numpy")
    with pytest.raises(ValueError):
        normalize_strokes(strokes)


@pytest.fixture
def dataset(tmp_path):
    entries = [
        {"word": "cat", "drawing": [[[0, 2, 4, 6, 8], [0, 1, 2, 1, 0]], [[2, 4], [3, 3]]]},
        {"word": "apple", "drawing": [[[0, 2, 4], [0, 2, 0]]]},
    ]
    source = tmp_path / "synthetic.ndjson"
    source.write_text("\n".join(json.dumps(entry) for entry in entries), encoding="utf-8")
    path = tmp_path / "dataset"
    ingest_quickdraw([source], path)
    # Explicitly persist a non-alphabetic class order.
    index = path / "index.json"
    payload = json.loads(index.read_text())
    payload["classes"] = ["cat", "apple"]
    index.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_train_on_dataset_round_trips_class_order_and_generates_card(dataset, tmp_path):
    onnx = pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("torch")
    out = tmp_path / "models" / "drawing.onnx"
    report = train_on_dataset(dataset, out, epochs=3, hidden=8, seq_len=6, batch_size=2, seed=2)
    assert report.path == out
    assert report.classes == ("cat", "apple")
    assert len(report.loss) == 3 and all(math.isfinite(loss) for loss in report.loss)
    onnx.checker.check_model(str(out))
    assert {node.name for node in onnx.load(out).graph.input} == {"class_id", "pen_input", "move_input"}
    assert list(out.parent.iterdir()) == [out]

    backend = load_drawing_model(out)
    assert backend.class_map == {"cat": 0, "apple": 1}
    draws = backend.generate_drawings("cat", seed=1, count=3)
    assert len(draws) == 3
    assert all(not validate_drawing(drawing) for drawing in draws if drawing)
    assert build_card_project("mačka", model=backend, seed=1).card_folder == "cat0000"


def test_train_on_dataset_reports_bad_sample_without_replacing_model(dataset, tmp_path):
    pytest.importorskip("torch")
    sample = next((dataset / "strokes").glob("*.json"))
    sample.write_text('{"strokes": [[[0, 0]]]}', encoding="utf-8")
    out = tmp_path / "drawing.onnx"
    out.write_bytes(b"previous model")
    with pytest.raises(ValueError, match=sample.name):
        train_on_dataset(dataset / "index.json", out, epochs=1, seq_len=6)
    assert out.read_bytes() == b"previous model"


def test_train_on_dataset_rejects_empty_index(tmp_path):
    index = tmp_path / "index.json"
    index.write_text('{"classes": [], "records": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="index.json"):
        train_on_dataset(index, tmp_path / "drawing.onnx")


def test_train_module_imports_without_optional_runtimes():
    subprocess.run(
        [sys.executable, "-c", "import sys; import quincy_studio.ai.train; "
         "assert not {'torch', 'onnx', 'onnxruntime', 'numpy', 'PySide6'} & sys.modules.keys()"],
        check=True,
    )


def test_train_on_dataset_pretrains_then_fine_tunes_with_selected_class_order(dataset, tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    source = tmp_path / "house.ndjson"
    source.write_text('{"word": "house", "drawing": [[[0, 2, 4], [0, 3, 0]]]}', encoding="utf-8")
    ingest_quickdraw([source], dataset)
    index = dataset / "index.json"
    payload = json.loads(index.read_text())
    payload["classes"] = ["house", "apple", "cat"]
    cat = next(record for record in payload["records"] if record["key"] == "cat")
    payload["records"].append({**cat, "source": "quincy-pmd"})
    index.write_text(json.dumps(payload), encoding="utf-8")
    out = tmp_path / "model.onnx"

    report = train_on_dataset(
        dataset, out, class_keys=["cat", "house"], epochs=1, fine_tune_epochs=2,
        hidden=8, seq_len=6, batch_size=2,
    )

    assert report.classes == ("house", "cat")
    assert len(report.loss) == 1
    assert len(report.fine_tune_loss) == 2
    assert all(math.isfinite(loss) for loss in report.loss + report.fine_tune_loss)
    assert load_drawing_model(out).class_map == {"house": 0, "cat": 1}


def test_staged_training_reports_classes_missing_quickdraw_samples(dataset, tmp_path):
    index = dataset / "index.json"
    payload = json.loads(index.read_text())
    payload["records"][0]["source"] = "quincy-pmd"
    index.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match=r"QuickDraw.*cat"):
        train_on_dataset(dataset, tmp_path / "drawing.onnx", epochs=1, fine_tune_epochs=2)


def test_training_evaluates_reserved_drawings_and_reports_selected_epoch(dataset, tmp_path, monkeypatch):
    pytest.importorskip("torch")
    pytest.importorskip("onnx")
    from quincy_studio.ai import train

    source = tmp_path / "reserved.ndjson"
    source.write_text(
        '\n'.join([
            '{"word": "cat", "drawing": [[[0, 3], [0, 4]]]}',
            '{"word": "cat", "drawing": [[[0, 1, 2], [0, 3, 5]]]}',
        ]),
        encoding="utf-8",
    )
    ingest_quickdraw([source], dataset)
    index = dataset / "index.json"
    payload = json.loads(index.read_text())
    payload["records"][-2]["split"] = "validation"
    payload["records"][-1]["split"] = "test"
    index.write_text(json.dumps(payload), encoding="utf-8")
    seen_batch_sizes = []
    train_step = train._train_step

    def wrapped_step(model, torch, optimizer, sequences, labels, **kwargs):
        seen_batch_sizes.append(len(labels))
        return train_step(model, torch, optimizer, sequences, labels, **kwargs)

    monkeypatch.setattr(train, "_train_step", wrapped_step)
    report = train_on_dataset(dataset, tmp_path / "drawing.onnx", epochs=2, hidden=8, seq_len=6)

    assert seen_batch_sizes == [2, 2]
    assert len(report.validation_loss) == 2
    assert report.selected_epoch == ("train", min(range(2), key=report.validation_loss.__getitem__) + 1)
    assert math.isfinite(report.test_loss)


def test_train_on_dataset_refuses_cross_split_duplicates(dataset, tmp_path):
    index = dataset / "index.json"
    payload = json.loads(index.read_text())
    payload["records"].append({**payload["records"][0], "split": "test"})
    index.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="appears in both"):
        train_on_dataset(dataset, tmp_path / "drawing.onnx", epochs=1)
