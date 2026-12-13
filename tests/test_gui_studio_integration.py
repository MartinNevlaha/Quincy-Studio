"""Desktop entry points for the verified SD, project and replay workflows."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6", reason="PySide6 is an optional GUI dependency")

from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QLabel, QLineEdit, QPushButton, QTabWidget, QTableWidget

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment
from quincy_studio.gui.app import build_main_window, create_app
from quincy_studio.gui.drawing_editor import build_drawing_editor
from quincy_studio.packaging.quincy_pkg import pack


@pytest.fixture(scope="module")
def app():
    return create_app([])


def test_main_window_import_action_opens_quincy_archive_in_project_editor(app, tmp_path, monkeypatch):
    source = tmp_path / "source"
    card = source / "test001"
    card.mkdir(parents=True)
    (card / "01.ias").write_text("{[P:/test001/S00.snd]}")
    (card / "S00.snd").write_bytes(b"\x18\x00")
    archive = pack(source, tmp_path / "card.quincy", title="Karta v štúdiu")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args, **_kw: (str(archive), ""))
    window = build_main_window()
    try:
        action = window.findChild(QAction, "importQuincy")
        assert action is not None
        action.trigger()
        tabs = window.findChild(QTabWidget)
        assert tabs.tabText(tabs.currentIndex()) == "Projekt .quincy"
        assert "Karta v štúdiu" in window.findChild(QLabel, "projectStatus").text()
        assert window.findChild(QAction, "saveQuincy") is not None
        window.findChild(QPushButton, "simulateProject").click()
        assert tabs.currentWidget().objectName() == "cardSimulator"
        assert window.findChild(QPushButton, "cardSimulationStart").isEnabled()
    finally:
        window.close()


def test_main_window_tools_offer_sd_selection_validation_and_whole_card_simulation(app):
    window = build_main_window()
    try:
        tabs = window.findChild(QTabWidget)
        required = {
            "chooseSdTarget": "SD karta",
            "openCardSimulator": "Simulátor karty",
        }
        for action_name, tab_name in required.items():
            action = window.findChild(QAction, action_name)
            assert action is not None
            if action_name == "openCardSimulator":
                action.trigger()
                assert tabs.tabText(tabs.currentIndex()) == tab_name
        assert window.findChild(QAction, "validateSd") is not None
    finally:
        window.close()


def test_drawing_editor_returns_imported_project_geometry_and_applies_an_edit(app):
    untouched = PmdSegment((PmdPoint(60.13, 119.87), PmdPoint(61.13, 120.87)))
    edited = PmdSegment((PmdPoint(44, 120), PmdPoint(46, 125)))
    original = PmdDrawing(None, (edited, untouched))
    changes = []
    widget = build_drawing_editor()
    try:
        button = widget.findChild(QPushButton, "applyProjectDrawing")
        widget.load_project_drawing(original, changes.append)
        button.click()
        assert changes == [original]
        widget.load_project_drawing(original, changes.append)
        points = widget.findChild(QTableWidget, "drawingPoints")
        before = float(points.item(0, 0).text())
        points.item(0, 0).setText(str(before + 0.1))
        button.click()
        assert len(changes) == 2 and changes[-1].segments != original.segments
        assert changes[-1].segments[0].points[1] == edited.points[1]
        assert changes[-1].segments[1] == untouched
    finally:
        widget.close()


def test_main_window_validation_selects_report_for_actual_sd_contents(app, tmp_path):
    root = tmp_path / "karte"
    root.mkdir()
    (root / "Version.txt").write_text("117\n")
    card = root / "test001"
    card.mkdir()
    (card / "01.ias").write_text("{[P:/test001/missing.snd]}")
    window = build_main_window()
    try:
        window.findChild(QLineEdit, "sdTarget").setText(str(root))
        window.findChild(QAction, "validateSd").trigger()
        tabs = window.findChild(QTabWidget)
        for _ in range(100):
            if tabs.currentWidget().objectName() == "validationReport":
                break
            QTest.qWait(20)
        assert tabs.currentWidget().objectName() == "validationReport"
        report = window.findChild(QLabel, "validationSummary").text()
        assert str(root) in report and "1 chýb" in report
    finally:
        window.close()


def test_drawing_editor_reads_the_original_photo_without_tracing(app, tmp_path, monkeypatch):
    from quincy_studio.ai.vision import Recognition
    from quincy_studio.gui import drawing_editor

    model_path = tmp_path / "quincyvision-345.onnx"
    model_path.touch()
    photo_model = tmp_path / "quincyvision-photo.onnx"
    photo_model.touch()
    image = tmp_path / "paper.jpg"
    seen = []

    class PhotoModel:
        def __init__(self, path):
            assert path == photo_model

        def recognize(self, path):
            seen.append(path)
            return Recognition("cat", .9, .1, False)

    monkeypatch.setattr(drawing_editor, "OnnxPhotoClassifier", PhotoModel)
    monkeypatch.setattr(drawing_editor, "OnnxDrawingClassifier", lambda path: path)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args, **_kw: (str(image), ""))

    def reject_motor_import(*_args, **_kw):
        pytest.fail("Photograph recognition must not depend on motor-path tracing")

    monkeypatch.setattr(drawing_editor, "import_robot_drawing", reject_motor_import)
    widget = build_drawing_editor(vision_path=model_path)
    try:
        widget.findChild(QPushButton, "recognizePhoto").click()
        assert seen == [image]
        assert "mačka" in widget.findChild(QLabel, "drawingStatus").text()

        def recognize_pmd(classifier, paths):
            assert classifier == model_path
            assert paths
            return Recognition("dog", .9, .1, False)

        monkeypatch.setattr(drawing_editor, "recognize_drawing", recognize_pmd)
        segment = PmdSegment((PmdPoint(60, 120), PmdPoint(61, 121)))
        widget.load_project_drawing(PmdDrawing(None, (segment,)), lambda _drawing: None)
        widget.findChild(QPushButton, "recognizeDrawing").click()
        assert seen == [image]
        assert "pes" in widget.findChild(QLabel, "drawingStatus").text()
    finally:
        widget.close()
