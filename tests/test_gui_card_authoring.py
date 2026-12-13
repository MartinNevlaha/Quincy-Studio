import os
from threading import Event
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6", reason="PySide6 is an optional [gui] extra")

from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton, QTabWidget
from PySide6.QtTest import QTest

from quincy_studio.authoring.quincydraw import GalleryModel
from quincy_studio.gui import card_authoring
from quincy_studio.gui.app import build_main_window, create_app


@pytest.fixture
def application():
    return create_app([])


def test_studio_exposes_only_flux_with_legacy_drawing_settings(application, tmp_path, monkeypatch):
    retired = tmp_path / "drawing.onnx"
    retired.touch()
    monkeypatch.setenv("QUINCY_DRAW_MODEL_PATH", str(retired))
    monkeypatch.setenv("QUINCY_DRAW_MODEL_REGISTRY", str(tmp_path / "registry"))
    monkeypatch.setattr(card_authoring.FluxDrawingModel, "is_available", lambda path: path == tmp_path)
    window = build_main_window(drawing_flux_path=tmp_path)
    try:
        assert window.findChild(QComboBox, "cardDrawingSource") is None
        assert window.findChild(QLabel, "cardDrawingModel").text() == "FLUX.2 Klein · nová kresba"
        assert window.findChild(QPushButton, "reviewDrawing") is None
    finally:
        window.close()


def test_window_without_flux_or_gallery_disables_card_export(application, tmp_path, monkeypatch):
    window = build_main_window(drawing_flux_path=tmp_path)
    try:
        _fill_export_form(window, tmp_path)
        button = window.findChild(QPushButton, "createCard")
        assert not button.isEnabled()
        assert "lokálny FLUX" in window.findChild(QLabel, "cardExportStatus").text()
        button.click()
    finally:
        window.close()


def test_window_exports_from_prepared_flux_gallery(application, tmp_path, monkeypatch):
    root = tmp_path / "flux"
    (root / "gallery").mkdir(parents=True)
    (root / "gallery" / "cat.json").write_text("[[[1, 13], [2, 13]], [[3, 14], [3, 15]]]")
    exported = []

    def export_card(word, **kwargs):
        assert word == "mačka"
        assert kwargs["base_card"] == tmp_path / "base"
        assert kwargs["parent"] == tmp_path / "out"
        assert "backup_path" not in kwargs
        exported.append(kwargs["model"])
        dest = kwargs["parent"] / "Quincy-card-test"
        card = dest / "cat0000"
        card.mkdir(parents=True)
        (card / "01.ias").write_text("{[P:/cat0000/S00.snd]}")
        (card / "S00.snd").write_bytes(b"\x18\x00")
        return SimpleNamespace(folder="cat0000", dest=dest)

    monkeypatch.setattr(card_authoring, "export_card", export_card)
    window = build_main_window(drawing_flux_path=root)
    try:
        _fill_export_form(window, tmp_path)
        window.findChild(QPushButton, "studioGoCards").click()
        assert window.findChild(QLineEdit, "cardBackup") is None
        assert "pripravené kresby" in window.findChild(QLabel, "cardDrawingModel").text()
        window.findChild(QPushButton, "createCard").click()
        assert isinstance(exported[0], GalleryModel)
        assert exported[0].root == root
        tabs = window.findChild(QTabWidget)
        assert tabs.currentWidget().objectName() == "cardSimulator"
        assert window.findChild(QComboBox, "cardSimulationCards").currentData() == "cat0000"
        assert window.findChild(QPushButton, "cardSimulationStart").isEnabled()
        window.findChild(QPushButton, "cardPreviewBack").click()
        assert tabs.currentWidget().objectName() == "cardAuthoring"
        assert "cat0000" in window.findChild(QLabel, "cardExportStatus").text()
        assert "Quincy-card-test" in window.findChild(QLabel, "cardExportStatus").text()
    finally:
        window.close()


def test_window_uses_live_flux_by_default_without_blocking(application, tmp_path, monkeypatch):
    class LiveFlux:
        def __init__(self, path):
            assert path == tmp_path

        @classmethod
        def is_available(cls, path):
            return path == tmp_path

    started, release = Event(), Event()
    call = {}

    def export_card(word, **kwargs):
        call.update(word=word, **kwargs)
        started.set()
        assert release.wait(5)
        return SimpleNamespace(folder="qd00029", dest=kwargs["parent"] / "Quincy-card-test")

    monkeypatch.setattr(card_authoring, "FluxDrawingModel", LiveFlux)
    monkeypatch.setattr(card_authoring, "export_card", export_card)
    window = build_main_window(drawing_flux_path=tmp_path)
    try:
        _fill_export_form(window, tmp_path)
        window.findChild(QLineEdit, "cardWord").setText("bicykel")
        assert window.findChild(QLabel, "cardDrawingModel").text() == "FLUX.2 Klein · nová kresba"
        button = window.findChild(QPushButton, "createCard")
        status = window.findChild(QLabel, "cardExportStatus")
        button.click()
        assert started.wait(1)
        assert not button.isEnabled()
        assert "FLUX" in status.text()
        release.set()
        for _ in range(50):
            if button.isEnabled():
                break
            QTest.qWait(20)
        assert button.isEnabled()
        assert "qd00029" in status.text()
        assert isinstance(call["model"], LiveFlux)
        assert call["word"] == "bicykel" and call["variants"] == 1
        assert isinstance(call["seed"], int)
    finally:
        release.set()
        window.close()


def _fill_export_form(window, tmp_path):
    window.findChild(QLineEdit, "cardWord").setText("mačka")
    for field, name in (("cardBase", "base"), ("cardDestination", "out")):
        path = tmp_path / name
        path.mkdir()
        window.findChild(QLineEdit, field).setText(str(path))
