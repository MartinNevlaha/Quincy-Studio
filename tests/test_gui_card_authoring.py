import os
from threading import Event
from time import monotonic, sleep
from zipfile import ZipFile

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6", reason="PySide6 is an optional [gui] extra")

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton, QTabWidget, QToolButton

from quincy_formats.pmd import parse_pmd, serialize_pmd
from quincy_studio.gui import card_authoring
from quincy_studio.gui.app import build_main_window, create_app
from quincy_studio.packaging.quincy_pkg import unpack
from tests.test_authoring_service import FakeSynth


@pytest.fixture
def application(tmp_path, monkeypatch):
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(tmp_path / "settings"))
    monkeypatch.setattr(card_authoring, "gpu_devices", lambda _: {"vulkan0": "Graphics card"})
    return create_app([])


def wait_for(app, done):
    deadline = monotonic() + 8
    while not done():
        app.processEvents()
        sleep(.01)
        assert monotonic() < deadline


def test_card_letter_preserves_straight_sides_after_pmd_round_trip():
    from math import dist
    from quincy_formats.kinematics import angles_to_coord
    from quincy_formats.pmd import parse_pmd
    from quincy_studio.authoring.lettering import draw_letter

    letter = draw_letter("M", right=3.4, top=17.85, width=0.8, height=1.05, refine=True)
    segment, = parse_pmd(serialize_pmd(letter)).segments
    points = [angles_to_coord(p.left_angle_deg, p.right_angle_deg) for p in segment.points]
    assert max(dist(a, b) for a, b in zip(points, points[1:])) < 0.101
    for xs, side in ((points[:12], 3.4), (points[-12:], 2.6)):
        assert all(abs(x - side) < 0.001 for x, _ in xs)


def test_window_without_flux_never_silently_exports_from_gallery_or_onnx(application, tmp_path, monkeypatch):
    retired = tmp_path / "drawing.onnx"
    retired.touch()
    (tmp_path / "gallery").mkdir()
    (tmp_path / "gallery/cat.json").write_text("[[[1, 13], [2, 13]]]")
    monkeypatch.setenv("QUINCY_DRAW_MODEL_PATH", str(retired))
    window = build_main_window(drawing_flux_path=tmp_path, drawing_model_path=retired)
    try:
        assert window.findChild(QComboBox, "cardDrawingSource") is None
        assert not window.findChild(QPushButton, "generateCard").isEnabled()
        assert not window.findChild(QPushButton, "createCard").isEnabled()
        assert "lokálny FLUX" in window.findChild(QLabel, "cardExportStatus").text()
    finally:
        window.close()


def test_four_live_flux_choices_export_only_selected_pmd_and_reopen(application, tmp_path, monkeypatch):
    pytest.importorskip("qrcode")
    started, release = Event(), Event()
    calls = []
    proposals = []
    real_choices = card_authoring.card_choices

    def capture(*args, **kwargs):
        result = real_choices(*args, **kwargs)
        proposals.extend(result)
        return result

    class LiveFlux:
        def __init__(self, path, *, backend, cancel):
            assert path == tmp_path
            self.backend = backend

        @staticmethod
        def is_available(path):
            return path == tmp_path

        def generate_drawings(self, category, *, seed, count):
            calls.append((category.name_sk, count, self.backend))
            started.set()
            assert release.wait(5)
            return [[[(1.0, 13.0), (2.0 + i / 2, 13.0), (1.0, 14.0)]] for i in range(count)]

    monkeypatch.setattr(card_authoring, "FluxDrawingModel", LiveFlux)
    monkeypatch.setattr(card_authoring, "card_choices", capture)
    monkeypatch.setattr(card_authoring, "PiperSynthesizer", FakeSynth)
    window = build_main_window(drawing_flux_path=tmp_path)
    try:
        window.findChild(QPushButton, "studioGoCards").click()
        device = window.findChild(QComboBox, "cardDevice")
        wait_for(application, device.isEnabled)
        assert device.currentData() == "vulkan0"
        assert "4B" in window.findChild(QLabel, "cardDrawingModel").text()
        word = window.findChild(QLineEdit, "cardWord")
        generate = window.findChild(QPushButton, "generateCard")
        save = window.findChild(QPushButton, "createCard")
        status = window.findChild(QLabel, "cardExportStatus")
        word.setText("nie je v zozname")
        generate.click()
        assert "známy motív" in status.text() and not calls
        word.setText("mikulas")
        generate.click()
        assert started.wait(1)
        assert not generate.isEnabled() and not save.isEnabled() and not device.isEnabled()
        assert "FLUX" in status.text()
        release.set()
        wait_for(application, generate.isEnabled)
        tiles = [window.findChild(QToolButton, f"cardChoice{i}") for i in range(1, 5)]
        assert all(t.isEnabled() and not t.icon().isNull() for t in tiles)
        assert not save.isEnabled() and not list(tmp_path.glob("Quincy-*"))
        played = []
        def play(parent, clip, finished, failed):
            played.append(clip)
            return lambda: None
        monkeypatch.setattr(card_authoring, "_play_pcm", play)
        sounds = window.findChild(QComboBox, "cardSounds")
        assert sounds.count() == 25 and sounds.isEnabled()
        tiles[2].click()
        assert sounds.itemText(1) == "Krok 1 z 2"
        assert "7. písmeno Š" in sounds.itemText(sounds.count() - 1)
        sounds.setCurrentIndex(1)
        window.findChild(QPushButton, "cardPlaySound").click()
        assert len(played) == 1
        assert save.isEnabled()
        save.click()
        assert "priečinok" in status.text()
        window.findChild(QLineEdit, "cardDestination").setText(str(tmp_path))
        window.findChild(QLineEdit, "cardBase").setText(str(tmp_path))
        save.click()
        assert "mimo" in status.text() and not list(tmp_path.glob("Quincy-*"))
        window.findChild(QLineEdit, "cardBase").clear()
        save.click()
        wait_for(application, generate.isEnabled)
        assert calls == [("Mikuláš", 4, "vulkan0")]
        package, = tmp_path.glob("Quincy-*/karticka.quincy")
        assert unpack(package).verify_integrity() and (package.parent / "qr.svg").is_file()
        expected = serialize_pmd(proposals[2].lesson_specs[0].steps[0].drawing)
        with ZipFile(package) as z:
            folder = package.parent.name.split("-")[-1]
            first, second = [parse_pmd(z.read(f"{folder}/L0D{i}.pmd")).segments[0] for i in range(2)]
            assert first.points[-1] == second.points[0]
            assert first.points + second.points[1:] == parse_pmd(expected).segments[0].points
            assert z.read(f"{folder}/L0Q0C.pmd") != expected
            assert b"[C:m]" in z.read(f"{folder}/01.ias")
            assert z.read(f"{folder}/L0S0.snd") == played[0].pcm
        assert window.findChild(QTabWidget).currentWidget().objectName() == "cardSimulator"
        window.findChild(QPushButton, "cardPreviewBack").click()
        assert window.findChild(QTabWidget).currentWidget().objectName() == "cardAuthoring"
        device.setCurrentIndex(0)
        generate.click()
        wait_for(application, generate.isEnabled)
        assert calls[-1] == ("Mikuláš", 4, "cpu")
        assert not save.isEnabled()
        tiles[1].click()
        word.setText("pes")
        assert not save.isEnabled() and all(t.icon().isNull() for t in tiles)
    finally:
        release.set()
        window.close()
    reopened = build_main_window(drawing_flux_path=tmp_path)
    try:
        device = reopened.findChild(QComboBox, "cardDevice")
        wait_for(application, device.isEnabled)
        assert device.currentData() == "cpu"
    finally:
        reopened.close()


def test_cancel_generation_and_cpu_only_mode(application, tmp_path, monkeypatch):
    monkeypatch.setattr(card_authoring, "gpu_devices", lambda _: {})
    monkeypatch.setattr(card_authoring.FluxDrawingModel, "is_available", staticmethod(lambda _: True))

    def stop(self, *args, **kwargs):
        assert self.backend == "cpu" and self.cancel.wait(3)
        self._check_cancelled()

    monkeypatch.setattr(card_authoring.FluxDrawingModel, "generate_drawings", stop)
    window = build_main_window(drawing_flux_path=tmp_path)
    try:
        device = window.findChild(QComboBox, "cardDevice")
        wait_for(application, device.isEnabled)
        assert device.currentData() == "cpu" and not device.model().item(1).isEnabled()
        window.findChild(QLineEdit, "cardWord").setText("Mikuláš")
        generate = window.findChild(QPushButton, "generateCard")
        generate.click()
        window.findChild(QPushButton, "cancelCard").click()
        wait_for(application, generate.isEnabled)
        assert "zastavené" in window.findChild(QLabel, "cardExportStatus").text()
        assert not window.findChild(QPushButton, "createCard").isEnabled()
        assert not list(tmp_path.glob("Quincy-*"))
    finally:
        window.close()
