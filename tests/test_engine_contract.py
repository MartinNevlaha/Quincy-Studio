"""TDD test for the Qt-free engine core façade: importing the engine package
must never load PySide6 (ADR-013), and it must re-export the public contract."""
import subprocess
import sys


def test_engine_import_is_qt_free():
    # Runs in a fresh interpreter: PySide6 may be installed, but must NOT be
    # imported by touching the engine package.
    code = (
        "import sys;"
        "import quincy_studio.engine;"
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "{'PySide6', 'torch', 'onnxruntime', 'sherpa_onnx'}];"
        "assert not bad, f'engine import pulled in a heavy runtime: {bad}'"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_engine_reexports_the_contract():
    from quincy_studio import engine

    for name in (
        "create_card", "build_theme_pack", "validate_drawing", "synthesize",
        "recognize_drawing", "plan_lesson", "pack", "unpack",
        "ExportReport", "UnknownObjectError", "NoDrawableVariantError",
    ):
        assert name in engine.__all__, f"engine.{name} is not exported"
        assert getattr(engine, name) is not None
    assert engine.CONTRACT_VERSION == 1


def test_engine_no_longer_exposes_the_retired_drawing_model_loader():
    from quincy_studio import engine

    assert "load_drawing_model" not in engine.__all__
    assert not hasattr(engine, "load_drawing_model")


def test_engine_reuses_the_existing_offline_operations(tmp_path):
    from quincy_studio import engine
    from quincy_studio.ai.vision import Recognition
    from quincy_studio.audio.base import AudioBuffer
    from quincy_studio.authoring.quincydraw import FakeModel

    pcm = AudioBuffer(b"\x02\x00", 16000, sample_width=2)

    class Speech:
        def synthesize(self, text, *, voice, language):
            assert (text, voice, language) == ("Vitaj, Quincy.", "Lili", "sk")
            return pcm

    drawing = [[(2.0, 12.0), (3.0, 13.0)]]
    prediction = Recognition(None, 0.4, 0.6, True)

    class Vision:
        def recognize(self, strokes, *, max_uncertainty):
            assert strokes == drawing
            assert max_uncertainty == 0.35
            return prediction

    assert engine.synthesize(Speech(), "Vitaj, Quincy.", voice="Lili") is pcm
    assert engine.recognize_drawing(Vision(), drawing, max_uncertainty=0.35) is prediction
    lesson = engine.plan_lesson("jablko", age=5, minutes=5, model=FakeModel())
    assert lesson.project.title_sk == "jablko"

    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "Version.txt").write_text("117\n", encoding="ascii")
    archive = engine.pack(staged, tmp_path / "card.quincy", title="Archív")
    package = engine.unpack(archive)
    assert package.verify_integrity()
    assert package.names() == ["Version.txt"]
