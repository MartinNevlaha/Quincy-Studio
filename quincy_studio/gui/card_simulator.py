"""Qt player for a complete Quincy card, using local IAS, PMD and SND files."""
from __future__ import annotations

from contextlib import ExitStack
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
from string import ascii_lowercase, digits
import wave
from zipfile import BadZipFile

from quincy_formats.errors import QuincyError
from quincy_formats.kinematics import angles_to_coord
from quincy_formats.models import PmdDrawing, SndClip
from quincy_formats.snd import snd_to_pcm16
from quincy_studio.card_playback import open_card_source, preview_media, replay
from quincy_studio.gui.pdf_preview import show_pdf_preview
from quincy_studio.qr.payload import format_payload

_FEEDBACK = {
    "correct": "Správna odpoveď",
    "wrong": "Nesprávna odpoveď",
    "tip": "Pomôcka",
}
_SOURCE_PROMPT = "Vyberte priečinok SD karty alebo balík .quincy."
_DOCUMENT_TITLES = {"pracovny-list.pdf": "Pracovný list", "omalovanky.pdf": "Omaľovánky"}


def _sound_label(event):
    name = PurePosixPath(event.path).name
    stem = PurePosixPath(name).stem.lower()
    if event.feedback:
        title = _FEEDBACK[event.feedback]
    elif stem == "s00":
        title = "Úvod karty"
    elif re.fullmatch(r"l\d+i", stem):
        title = "Úvod k otázkam"
    elif re.fullmatch(r"l\d+q\d+p", stem):
        title = "Otázka"
    else:
        title = "Hlas"
    return f"{title} · {name}"


def _document_label(path):
    name = PurePosixPath(path).name
    return _DOCUMENT_TITLES.get(name.lower(), name)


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
    buffer.setData(snd_to_pcm16(clip.pcm))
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
        target.writeframes(snd_to_pcm16(clip.pcm))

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


def build_card_simulator(*, on_transfer=None, on_edit=None):
    """Create the whole-card simulator; load data with `load_source(path, folder=None)`."""
    from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
    from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import (
        QComboBox, QFileDialog, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel,
        QListWidget, QListWidgetItem, QPushButton, QSplitter, QTabWidget, QVBoxLayout, QWidget,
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
            self._preview_clip = None
            self._return_to_export = None

            layout = QVBoxLayout(self)
            heading = QHBoxLayout()
            self._title = QLabel("Náhľad karty")
            self._title.setObjectName("cardPreviewTitle")
            self._title.setTextFormat(Qt.TextFormat.PlainText)
            self._title.setWordWrap(True)
            font = self._title.font()
            font.setBold(True)
            font.setPointSize(font.pointSize() + 4)
            self._title.setFont(font)
            heading.addWidget(self._title, 1)
            self._edit = control("Upraviť projekt", "previewEdit", lambda: on_edit(self._archive_path), heading)
            self._transfer = control("Pripraviť na kartu", "previewTransfer",
                                     lambda: on_transfer(self._archive_path), heading)
            self._edit.hide()
            self._transfer.hide()
            self._back = control("Späť k úpravám", "cardPreviewBack", self._go_back, heading)
            self._back.hide()
            layout.addLayout(heading)

            sources = QHBoxLayout()
            control("Otvoriť priečinok karty…", "cardSimulationOpenSd", self.choose_source, sources)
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

            self._documents = QHBoxLayout()
            layout.addLayout(self._documents)

            self._status = QLabel()
            self._status.setObjectName("cardSimulationStatus")
            self._status.setTextFormat(Qt.TextFormat.PlainText)
            self._status.setWordWrap(True)
            self._status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(self._status)

            splitter = QSplitter(Qt.Orientation.Horizontal)
            drawing_panel = QWidget()
            drawing_layout = QVBoxLayout(drawing_panel)
            drawing_layout.setContentsMargins(0, 0, 0, 0)
            self._drawings = QComboBox()
            self._drawings.setObjectName("cardPreviewDrawings")
            self._drawings.setAccessibleName("Kresba na zobrazenie")
            self._drawings.setPlaceholderText("Bez kresby")
            self._drawings.currentIndexChanged.connect(self._show_preview_drawing)
            drawing_layout.addWidget(self._drawings)
            self._paper = PaperView(QGraphicsScene(paper_rect, self))
            self._paper.setObjectName("cardSimulationPaper")
            self._paper.setAccessibleName("Kresba karty")
            self._paper.setBackgroundBrush(QBrush(QColor("#fbfcfa")))
            self._paper.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._paper.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._paper.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            drawing_layout.addWidget(self._paper, 1)
            splitter.addWidget(drawing_panel)

            self._panes = QTabWidget()
            sounds_panel = QWidget()
            sounds_layout = QVBoxLayout(sounds_panel)
            self._sounds = QListWidget()
            self._sounds.setObjectName("cardPreviewSounds")
            self._sounds.setAccessibleName("Zvuky karty")
            self._sounds.setWordWrap(True)
            self._sounds.currentRowChanged.connect(self._sync_controls)
            self._sounds.itemDoubleClicked.connect(self._play_preview_sound)
            sounds_layout.addWidget(self._sounds, 1)
            self._audio_status = QLabel()
            self._audio_status.setTextFormat(Qt.TextFormat.PlainText)
            self._audio_status.setWordWrap(True)
            sounds_layout.addWidget(self._audio_status)
            sound_buttons = QHBoxLayout()
            self._play_clip = control("Prehrať zvuk", "cardPreviewPlay", self._play_preview_sound, sound_buttons)
            self._stop_clip = control("Zastaviť zvuk", "cardPreviewStop", self._stop_preview_sound, sound_buttons)
            sounds_layout.addLayout(sound_buttons)
            self._panes.addTab(sounds_panel, "Zvuky karty")

            self._history = QListWidget()
            self._history.setObjectName("cardSimulationHistory")
            self._history.setAccessibleName("Priebeh prehrávania")
            self._history.setWordWrap(True)
            self._panes.addTab(self._history, "Priebeh simulácie")
            splitter.addWidget(self._panes)
            splitter.setStretchFactor(0, 3)
            splitter.setStretchFactor(1, 2)
            splitter.setSizes([600, 340])
            layout.addWidget(splitter, 1)

            playback = QHBoxLayout()
            self._start = control("Spustiť simuláciu", "cardSimulationStart", self._start_card, playback)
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

        def show_export(self, path, folder=None, *, title="", documents=()) -> bool:
            """Show the exported assets immediately, with full replay available on demand."""
            return self.load_source(path, folder, title=title, documents=documents)

        def set_export_return(self, callback):
            self._return_to_export = callback
            self._back.setVisible(callback is not None)

        def _go_back(self):
            if self._return_to_export is not None:
                self.stop()
                self._return_to_export()

        def load_source(
            self, path: Path | str, folder: str | None = None, *, title="", documents=(),
        ) -> bool:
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
            self._edit.setVisible(archive_path is not None and on_edit is not None)
            self._transfer.setVisible(archive_path is not None and on_transfer is not None)
            self._title.setText(title or source.title or "Náhľad karty")
            self.set_export_return(None)
            if documents:
                self._set_documents((label, Path(document)) for label, document in documents)
            else:
                self._set_documents((_document_label(document), document) for document in source.documents)
            self._cards.blockSignals(True)
            self._cards.clear()
            for name in source.folders:
                self._cards.addItem(name, name)
            if folder is None and archive_path:
                folder = next((name for name in source.folders if name.startswith("ls")), None)
            self._cards.setCurrentIndex(self._cards.findData(folder) if folder is not None else 0)
            self._cards.blockSignals(False)
            self._source_label.setText(str(path))
            self._select_card()
            return True

        def _set_documents(self, documents):
            while self._documents.count():
                item = self._documents.takeAt(0)
                if button := item.widget():
                    button.hide()
                    button.setEnabled(False)
                    button.deleteLater()
            for label, document in documents:
                control(label, "cardPreviewDocument",
                        lambda _checked=False, path=document, title=label: self._open_document(path, title),
                        self._documents)
            if self._archive_path is not None:
                folder = self._archive_path.parent
                title = "Priečinok s QR kódom" if (folder / "qr.svg").is_file() else "Otvoriť priečinok"
                control(title, "previewFolder", self._open_folder, self._documents)
            self._documents.addStretch()

        def _open_folder(self):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            folder = self._archive_path.parent
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                self._message("Priečinok sa nepodarilo otvoriť", str(folder))

        def _open_document(self, document, title):
            try:
                source = self._source.read_document(document) if isinstance(document, str) else document
                show_pdf_preview(self, source, title)
            except (OSError, QuincyError, ValueError) as exc:
                self._message("PDF sa nepodarilo otvoriť", str(exc))

        def release_source(self, path: Path | str) -> None:
            """Release the selected package before another view saves over it."""
            if self._archive_path is None or self._archive_path != Path(path).resolve():
                return
            self.stop()
            self._source_stack.close()
            self._source = self._source_path = self._archive_path = None
            self._edit.hide()
            self._transfer.hide()
            self._cards.clear()
            self._title.setText("Náhľad karty")
            self.set_export_return(None)
            self._set_documents(())
            self._source_label.setText(_SOURCE_PROMPT)
            self._status.clear()

        def choose_source(self):
            directory = QFileDialog.getExistingDirectory(self, "Otvoriť priečinok karty", self._starting_directory())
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
            self._drawings.blockSignals(True)
            self._drawings.clear()
            self._sounds.clear()
            self._audio_status.clear()
            self._panes.setCurrentIndex(0)
            folder = self._cards.currentData()
            if not folder:
                self._drawings.blockSignals(False)
                self._sync_controls()
                return
            self._status.setText(f"Kód kartičky {format_payload('A', folder).raw}")
            try:
                program = self._source.read_program(folder)
                events = tuple(preview_media(program))
                questions = [line.number for line in program.lines if any(i.op == "C" for i in line.instructions)]
                self._letters = ({number: f"Písmeno {i} z {len(questions)}" for i, number in enumerate(questions, 1)}
                                 if len(questions) > 1 and questions == list(range(questions[0], questions[-1] + 1))
                                 else {})
                for event in events:
                    if event.kind == "drawing":
                        number = self._drawings.count() + 1
                        name = PurePosixPath(event.path).name
                        title = "Kresba po správnej odpovedi" if event.feedback else f"Kresba {number}"
                        title = self._letters.get(event.line, title)
                        self._drawings.addItem(f"{title} · {name}", event)
                    else:
                        label = _sound_label(event)
                        if event.line in self._letters:
                            label = f"{self._letters[event.line]} · {label}"
                        item = QListWidgetItem(label)
                        item.setData(Qt.ItemDataRole.UserRole, event)
                        item.setToolTip(event.path)
                        self._sounds.addItem(item)
            except (QuincyError, OSError, ValueError) as exc:
                self._message("Náhľad karty sa nepodarilo načítať", str(exc))
            finally:
                if self._drawings.count():
                    self._drawings.setCurrentIndex(0)
                self._drawings.blockSignals(False)
            if self._sounds.count():
                self._sounds.setCurrentRow(0)
            else:
                self._audio_status.setText("Táto karta neobsahuje zvukové klipy.")
            self._show_preview_drawing()
            self._sync_controls()

        def _show_preview_drawing(self):
            if self._flow is not None:
                return
            event = self._drawings.currentData()
            self._paper.clear_paper()
            if event is not None:
                try:
                    self._paper.add_drawing(self._source.read_media(event))
                except (ArithmeticError, OSError, QuincyError, ValueError) as exc:
                    self._message("Kresbu sa nepodarilo zobraziť", str(exc))

        def _play_preview_sound(self):
            item = self._sounds.currentItem()
            if item is None or self._flow is not None:
                return
            self._stop_preview_sound()
            token = self._preview_clip = object()
            self._audio_status.setText(f"Prehráva sa · {item.text()}")
            self._sync_controls()
            try:
                clip = self._source.read_media(item.data(Qt.ItemDataRole.UserRole))
                self._cancel_audio = _play_pcm(
                    self, clip, lambda: self._finish_preview_sound(token),
                    lambda reason: self._finish_preview_sound(token, reason),
                )
            except (ImportError, OSError, QuincyError, RuntimeError, ValueError) as exc:
                self._finish_preview_sound(token, str(exc))

        def _finish_preview_sound(self, token, reason=None):
            if self._preview_clip is token:
                self._stop_preview_sound()
                if reason:
                    self._audio_status.setText(f"Zvuk sa nepodarilo prehrať. {reason}")

        def _stop_preview_sound(self):
            if self._preview_clip is not None:
                self._preview_clip = None
                self._stop_audio()
                self._audio_status.clear()
                self._sync_controls()

        def _start_card(self):
            if self._source is None:
                return
            self._stop_preview_sound()
            self._panes.setCurrentWidget(self._history)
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
            self._stop_preview_sound()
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
            self._drawings.setEnabled(self._drawings.count() > 0 and not running)
            self._sounds.setEnabled(not running)
            self._play_clip.setEnabled(not running and self._sounds.currentItem() is not None)
            self._stop_clip.setEnabled(self._preview_clip is not None)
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
                    if event.line in self._letters:
                        detail = f"{self._letters[event.line]} · {detail}"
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

        def hideEvent(self, event):
            self.stop()
            super().hideEvent(event)

    return CardSimulator()
