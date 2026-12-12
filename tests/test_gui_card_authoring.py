import os
from threading import Event
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6", reason="PySide6 is an optional [gui] extra")

from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton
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
    monkeypatch.setattr(card_authoring, "create_card", lambda *a, **k: pytest.fail("unexpected export"))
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

    def create_card(word, **kwargs):
        assert word == "mačka"
        assert kwargs["base_card"] == tmp_path / "base"
        assert kwargs["dest"] == tmp_path / "out"
        assert kwargs["backup_path"] == tmp_path / "backup"
        exported.append(kwargs["model"])
        return SimpleNamespace(folder="cat0000", dest=kwargs["dest"])

    monkeypatch.setattr(card_authoring, "create_card", create_card)
    window = build_main_window(drawing_flux_path=root)
    try:
        _fill_export_form(window, tmp_path)
        assert "pripravené kresby" in window.findChild(QLabel, "cardDrawingModel").text()
        window.findChild(QPushButton, "createCard").click()
        assert isinstance(exported[0], GalleryModel)
        assert exported[0].root == root
        assert "cat0000" in window.findChild(QLabel, "cardExportStatus").text()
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

    def create_card(word, **kwargs):
        call.update(word=word, **kwargs)
        started.set()
        assert release.wait(5)
        return SimpleNamespace(folder="qd00029", dest=kwargs["dest"])

    monkeypatch.setattr(card_authoring, "FluxDrawingModel", LiveFlux)
    monkeypatch.setattr(card_authoring, "create_card", create_card)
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
    for field, name in (("cardBase", "base"), ("cardDestination", "out"), ("cardBackup", "backup")):
        path = tmp_path / name
        path.mkdir()
        window.findChild(QLineEdit, field).setText(str(path))
