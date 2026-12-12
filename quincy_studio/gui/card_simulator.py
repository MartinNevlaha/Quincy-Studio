"""Qt player for a complete Quincy card, using local IAS, PMD and SND files."""
from __future__ import annotations

from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from string import ascii_lowercase, digits
import wave
from zipfile import BadZipFile

from quincy_formats.errors import QuincyError
from quincy_formats.kinematics import angles_to_coord
from quincy_formats.models import PmdDrawing, SndClip
from quincy_studio.card_playback import open_card_source, replay
from quincy_studio.qr.payload import format_payload

_FEEDBACK = {
    "correct": "Správna odpoveď",
    "wrong": "Nesprávna odpoveď",
    "tip": "Pomôcka",
}
_SOURCE_PROMPT = "Vyberte priečinok SD karty alebo balík .quincy."


def _play_pcm(parent, clip: SndClip, finished, failed):
    """Play one SND clip asynchronously using the desktop's audio output."""
    from PySide6.QtCore import QBuffer, QIODevice, QTimer
    from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices

    device = QMediaDevices.defaultAudioOutput()
    if device.isNull():
        raise RuntimeError("Nie je dostupné zvukové výstupné zariadenie.")

    pcm = QAudioFormat()
    pcm.setSampleRate(clip.sample_rate)
    pcm.setChannelCount(clip.channels)
    pcm.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    if not device.isFormatSupported(pcm):
        return _play_converted_pcm(parent, device, clip, finished, failed)

    sink = QAudioSink(device, pcm, parent)
    buffer = QBuffer(sink)
    buffer.setData(clip.pcm)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    active = True

    def report(state):
        if not active:
            return
        if state == QAudio.State.IdleState and buffer.atEnd():
            QTimer.singleShot(0, sink, lambda: active and finished())
        elif state == QAudio.State.StoppedState and sink.error() != QAudio.Error.NoError:
            error = sink.error().name
            QTimer.singleShot(0, sink, lambda: active and failed(error))

    def cancel():
        nonlocal active
        active = False
        sink.reset()
        sink.deleteLater()

    sink.stateChanged.connect(report)
    QTimer.singleShot(0, sink, lambda: active and sink.start(buffer))
    return cancel


def _play_converted_pcm(parent, device, clip, finished, failed):
    """Use Qt's converter when the device cannot accept the original PCM layout."""
    from PySide6.QtCore import QBuffer, QIODevice, QTimer, QUrl
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

    binary = BytesIO()
    with wave.open(binary, "wb") as target:
        target.setnchannels(clip.channels)
        target.setsampwidth(clip.sample_width_bytes)
        target.setframerate(clip.sample_rate)
        target.writeframes(clip.pcm)

    player = QMediaPlayer(parent)
    if not player.isAvailable():
        player.deleteLater()
        raise RuntimeError("Zvuková služba Qt nie je dostupná.")
    output = QAudioOutput(device, player)
    player.setAudioOutput(output)
    buffer = QBuffer(player)
    buffer.setData(binary.getvalue())
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    cancelled = False

    def media_status(status):
        if not cancelled and status == QMediaPlayer.MediaStatus.EndOfMedia:
            QTimer.singleShot(0, player, lambda: not cancelled and finished())

    def media_error(error, message):
        if not cancelled:
            QTimer.singleShot(0, player, lambda: not cancelled and failed(message or str(error)))

    def start():
        if not cancelled:
            player.setSourceDevice(buffer, QUrl("quincy-clip.wav"))
        if not cancelled:
            player.play()

    def cancel():
        nonlocal cancelled
        cancelled = True
        player.stop()
        player.deleteLater()

    player.mediaStatusChanged.connect(media_status)
    player.errorOccurred.connect(media_error)
    QTimer.singleShot(0, player, start)
    return cancel


def build_card_simulator():
    """Create the whole-card simulator; load data with `load_source(path, folder=None)`."""
    from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
    from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import (
        QComboBox, QFileDialog, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel,
        QListWidget, QPushButton, QSplitter, QVBoxLayout, QWidget,
    )

    # Fixed physical scale and orientation for drawings composed of several PMDs.
    pixels_per_cm = 24.0
    paper_rect = QRectF(-300, 184, 600, 392)

    class PaperView(QGraphicsView):
        def resizeEvent(self, event):
            super().resizeEvent(event)
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

        def add_drawing(self, drawing: PmdDrawing):
            ink = QColor("#176955")
            pen = QPen(QBrush(ink), 2.4, Qt.PenStyle.SolidLine,
                       Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            pen.setCosmetic(True)
            path = QPainterPath()
            for segment in drawing.segments:
                points = [
                    QPointF(-x * pixels_per_cm, y * pixels_per_cm)
                    for x, y in (angles_to_coord(point.left_angle_deg, point.right_angle_deg)
                                 for point in segment.points)
                ]
                if len(points) == 1:
                    self.scene().addEllipse(
                        points[0].x() - 2, points[0].y() - 2, 4, 4, QPen(Qt.PenStyle.NoPen), QBrush(ink),
                    )
                elif points:
                    path.moveTo(points[0])
                    for point in points[1:]:
                        path.lineTo(point)
            if not path.isEmpty():
                self.scene().addPath(path, pen)
            bounds = self.scene().itemsBoundingRect()
            if not self.scene().sceneRect().contains(bounds) and not bounds.isEmpty():
                self.scene().setSceneRect(paper_rect.united(bounds.adjusted(-20, -20, 20, 20)))
                self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

        def clear_paper(self):
            self.scene().clear()
            self.scene().setSceneRect(paper_rect)
            self.fitInView(paper_rect, Qt.AspectRatioMode.KeepAspectRatio)

    def control(text, name, command, row):
        button = QPushButton(text)
        button.setObjectName(name)
        button.clicked.connect(command)
        row.addWidget(button)
        return button

    class CardSimulator(QWidget):
        def __init__(self):
            super().__init__()
            self.setObjectName("cardSimulator")
            self._source_stack = ExitStack()
            source_stack = self._source_stack
            self.destroyed.connect(lambda *_: source_stack.close())
            self._source = None
            self._source_path = None
            self._archive_path = None
            self._flow = None
            self._event = None
            self._cancel_audio = None

            layout = QVBoxLayout(self)
            sources = QHBoxLayout()
            control("Otvoriť SD priečinok…", "cardSimulationOpenSd", self.choose_source, sources)
            control("Otvoriť .quincy…", "cardSimulationOpenPackage", self.choose_package, sources)
            self._cards = QComboBox()
            self._cards.setObjectName("cardSimulationCards")
            self._cards.setAccessibleName("Karta na prehrávanie")
            sources.addWidget(self._cards, 1)
            layout.addLayout(sources)

            self._source_label = QLabel(_SOURCE_PROMPT)
            self._source_label.setTextFormat(Qt.TextFormat.PlainText)
            self._source_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._source_label.setWordWrap(True)
            layout.addWidget(self._source_label)

            self._status = QLabel()
            self._status.setObjectName("cardSimulationStatus")
            self._status.setTextFormat(Qt.TextFormat.PlainText)
            self._status.setWordWrap(True)
            self._status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(self._status)

            splitter = QSplitter(Qt.Orientation.Horizontal)
            self._paper = PaperView(QGraphicsScene(paper_rect, self))
            self._paper.setObjectName("cardSimulationPaper")
            self._paper.setAccessibleName("Kresba karty")
            self._paper.setBackgroundBrush(QBrush(QColor("#fbfcfa")))
            self._paper.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._paper.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._paper.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            splitter.addWidget(self._paper)
            self._history = QListWidget()
            self._history.setObjectName("cardSimulationHistory")
            self._history.setAccessibleName("Priebeh prehrávania")
            self._history.setWordWrap(True)
            splitter.addWidget(self._history)
            splitter.setStretchFactor(0, 3)
            splitter.setStretchFactor(1, 2)
            splitter.setSizes([600, 340])
            layout.addWidget(splitter, 1)

            playback = QHBoxLayout()
            self._start = control("Spustiť kartu", "cardSimulationStart", self._start_card, playback)
            self._stop = control("Zastaviť", "cardSimulationStop", self.stop, playback)
            self._skip = control("Preskočiť zvuk", "cardSimulationSkip", self._skip_sound, playback)
            playback.addStretch()
            self._button = control("Tlačidlo robota", "cardSimulationButton", self._press_button, playback)
            layout.addLayout(playback)

            quiz = QHBoxLayout()
            label = QLabel("Kartička s odpoveďou")
            self._answers = QComboBox()
            self._answers.setObjectName("cardSimulationAnswers")
            label.setBuddy(self._answers)
            quiz.addWidget(label)
            alphabet = ascii_lowercase + digits
            for answer in alphabet + "".join(chr(code) for code in range(32, 127) if chr(code) not in alphabet):
                self._answers.addItem(answer if answer != " " else "Medzera", format_payload("B", answer).raw)
            quiz.addWidget(self._answers)
            self._scan = control("Priložiť kartičku", "cardSimulationScan", self._scan_answer, quiz)
            self._tip = control("Pomôcka", "cardSimulationTip", self._give_tip, quiz)
            quiz.addStretch()
            layout.addLayout(quiz)
            self._cards.currentIndexChanged.connect(self._select_card)
            self._sync_controls()

        def load_source(self, path: Path | str, folder: str | None = None) -> bool:
            """Load a local SD directory or a verified .quincy and select a card."""
            self.stop()
            try:
                source_path = Path(path).resolve(strict=True)
                with ExitStack() as opened:
                    source = opened.enter_context(open_card_source(source_path))
                    if folder is not None and folder not in source.folders:
                        raise ValueError(f"Karta {folder!r} sa v zdroji nenašla.")
                    archive_path = source_path if source_path.is_file() else None
                    self._source_stack.close()
                    self._source_stack.enter_context(opened.pop_all())
            except (BadZipFile, OSError, QuincyError, ValueError) as exc:
                self._message("Zdroj sa nepodarilo otvoriť", str(exc))
                return False

            self._source = source
            self._source_path = source_path
            self._archive_path = archive_path
            self._cards.blockSignals(True)
            self._cards.clear()
            for name in source.folders:
                self._cards.addItem(name, name)
            self._cards.setCurrentIndex(self._cards.findData(folder) if folder is not None else 0)
            self._cards.blockSignals(False)
            self._source_label.setText(str(path))
            self._select_card()
            return True

        def release_source(self, path: Path | str) -> None:
            """Release the selected package before another view saves over it."""
            if self._archive_path is None or self._archive_path != Path(path).resolve():
                return
            self.stop()
            self._source_stack.close()
            self._source = self._source_path = self._archive_path = None
            self._cards.clear()
            self._source_label.setText(_SOURCE_PROMPT)
            self._status.clear()

        def choose_source(self):
            directory = QFileDialog.getExistingDirectory(self, "Otvoriť SD priečinok", self._starting_directory())
            if directory:
                return self.load_source(directory)
            return False

        def choose_package(self):
            path, _ = QFileDialog.getOpenFileName(
                self, "Otvoriť balík", self._starting_directory(), "Balík Quincy (*.quincy)",
            )
            if path:
                return self.load_source(path)
            return False

        def _starting_directory(self):
            if self._source_path is None:
                return ""
            return str(self._source_path if self._source_path.is_dir() else self._source_path.parent)

        def _select_card(self):
            self.stop()
            self._paper.clear_paper()
            self._history.clear()
            folder = self._cards.currentData()
            if folder:
                self._status.setText(f"Karta {format_payload('A', folder).raw} je pripravená.")

        def _start_card(self):
            if self._source is None:
                return
            self._paper.clear_paper()
            self._history.clear()
            folder = self._cards.currentData()
            try:
                self._flow = replay(self._source.read_program(folder))
            except (QuincyError, OSError, ValueError) as exc:
                self._replay_failed(exc)
                return
            self._message("Karta spustená", format_payload("A", folder).raw)
            self._advance()

        def stop(self):
            running = self._flow is not None
            self._flow = None
            self._event = None
            self._stop_audio()
            self._sync_controls()
            if running:
                self._message("Prehrávanie zastavené")

        def _stop_audio(self):
            cancel, self._cancel_audio = self._cancel_audio, None
            if cancel is not None:
                cancel()

        def _sync_controls(self):
            running = self._flow is not None
            kind = self._event.kind if self._event else None
            self._cards.setEnabled(self._cards.count() > 0 and not running)
            self._start.setEnabled(self._cards.currentIndex() >= 0 and not running)
            self._stop.setEnabled(running)
            self._skip.setEnabled(kind == "sound")
            self._button.setEnabled(kind == "button")
            for control in (self._answers, self._scan, self._tip):
                control.setEnabled(kind == "card")

        def _message(self, title, detail=""):
            message = f"{title} · {detail}" if detail else title
            self._status.setText(message)
            self._history.addItem(message)
            self._history.scrollToBottom()

        def _replay_failed(self, error):
            self._flow = None
            self.stop()
            self._message("Scenár sa nepodarilo prehrať", str(error))

        def _advance(self, answer=None):
            if self._flow is None:
                return
            self._event = None
            self._stop_audio()
            try:
                event = self._flow.send(answer)
                self._event = event
                self._sync_controls()
                detail = f"Riadok {event.line}"
                if event.path:
                    detail = f"{detail} · {event.path}"
                if event.kind == "button":
                    self._message("Čaká na tlačidlo", detail)
                elif event.kind == "card":
                    self._message("Čaká na kartičku", detail)
                else:
                    media = self._source.read_media(event)
                    if isinstance(media, PmdDrawing):
                        self._paper.add_drawing(media)
                        self._message("Kresba pridaná", detail)
                        QTimer.singleShot(0, self, lambda: self._media_finished(event))
                    else:
                        self._message(_FEEDBACK.get(event.feedback, "Prehráva sa hlas"), detail)
                        self._start_audio(event, media)
            except StopIteration:
                self._flow = None
                self._sync_controls()
                self._message("Karta dokončená")
            except (QuincyError, ArithmeticError, OSError, ValueError) as exc:
                self._replay_failed(exc)

        def _start_audio(self, event, clip):
            try:
                self._cancel_audio = _play_pcm(
                    self, clip, lambda: self._media_finished(event),
                    lambda reason: self._audio_failed(event, reason),
                )
            except (ImportError, OSError, RuntimeError) as exc:
                self._audio_failed(event, str(exc))

        def _audio_failed(self, event, reason):
            if self._event is event:
                self._stop_audio()
                self._message("Zvuk sa nepodarilo prehrať. Môžete ho preskočiť", reason)

        def _media_finished(self, event):
            if self._event is event:
                self._advance()

        def _skip_sound(self):
            if self._event is not None and self._event.kind == "sound":
                self._advance()

        def _press_button(self):
            self._advance("button")

        def _scan_answer(self):
            self._advance(self._answers.currentData())

        def _give_tip(self):
            self._advance("tip")

        def closeEvent(self, event):
            self.stop()
            super().closeEvent(event)

    return CardSimulator()
