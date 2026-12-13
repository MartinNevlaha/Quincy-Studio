from contextlib import contextmanager

import pytest

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment, serialize_pmd
from quincy_formats.ias import parse_ias
from quincy_studio.card_playback import CardPlaybackError, open_card_source, replay
from quincy_studio.packaging.quincy_pkg import QuincyPackage, pack


def _write_card(root):
    card = root / "apple00"
    card.mkdir(parents=True)
    (card / "01.ias").write_text(
        "{[P:/apple00/open.snd][D:/apple00/draw.pmd][B:]}\n"
        "{[C:a][a:/apple00/right.snd][b:/Effects/wrong.snd]"
        "[c:/apple00/draw.PMD][e:/Effects/hint.snd]}",
        encoding="ascii",
    )
    (card / "open.snd").write_bytes(b"\x01\x02\x03\x04")
    (card / "right.snd").write_bytes(b"\x05\x06")
    (card / "draw.PMD").write_bytes(serialize_pmd(PmdDrawing(
        None, (PmdSegment((PmdPoint(60.0, 120.0), PmdPoint(65.0, 125.0))),),
    )))
    effects = root / "Effects"
    effects.mkdir()
    (effects / "wrong.snd").write_bytes(b"\x07\x08")
    (effects / "hint.snd").write_bytes(b"\x09\x0a")


@pytest.mark.parametrize("packaged", [False, True])
def test_replay_card_media_and_virtual_controls_follow_ias(tmp_path, packaged):
    root = tmp_path / "SD"
    _write_card(root)
    path = pack(root, tmp_path / "test.quincy", title="Jablko") if packaged else root

    with open_card_source(path) as source:
        assert source.folders == ("apple00",)
        flow = replay(source.read_program("apple00"))

        intro = next(flow)
        assert (intro.kind, intro.path, intro.line) == ("sound", "/apple00/open.snd", 1)
        assert source.read_media(intro).pcm == b"\x01\x02\x03\x04"
        drawing = next(flow)
        assert (drawing.kind, drawing.path) == ("drawing", "/apple00/draw.pmd")
        assert source.read_media(drawing).segments[0].points[-1].left_angle_deg == 65.0
        assert next(flow).kind == "button"
        assert flow.send("!Bx000000").kind == "button"

        waiting = flow.send("button")
        assert (waiting.kind, waiting.expected, waiting.line) == ("card", "!Ba000000", 2)
        assert flow.send("!Aapple00") == waiting
        wrong = flow.send("!Bx000000")
        assert (wrong.feedback, source.read_media(wrong).pcm) == ("wrong", b"\x07\x08")
        assert next(flow) == waiting
        hint = flow.send("tip")
        assert (hint.feedback, source.read_media(hint).pcm) == ("tip", b"\x09\x0a")
        assert next(flow) == waiting
        correct = flow.send("!Ba000000")
        assert (correct.feedback, source.read_media(correct).pcm) == ("correct", b"\x05\x06")
        assert next(flow).path == "/apple00/draw.PMD"
        with pytest.raises(StopIteration):
            next(flow)


def test_replay_unsupported_standalone_branch_reports_ias_line():
    flow = replay(parse_ias("\n{[a:/apple00/unused.snd]}", source_name="apple00/01.ias"))
    with pytest.raises(CardPlaybackError, match=r"apple00/01\.ias.*2.*a"):
        next(flow)


def test_replay_invalid_media_type_explains_which_asset_is_needed():
    flow = replay(parse_ias("{[D:/apple00/audio.snd]}"))
    with pytest.raises(CardPlaybackError, match=r"/apple00/audio\.snd.*\.pmd"):
        next(flow)


def test_card_source_media_symlink_outside_sd_is_rejected(tmp_path):
    root = tmp_path / "SD"
    _write_card(root)
    outside = tmp_path / "outside.snd"
    outside.write_bytes(b"\x01\x02")
    media = root / "apple00" / "open.snd"
    media.unlink()
    try:
        media.symlink_to(outside)
    except OSError:
        pytest.skip("File symlinks are unavailable")
    with open_card_source(root) as source:
        intro = next(replay(source.read_program("apple00")))
        with pytest.raises(CardPlaybackError, match="/apple00/open.snd"):
            source.read_media(intro)


def test_build_card_simulator_virtual_controls_and_asynchronous_media(tmp_path, monkeypatch):
    pytest.importorskip("PySide6", reason="PySide6 is an optional GUI extra")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QComboBox, QGraphicsView, QListWidget, QPushButton

    from quincy_studio.gui import card_simulator

    recorded = []

    def play_pcm(parent, clip, finished, failed):
        recorded.append((clip.pcm, finished))
        return lambda: None

    monkeypatch.setattr(card_simulator, "_play_pcm", play_pcm)
    app = QApplication.instance() or QApplication([])
    root = tmp_path / "SD"
    _write_card(root)
    widget = card_simulator.build_card_simulator()

    try:
        start = widget.findChild(QPushButton, "cardSimulationStart")
        stop = widget.findChild(QPushButton, "cardSimulationStop")
        skip = widget.findChild(QPushButton, "cardSimulationSkip")
        button = widget.findChild(QPushButton, "cardSimulationButton")
        answers = widget.findChild(QComboBox, "cardSimulationAnswers")
        scan = widget.findChild(QPushButton, "cardSimulationScan")
        tip = widget.findChild(QPushButton, "cardSimulationTip")
        history = widget.findChild(QListWidget, "cardSimulationHistory")
        view = widget.findChild(QGraphicsView, "cardSimulationPaper")

        assert not start.isEnabled()
        assert widget.load_source(root, "apple00")
        start.click()
        assert recorded[-1][0] == b"\x01\x02\x03\x04"
        assert skip.isEnabled() and not button.isEnabled() and not scan.isEnabled()
        recorded[-1][1]()
        app.processEvents()
        assert view.scene().items() and button.isEnabled()

        button.click()
        assert scan.isEnabled() and tip.isEnabled()
        answers.setCurrentIndex(answers.findData("!Bx000000"))
        scan.click()
        assert recorded[-1][0] == b"\x07\x08"
        stale_callback = recorded[-1][1]
        skip.click()
        tip.click()
        assert recorded[-1][0] == b"\x09\x0a"
        stale_callback()
        assert skip.isEnabled() and not scan.isEnabled()
        recorded[-1][1]()
        answers.setCurrentIndex(answers.findData("!Ba000000"))
        scan.click()
        assert recorded[-1][0] == b"\x05\x06"
        recorded[-1][1]()
        app.processEvents()

        assert len(view.scene().items()) == 2
        assert "Karta dokončená" in history.item(history.count() - 1).text()
        assert start.isEnabled() and not stop.isEnabled()

        start.click()
        stop.click()
        recorded[-1][1]()
        app.processEvents()
        assert not view.scene().items() and not button.isEnabled()
        assert "zastavené" in history.item(history.count() - 1).text()
    finally:
        widget.close()


def test_export_preview_shows_drawings_audio_and_printables_without_running_scenario(tmp_path, monkeypatch):
    pytest.importorskip("PySide6", reason="PySide6 is an optional GUI extra")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QComboBox, QGraphicsView, QLabel, QListWidget, QPushButton

    from quincy_studio.gui import card_simulator

    played = []
    stopped = []
    opened = []
    monkeypatch.setattr(card_simulator, "_play_pcm", lambda parent, clip, finished, failed: (
        played.append(clip.pcm) or (lambda: stopped.append(clip.pcm))
    ))
    monkeypatch.setattr(card_simulator, "show_pdf_preview", lambda parent, source, title: opened.append((source, title)))
    app = QApplication.instance() or QApplication([])
    root = tmp_path / "SD"
    _write_card(root)
    printables = root / "tlac"
    printables.mkdir()
    worksheet = printables / "pracovny-list.pdf"
    worksheet.write_bytes(b"PDF bytes passed to the viewer")
    archive = pack(root, tmp_path / "lekcia.quincy", title="Jablko")
    widget = card_simulator.build_card_simulator()
    try:
        assert widget.show_export(archive, "apple00", title="Jablko", documents=(("Pracovný list", worksheet),))
        assert "Jablko" in widget.findChild(QLabel, "cardPreviewTitle").text()
        assert widget.findChild(QGraphicsView, "cardSimulationPaper").scene().items()
        drawing = widget.findChild(QComboBox, "cardPreviewDrawings")
        assert drawing.count() == 1
        assert played == []

        sounds = widget.findChild(QListWidget, "cardPreviewSounds")
        assert sounds.count() == 4
        wrong_index = next(i for i in range(sounds.count()) if "Nesprávna odpoveď" in sounds.item(i).text())
        sounds.setCurrentRow(wrong_index)
        widget.findChild(QPushButton, "cardPreviewPlay").click()
        assert played == [b"\x07\x08"]
        widget.findChild(QPushButton, "cardPreviewStop").click()
        assert stopped == played

        widget.findChild(QPushButton, "cardPreviewDocument").click()
        assert opened == [(worksheet, "Pracovný list")]
        assert widget.load_source(archive)
        app.processEvents()
        next(button for button in widget.findChildren(QPushButton, "cardPreviewDocument") if button.isEnabled()).click()
        assert opened[-1] == (worksheet.read_bytes(), "Pracovný list")
    finally:
        widget.close()


def test_release_source_closes_only_the_matching_open_package(tmp_path, monkeypatch):
    pytest.importorskip("PySide6", reason="PySide6 is an optional GUI extra")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton

    from quincy_studio.gui.card_simulator import build_card_simulator

    app = QApplication.instance() or QApplication([])
    root = tmp_path / "SD"
    _write_card(root)
    (root / "apple00" / "01.ias").write_text("{[B:]}", encoding="ascii")
    archive_path = pack(root, tmp_path / "apple.quincy", title="Jablko")
    verify = QuincyPackage.verified_archive
    opened = []

    @contextmanager
    def observe_archive(package):
        with verify(package) as archive:
            opened.append(archive)
            yield archive

    monkeypatch.setattr(QuincyPackage, "verified_archive", observe_archive)
    monkeypatch.chdir(tmp_path)
    widget = build_card_simulator()
    try:
        assert widget.load_source("apple.quincy")
        cards = widget.findChild(QComboBox, "cardSimulationCards")
        start = widget.findChild(QPushButton, "cardSimulationStart")
        button = widget.findChild(QPushButton, "cardSimulationButton")
        status = widget.findChild(QLabel, "cardSimulationStatus")
        start.click()
        assert opened[0].fp is not None and button.isEnabled()

        widget.release_source(tmp_path / "other.quincy")
        assert opened[0].fp is not None and button.isEnabled()
        assert cards.currentData() == "apple00"

        widget.release_source(archive_path)
        assert opened[0].fp is None
        assert cards.count() == 0 and not start.isEnabled() and not button.isEnabled()
        assert status.text() == ""

        assert widget.load_source(root)
        widget.release_source(root)
        assert cards.currentData() == "apple00" and start.isEnabled()
    finally:
        widget.close()
        app.processEvents()


def test_native_pcm_can_be_cancelled_repeatedly_then_complete(monkeypatch):
    multimedia = pytest.importorskip("PySide6.QtMultimedia")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from time import monotonic, sleep

    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget
    from quincy_formats import SndClip
    from quincy_studio.gui.card_simulator import _play_pcm

    app = QApplication.instance() or QApplication([])
    output = multimedia.QMediaDevices.defaultAudioOutput()
    pcm = multimedia.QAudioFormat()
    pcm.setSampleRate(16000)
    pcm.setChannelCount(1)
    pcm.setSampleFormat(multimedia.QAudioFormat.SampleFormat.Int16)
    if output.isNull() or not output.isFormatSupported(pcm):
        pytest.skip("This desktop has no native 16 kHz PCM audio output")

    widget = QWidget()
    outcomes = []
    clip = SndClip(None, b"\0\0" * 8000)

    def wait_for(condition):
        deadline = monotonic() + 2
        while not condition() and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert condition()

    try:
        for _ in range(6):
            cancel = _play_pcm(widget, clip, lambda: outcomes.append("finished"), outcomes.append)
            QTest.qWait(60)
            cancel()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert outcomes == []
        cancel = _play_pcm(widget, clip, lambda: outcomes.append("finished"), outcomes.append)
        wait_for(lambda: bool(outcomes))
        cancel()
        assert outcomes == ["finished"]
    finally:
        widget.close()
        app.processEvents()
