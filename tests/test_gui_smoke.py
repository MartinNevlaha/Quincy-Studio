"""Offscreen smoke tests for the PySide6 skeleton.

When the optional ``[gui]`` extra (PySide6) is not installed the whole module
is skipped via ``importorskip``; the core suite must stay green and headless.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6", reason="PySide6 is an optional [gui] extra")

from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QGraphicsScene,
    QGraphicsView,
    QLabel,
    QPushButton,
    QTabWidget,
)

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment  # noqa: E402
from quincy_studio.gui.app import build_main_window, create_app  # noqa: E402
from quincy_studio.gui.widgets import (  # noqa: E402
    HVP_NOTE,
    render_drawing,
    render_simulation,
)

DRAWING = PmdDrawing(
    source="smoke",
    segments=(
        PmdSegment((PmdPoint(58.2, 120.4), PmdPoint(60.6, 124.4))),
        PmdSegment((PmdPoint(43.6, 111.4),)),
    ),
)


@pytest.fixture(scope="module")
def app() -> QApplication:
    instance = create_app([])
    assert isinstance(instance, QApplication)
    return instance


def _labels(window: object) -> list[str]:
    return [label.text() for label in window.findChildren(QLabel)]  # type: ignore[attr-defined]


def test_create_app_offscreen_returns_application(app: QApplication):
    assert QApplication.instance() is app


def test_studio_starts_at_home_and_opens_the_lesson_form(app: QApplication):
    window = build_main_window()
    try:
        tabs = window.findChild(QTabWidget)
        assert tabs.currentWidget().objectName() == "studioHome"
        tabs.currentWidget().findChild(QPushButton, "homeCreateLesson").click()
        assert tabs.currentWidget().objectName() == "lessonAuthoring"
        window.findChild(QPushButton, "studioGoHome").click()
        assert tabs.currentWidget().objectName() == "studioHome"
    finally:
        window.close()


def test_build_main_window_offscreen_has_slovak_title_and_sections(app: QApplication):
    window = build_main_window()
    try:
        assert window.windowTitle() == "Quincy Studio SK"
        texts = _labels(window)
        assert any("SD karta" in text for text in texts)
        assert any("Editor kresieb" in text for text in texts)
        tabs = window.findChild(QTabWidget)
        assert any(tabs.tabText(i) == "Simulátor" for i in range(tabs.count()))
        assert any("Validácia" in text or "Správa" in text for text in texts)
    finally:
        window.close()


def test_build_main_window_offscreen_has_import_action(app: QApplication):
    window = build_main_window()
    try:
        actions = [action.text() for action in window.findChildren(QAction)]
        assert window.findChild(QAction, "importQuincy") is not None
        assert any("Záloha" in text for text in actions)
        assert any("Zapísať" in text for text in actions)
    finally:
        window.close()


def test_build_main_window_offscreen_shows_offline_and_hvp_notes(app: QApplication):
    window = build_main_window()
    try:
        assert "bez internetu" in window.statusBar().currentMessage()
        texts = _labels(window)
        assert any("HARDWARE_VALIDATION_PENDING" in text for text in texts)
        assert any(HVP_NOTE in text for text in texts)
    finally:
        window.close()


def test_build_main_window_offscreen_contains_editor_and_simulator_views(app: QApplication):
    window = build_main_window()
    try:
        views = [view.objectName() for view in window.findChildren(QGraphicsView)]
        assert "drawingView" in views
        assert "simulatorView" in views
    finally:
        window.close()


def test_drawing_editor_imports_edits_simulates_and_saves_pmd(app: QApplication, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QSlider, QTableWidget, QTabWidget
    from quincy_formats.pmd import read_pmd

    source = tmp_path / "triangle.svg"
    source.write_text('<svg><path d="M0 10 L5 0 L10 10 Z"/></svg>', encoding="utf-8")
    result = tmp_path / "triangle.pmd"
    protected = tmp_path / "existing.pmd"
    protected.write_bytes(b"protected")
    save_name = str(protected.with_suffix(""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(source), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (save_name, ""))
    window = build_main_window()
    try:
        tabs = window.findChild(QTabWidget)
        window.findChild(QAction, "openDrawingEditor").trigger()
        window.findChild(QPushButton, "importDrawing").click()
        table = window.findChild(QTableWidget, "drawingPoints")
        assert table.rowCount() == 4
        table.item(1, 0).setText("20")
        window.findChild(QPushButton, "simulateDrawing").click()
        assert tabs.currentWidget().objectName() == "drawingEditor"
        table.item(1, 0).setText("3,2")
        window.findChild(QPushButton, "simulateDrawing").click()
        assert tabs.currentWidget().objectName() == "simulator"
        slider = window.findChild(QSlider, "simulationStep")
        assert slider.maximum() == 3
        slider.setValue(2)
        assert slider.value() == 2
        window.findChild(QPushButton, "saveDrawing").click()
        assert protected.read_bytes() == b"protected"
        save_name = str(result)
        window.findChild(QPushButton, "saveDrawing").click()
        assert len(read_pmd(result).segments[0].points) == 4
    finally:
        window.close()


def test_drawing_editor_reports_vision_uncertainty_without_blocking_export(app: QApplication, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from quincy_studio.ai.vision import Recognition
    from quincy_studio.gui import drawing_editor

    source = tmp_path / "shape.svg"
    source.write_text('<svg><path d="M0 10 L5 0 L10 10 Z"/></svg>', encoding="utf-8")
    weights = tmp_path / "vision.onnx"
    weights.touch()

    class UncertainModel:
        def __init__(self, path):
            assert path == weights

        def recognize(self, paths, *, max_uncertainty):
            assert len(paths) == 1
            assert max_uncertainty == 0.6
            return Recognition(None, 0.4, 0.6, True)

    monkeypatch.setattr(drawing_editor, "OnnxDrawingClassifier", UncertainModel)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(source), ""))
    window = build_main_window(vision_model_path=weights)
    try:
        window.findChild(QPushButton, "importDrawing").click()
        window.findChild(QPushButton, "recognizeDrawing").click()
        status = window.findChild(QLabel, "drawingStatus").text()
        assert "neistota 60 %" in status
        assert window.findChild(QPushButton, "saveDrawing").isEnabled()
    finally:
        window.close()


def test_scenario_editor_exports_ias_from_added_play_block(app: QApplication, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QComboBox, QFileDialog, QInputDialog, QLineEdit, QPlainTextEdit, QWidget
    from quincy_formats import parse_ias

    target = tmp_path / "01.ias"
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Poďme kresliť.", True))
    monkeypatch.setattr(QInputDialog, "getInt", lambda *a, **k: (2, True))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    window = build_main_window()
    try:
        window.findChild(QAction, "openScenarioEditor").trigger()
        window.findChild(QLineEdit, "scenarioTitle").setText("Kreslenie")
        scenario = window.findChild(QWidget, "scenarioEditor")
        add = window.findChild(QPushButton, "addScenarioBlock")
        add.click()
        scenario.findChild(QComboBox).setCurrentIndex(3)
        add.click()
        window.findChild(QPushButton, "previewScenario").click()
        preview = window.findChild(QPlainTextEdit, "scenarioIas")
        assert "[P:/scen001/L0S1.snd]" in preview.toPlainText()
        window.findChild(QPushButton, "unwrapScenarioRepeat").click()
        window.findChild(QPushButton, "previewScenario").click()
        assert "[P:/scen001/L0S0.snd]" in preview.toPlainText()
        assert "[P:/scen001/L0S1.snd]" not in preview.toPlainText()
        window.findChild(QPushButton, "saveScenarioIas").click()
        program = parse_ias(target)
        assert any(op.path == "/scen001/L0S0.snd" for line in program.lines for op in line.instructions)
        assert window.findChild(QTabWidget).currentWidget() is scenario
        assert "[P:/scen001/L0S0.snd]" in preview.toPlainText()
    finally:
        window.close()


def test_scenario_package_opens_in_simulator_and_returns_to_editor(app: QApplication, tmp_path, monkeypatch):
    from time import sleep

    from PySide6.QtWidgets import QComboBox, QFileDialog, QInputDialog, QLineEdit
    from quincy_studio.gui import scenario_editor
    from tests.test_authoring_service import FakeSynth

    target = tmp_path / "scenar.quincy"
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Poďme kresliť.", True))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(tmp_path / "scenar"), ""))
    monkeypatch.setattr(scenario_editor, "PiperSynthesizer", FakeSynth)
    window = build_main_window()
    try:
        window.findChild(QAction, "openScenarioEditor").trigger()
        tabs = window.findChild(QTabWidget)
        scenario = tabs.currentWidget()
        title = window.findChild(QLineEdit, "scenarioTitle")
        title.setText("Kreslenie")
        window.findChild(QPushButton, "addScenarioBlock").click()
        package = next(button for button in scenario.findChildren(QPushButton) if ".quincy" in button.text())
        package.click()
        title.setText("Upravený názov")
        for _ in range(250):
            if package.isEnabled():
                break
            sleep(0.02)
            app.processEvents()
        assert target.is_file(), [label.text() for label in scenario.findChildren(QLabel)]
        assert tabs.currentWidget().objectName() == "cardSimulator"
        assert window.findChild(QLabel, "cardPreviewTitle").text() == "Kreslenie"
        assert window.findChild(QComboBox, "cardSimulationCards").currentData() == "scen001"
        window.findChild(QPushButton, "cardPreviewBack").click()
        assert tabs.currentWidget() is scenario
        assert title.text() == "Upravený názov"
        assert any(str(target) in label.text() for label in scenario.findChildren(QLabel))

        package.click()
        for _ in range(250):
            if package.isEnabled():
                break
            sleep(0.02)
            app.processEvents()
        assert tabs.currentWidget() is scenario
        assert any("Export sa nepodaril" in label.text() for label in scenario.findChildren(QLabel))
    finally:
        window.close()


def test_lesson_form_starts_export_with_entered_values(app: QApplication, tmp_path, monkeypatch):
    from time import sleep

    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QComboBox, QFileDialog, QLineEdit, QSpinBox
    from quincy_studio.authoring.quincydraw import FakeModel
    from quincy_studio.gui import card_simulator, lesson_authoring
    from tests.test_authoring_service import FakeSynth

    model = FakeModel()
    monkeypatch.setattr(lesson_authoring, "FluxDrawingModel", lambda path: model)
    monkeypatch.setattr(lesson_authoring, "PiperSynthesizer", FakeSynth)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path))
    calls = []
    documents = []
    monkeypatch.setattr(card_simulator, "show_pdf_preview", lambda _parent, path, title: documents.append((title, path)))
    plan_lesson = lesson_authoring.plan_lesson

    def generate(topic, *, age, minutes, model):
        calls.append((topic, age, minutes, model))
        return plan_lesson(topic, age=age, minutes=minutes, model=model, folder="lsabcde")

    monkeypatch.setattr(lesson_authoring, "plan_lesson", generate)
    window = build_main_window(drawing_flux_path=tmp_path)
    try:
        window.findChild(QPushButton, "studioGoLessons").click()
        window.findChild(QLineEdit, "lessonTopic").setText("Ovocie")
        window.findChild(QSpinBox, "lessonAge").setValue(7)
        window.findChild(QSpinBox, "lessonDuration").setValue(15)
        button = window.findChild(QPushButton, "exportLesson")
        button.click()
        for _ in range(160):
            if button.isEnabled():
                break
            QTest.qWait(20)
            sleep(0.005)
        assert calls == [("Ovocie", 7, 15, model)]
        tabs = window.findChild(QTabWidget)
        assert tabs.currentWidget().objectName() == "cardSimulator"
        assert window.findChild(QLabel, "cardPreviewTitle").text() == "Ovocie"
        assert window.findChild(QComboBox, "cardSimulationCards").currentData() == "lsabcde"
        assert (tmp_path / "lsabcde" / "lekcia.quincy").is_file()
        assert (tmp_path / "lsabcde" / "pracovny-list.pdf").is_file()
        assert (tmp_path / "lsabcde" / "omalovanky.pdf").is_file()
        for document in window.findChildren(QPushButton, "cardPreviewDocument"):
            if document.isEnabled():
                document.click()
        assert documents == [
            ("Pracovný list", tmp_path / "lsabcde" / "pracovny-list.pdf"),
            ("Omaľovánky", tmp_path / "lsabcde" / "omalovanky.pdf"),
        ]
        window.findChild(QPushButton, "cardPreviewBack").click()
        assert tabs.currentWidget().objectName() == "lessonAuthoring"
        assert "lsabcde" in window.findChild(QLabel, "lessonExportStatus").text()
    finally:
        window.close()


def test_studio_lesson_uses_bundled_drawing_model_without_flux(app: QApplication, tmp_path, monkeypatch):
    from time import sleep

    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFileDialog, QLineEdit
    from quincy_studio.authoring.quincydraw import FakeModel
    from quincy_studio.gui import lesson_authoring
    from tests.test_authoring_service import FakeSynth

    local_drawing = tmp_path / "quincy-draw.onnx"
    local_drawing.touch()
    captured = []

    def load_model(path):
        captured.append(path)
        return FakeModel()

    monkeypatch.setattr(lesson_authoring, "load_drawing_model", load_model)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path))
    monkeypatch.setattr(lesson_authoring, "PiperSynthesizer", FakeSynth)
    window = build_main_window(drawing_flux_path=tmp_path / "flux", drawing_model_path=local_drawing)
    try:
        window.findChild(QLineEdit, "lessonTopic").setText("jablko")
        button = window.findChild(QPushButton, "exportLesson")
        button.click()
        for _ in range(160):
            if button.isEnabled():
                break
            QTest.qWait(20)
            sleep(0.005)
        assert captured == [local_drawing]
        assert any(path.is_dir() for path in tmp_path.glob("ls*"))
    finally:
        window.close()


def test_build_main_window_offscreen_has_safety_gated_write_button(app: QApplication):
    window = build_main_window()
    try:
        write_buttons = [
            button
            for button in window.findChildren(QPushButton)
            if "Zapísať" in button.text()
        ]
        assert write_buttons, "expected a write button"
        assert not write_buttons[0].isEnabled(), "write must be disabled without a backup"
    finally:
        window.close()


def test_render_drawing_offscreen_adds_arm_position_dots(app: QApplication):
    scene = QGraphicsScene()

    render_drawing(scene, DRAWING)

    assert len(scene.items()) >= 2, "one dot per motor-angle point is expected"


def test_render_simulation_offscreen_shows_arms_and_angle_readout(app: QApplication):
    scene = QGraphicsScene()

    render_simulation(scene, DRAWING, step=0)

    assert len(scene.items()) >= 1
