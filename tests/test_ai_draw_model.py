"""TDD tests for the class-conditioned SketchRNN trainer + ONNX export.

Every test runs on CPU (torch IS installed here) and proves the training loop
Learns (loss decreases), and that the exported ONNX graph is valid -- i.e. the
pipeline is launch-ready before the user spends any GPU time. Also asserts the
module imports WITHOUT pulling in torch (the AI core stays Qt/torch-free)."""
import subprocess
import sys

import pytest

torch = pytest.importorskip("torch")

from quincy_studio.ai.draw_model import build_sketchrnn, train_on_synthetic, export_onnx  # noqa: E402


def test_module_import_is_torch_free():
    # Fresh interpreter: torch may be installed, but importing the module must
    # not load it (torch lives behind lazy imports inside the functions).
    code = (
        "import sys; "
        "import quincy_studio.ai.draw_model; "
        "bad = [m for m in sys.modules if m.startswith('torch')]; "
        "assert not bad, bad"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_train_on_synthetic_reduces_loss_and_exports(tmp_path):
    model, history = train_on_synthetic(
        epochs=4, classes=["a", "b"], hidden=16, seq_len=8
    )
    assert len(history["loss"]) == 4
    assert history["loss"][-1] < history["loss"][0]      # learning, not divergence
    out = export_onnx(model, tmp_path / "quincydraw.onnx")
    assert out.is_file()
    import onnx
    onnx.checker.check_model(onnx.load(str(out)))        # a valid static graph


def test_sketchrnn_uses_previous_movement_without_affecting_earlier_predictions():
    model = build_sketchrnn(2, hidden=8, condition_on_moves=True).eval()
    class_ids = torch.tensor([1])
    pens = torch.full((1, 4), 2)
    stationary = torch.zeros(1, 4, 2)
    changed = stationary.clone()
    changed[0, 1, 0] = 0.3
    with torch.no_grad():
        a = model(class_ids, pens, stationary)["mu"]
        b = model(class_ids, pens, changed)["mu"]
    torch.testing.assert_close(a[:, 0], b[:, 0])
    assert not torch.allclose(a[:, 1:], b[:, 1:])
