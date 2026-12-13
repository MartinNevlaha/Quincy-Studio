"""Generate four local FLUX proposals, then export only the chosen robot drawing."""
from __future__ import annotations

from pathlib import Path
from secrets import randbits
from threading import Event

from quincy_formats.errors import QuincyError
from quincy_formats.kinematics import angles_to_coord
from quincy_studio.ai.flux_drawing import FluxDrawingModel, gpu_devices
from quincy_studio.audio.piper import PiperSynthesizer
from quincy_studio.authoring.knowledge import flux_categories
from quincy_studio.authoring.nlp import match_category
from quincy_studio.authoring.projects import CARD_CHOICES, card_choices
from quincy_studio.authoring.service import export_card_project, standalone_card
from quincy_studio.authoring.voice import CardVoice
from quincy_studio.content.build import plan_audio_texts
from quincy_studio.gui.authoring_jobs import AUTHORING_EXECUTOR, bind_authoring_job
from quincy_studio.gui.card_simulator import _play_pcm
from quincy_studio.gui.sd_volumes import require_local_export


def _drawing_icon(drawing):
    """Use the same orientation and calibrated pen coordinates as the card simulator."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

    path = QPainterPath()
    for segment in drawing.segments:
        for i, point in enumerate(segment.points):
            x, y = angles_to_coord(point.left_angle_deg, point.right_angle_deg)
            if i:
                path.lineTo(-x, y)
            else:
                path.moveTo(-x, y)
            if len(segment.points) == 1:
                path.lineTo(-x + 0.001, y)
    pixmap = QPixmap(512, 512)
    pixmap.fill(Qt.GlobalColor.transparent)
    bounds = path.boundingRect()
    scale = 462 / max(bounds.width(), bounds.height(), 0.01)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(256, 256)
        painter.scale(scale, scale)
        painter.translate(-bounds.center())
        pen = QPen(QColor("#176955"), 5.2 / scale, Qt.PenStyle.SolidLine,
                   Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.strokePath(path, pen)
    icon = QIcon()
    for mode in (QIcon.Mode.Normal, QIcon.Mode.Active, QIcon.Mode.Selected):
        icon.addPixmap(pixmap, mode)
    return icon


def _device_picker(parent, root, available):
    from PySide6.QtCore import QSettings, QStandardPaths, QTimer
    from PySide6.QtWidgets import QComboBox

    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    settings = QSettings(str(Path(folder) / "drawing.ini"), QSettings.Format.IniFormat, parent)
    preferred = settings.value("flux/backend", "")
    picker = QComboBox(objectName="cardDevice")
    picker.setAccessibleName("Načítať FLUX na")
    picker.addItem("CPU · procesor", "cpu")
    if not available:
        picker.setEnabled(False)
        return picker

    # Querying the graphics driver can take seconds. Never block the Qt event loop.
    probe = AUTHORING_EXECUTOR.submit(gpu_devices, root)
    timer = QTimer(parent)
    timer.setInterval(80)

    def remember():
        settings.setValue("flux/backend", picker.currentData())
        settings.sync()

    def populate():
        if not probe.done():
            return
        timer.stop()
        devices = probe.result()
        for key, name in devices.items():
            picker.addItem(f"GPU · {name}", key)
        if not devices:
            picker.addItem("GPU · nedostupná")
            picker.model().item(1).setEnabled(False)
            picker.setToolTip("Nenašla sa grafická karta s podporou Vulkan. Skontrolujte ovládač GPU.")
        preferred_index = picker.findData(preferred) if preferred else (1 if devices else 0)
        picker.setCurrentIndex(max(0, preferred_index))
        if preferred_index < 0:
            picker.setToolTip("Uložená grafická karta nie je dostupná. Môžete zvoliť CPU.")
        picker.currentIndexChanged.connect(remember)
        picker.setEnabled(True)

    timer.timeout.connect(populate)
    timer.start()
    picker.setEnabled(False)
    return picker


def build_card_authoring(*, flux_path: Path, on_export=None):
    """Keep the four proposals in memory until the user explicitly saves a selection."""
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import (
        QButtonGroup, QComboBox, QCompleter, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
        QProgressBar, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
    )

    class Proposal(QToolButton):
        def resizeEvent(self, event):
            super().resizeEvent(event)
            edge = max(60, min(self.width() - 22, self.height() - 54))
            self.setIconSize(QSize(edge, edge))

    widget = QWidget(objectName="cardAuthoring")
    widget.setStyleSheet("""
        QToolButton {
            background: white; color: #564777; border: 2px solid #ded7ea;
            border-radius: 14px; font-size: 15px; font-weight: 600; padding: 6px;
        }
        QToolButton:disabled {background: #f4f1f8; color: #807792; border: 1px dashed #c9c1d9;}
        QToolButton:hover, QToolButton:focus {border: 2px solid #9884c8;}
        QToolButton:checked {background: #f0ebff; color: #4a2d8e; border: 3px solid #6746ab;}
        QComboBox {background: white; border: 1px solid #d6cde9; border-radius: 7px;
                   padding: 7px; color: #393451; font-size: 14px;}
        QLabel#cardDrawingModel {font-weight: 650; color: #5b4596;}
        QPushButton#generateCard {font-weight: 650;}
        QWidget#cardAuthoring QPushButton#createCard:disabled {background: #eeebf2; color: #77718d; border: 1px solid #ded7ea;}
    """)
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(22, 16, 22, 12)
    layout.setSpacing(12)
    top = QHBoxLayout()
    heading = QLabel("Nová kartička")
    heading.setProperty("studioHeading", True)
    top.addWidget(heading, 1)
    available = FluxDrawingModel.is_available(flux_path)
    source = QLabel("FLUX.2 Klein · 4B Q4" if available else "FLUX.2 Klein · chýba model")
    source.setObjectName("cardDrawingModel")
    top.addWidget(source)
    layout.addLayout(top)
    body = QHBoxLayout()
    body.setSpacing(20)
    layout.addLayout(body, 1)
    controls = QWidget()
    controls.setMinimumWidth(255)
    controls.setMaximumWidth(360)
    fields = QVBoxLayout(controls)
    fields.setContentsMargins(0, 0, 0, 0)
    fields.setSpacing(9)
    body.addWidget(controls, 4)
    fields.addWidget(QLabel("Čo má Quincy nakresliť?"))
    word = QLineEdit(objectName="cardWord")
    word.setAccessibleName("Motív kartičky")
    word.setPlaceholderText("Napríklad mačka alebo jablko")
    completion = QCompleter(sorted(category.name_sk for category in flux_categories()), word)
    completion.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    word.setCompleter(completion)
    fields.addWidget(word)
    fields.addWidget(QLabel("Načítať FLUX na"))
    device = _device_picker(widget, flux_path, available)
    fields.addWidget(device)
    generate = QPushButton("Vygenerovať 4 návrhy", objectName="generateCard")
    fields.addWidget(generate)
    generate.setEnabled(available)
    cancel = QPushButton("Zastaviť generovanie", objectName="cancelCard")
    fields.addWidget(cancel)
    cancel.hide()
    progress = QProgressBar()
    progress.setRange(0, 0)
    progress.setMaximumHeight(6)
    fields.addWidget(progress)
    progress.hide()
    explanation = QLabel("Vyberte jeden zo štyroch návrhov. V náhľade vidíte ťahy robota.")
    explanation.setWordWrap(True)
    fields.addWidget(explanation)
    fields.addStretch()
    fields.addWidget(QLabel("Slovenský hlas · Lili"))
    audio_row = QHBoxLayout()
    sounds = QComboBox(objectName="cardSounds")
    sounds.setAccessibleName("Nahrávka kartičky")
    sounds.setMinimumContentsLength(12)
    sounds.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    audio_row.addWidget(sounds, 1)
    play = QPushButton("Prehrať", objectName="cardPlaySound")
    audio_row.addWidget(play)
    fields.addLayout(audio_row)
    fields.addStretch()

    def add_directory(label, name, placeholder):
        fields.addWidget(QLabel(label))
        field = QLineEdit(objectName=name)
        field.setAccessibleName(label)
        field.setPlaceholderText(placeholder)
        browse = QPushButton("Vybrať…")
        browse.setAccessibleName(f"Vybrať priečinok – {label}")

        def choose():
            path = QFileDialog.getExistingDirectory(widget, label, field.text())
            if path:
                field.setText(path)

        browse.clicked.connect(choose)
        row = QHBoxLayout()
        row.addWidget(field, 1)
        row.addWidget(browse)
        fields.addLayout(row)
        return field, browse

    destination, choose_dest = add_directory("Kam uložiť kartičku", "cardDestination", "Priečinok v počítači")
    base, choose_base = add_directory("Pôvodná SD karta (voliteľné)", "cardBase", "Len na vytvorenie kópie")
    base.setToolTip("Z pôvodnej karty sa len číta. Kópia vznikne v priečinku kartičky.")
    save = QPushButton("Uložiť kartičku", objectName="createCard")
    fields.addWidget(save)
    save.setEnabled(False)
    grid = QGridLayout()
    grid.setSpacing(12)
    body.addLayout(grid, 7)
    group = QButtonGroup(widget)
    for i in range(CARD_CHOICES):
        tile = Proposal(objectName=f"cardChoice{i + 1}")
        tile.setText(f"Návrh {i + 1}")
        tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        tile.setCheckable(True)
        tile.setEnabled(False)
        tile.setCursor(Qt.CursorShape.PointingHandCursor)
        tile.setMinimumSize(125, 135)
        tile.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        group.addButton(tile, i)
        grid.addWidget(tile, i // 2, i % 2)
    status = QLabel(objectName="cardExportStatus")
    status.setWordWrap(True)
    status.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(status)
    projects = []
    voices = []
    voice = None
    playback = None
    cancelled = Event()
    widget.cancel_generation = cancelled.set

    def stop_audio():
        nonlocal playback
        if playback is not None:
            stop, playback = playback, None
            stop()
        play.setText("Prehrať")

    def toggle_audio():
        nonlocal playback
        if playback is not None or voice is None:
            stop_audio()
            return

        def failed(message):
            stop_audio()
            status.setText(f"Nahrávku sa nepodarilo prehrať. {message}")

        try:
            playback = _play_pcm(widget, voice.clips[sounds.currentData()], stop_audio, failed)
            play.setText("Zastaviť")
        except (RuntimeError, ImportError, OSError) as exc:
            failed(exc)

    widget.stop_card_audio = stop_audio
    def recording_changed():
        stop_audio()
        if voice and sounds.currentData() in voice.texts:
            explanation.setText(voice.texts[sounds.currentData()])

    def set_voice(index):
        nonlocal voice
        stop_audio()
        previous = sounds.currentData()
        voice = voices[index]
        sounds.blockSignals(True)
        sounds.clear()
        labels = {"S00.snd": "Úvod", "L0Q0P.snd": "Hádanka a hláskovanie"}
        count = sum(file.startswith("L0S") for file in voice.clips)
        letters = "".join(projects[index].title_sk.upper().split())
        for i, letter in enumerate(letters):
            for suffix, kind in (("A", "Správne"), ("B", "Ďalší pokus"), ("T", "Pomôcka")):
                labels[f"L0Q{i}{suffix}.snd"] = f"{i + 1}. písmeno {letter} · {kind}"
        for file in voice.clips:
            label = labels.get(file)
            if label is None:
                label = f"Krok {int(file[3:-4]) + 1} z {count}"
            sounds.addItem(label, file)
        sounds.setCurrentIndex(max(0, sounds.findData(previous)))
        sounds.blockSignals(False)
        if group.checkedId() >= 0:
            recording_changed()

    sounds.currentIndexChanged.connect(recording_changed)
    play.clicked.connect(toggle_audio)

    def reset():
        nonlocal voice
        stop_audio()
        voice = None
        voices.clear()
        sounds.clear()
        explanation.setText("Vyberte jeden zo štyroch návrhov. V náhľade vidíte ťahy robota.")
        sounds.setEnabled(False)
        play.setEnabled(False)
        projects.clear()
        group.setExclusive(False)
        for tile in group.buttons():
            tile.setChecked(False)
            tile.setIcon(QIcon())
            tile.setEnabled(False)
        group.setExclusive(True)
        generate.setText("Vygenerovať 4 návrhy")
        save.setEnabled(False)
        status.setText("Kartička sa uloží až po výbere návrhu." if available else
                       "Chýba lokálny FLUX.2 Klein. Dokončite inštaláciu s pripojením na internet.")

    def busy(active, *, drawing=False):
        stop_audio()
        sounds.setEnabled(voice is not None and not active)
        play.setEnabled(voice is not None and not active)
        for control in (word, device, destination, base, choose_dest, choose_base):
            control.setEnabled(not active)
        generate.setEnabled(available and not active)
        save.setEnabled(not active and group.checkedId() >= 0)
        for tile in group.buttons():
            tile.setEnabled(bool(projects) and not active)
        progress.setVisible(active)
        cancel.setVisible(active and drawing)
        generate.setVisible(not active or not drawing)

    def show_choices(result):
        if cancelled.is_set():
            return "Generovanie bolo zastavené."
        choices, recordings = result
        voices.extend(recordings)
        projects.extend(choices)
        set_voice(0)
        for index, project in enumerate(projects):
            group.button(index).setIcon(_drawing_icon(project.lesson_specs[0].steps[0].drawing))
        generate.setText("Vygenerovať nové návrhy")
        return f"Motív „{projects[0].title_sk}“ · Vyberte návrh, ktorý má Quincy nakresliť."

    def select(index):
        set_voice(index)
        save.setEnabled(True)
        strokes = projects[index].lesson_specs[0].steps[0].drawing.segments
        count = sum(file.startswith("L0S") for file in voice.clips)
        spelling = projects[index].title_sk.upper()
        status.setText(f"Návrh {index + 1} · Ťahy {len(strokes)} · Kroky s hlasom {count} · "
                       f"Hláskovanie po písmenách · {spelling}")

    def saved(report):
        if on_export is not None:
            on_export(widget, report.dest / "karticka.quincy", report.folder, title=projects[0].title_sk)
        return f"Kartička bola uložená v {report.dest}."

    drawing_job = bind_authoring_job(widget, generate, status, success=show_choices,
                                     failure="", finished=lambda: busy(False))
    save_job = bind_authoring_job(widget, save, status, success=saved, finished=lambda: busy(False))

    def propose():
        match = match_category(word.text(), categories=flux_categories())
        if not match:
            status.setText("Vyberte známy motív z ponuky, napríklad mačka, pes alebo jablko.")
            return
        if not device.isEnabled():
            status.setText("Počkajte na kontrolu dostupných zariadení.")
            return
        backend = device.currentData()
        reset()
        busy(True, drawing=True)
        cancelled.clear()

        def run():
            model = FluxDrawingModel(flux_path, backend=backend, cancel=cancelled)
            choices = card_choices(match.category, model, seed=randbits(30))
            synth, cache, recordings = PiperSynthesizer(), {}, []
            for choice in choices:
                if cancelled.is_set():
                    raise QuincyError("Generovanie bolo zastavené.")
                texts = plan_audio_texts(standalone_card(choice))
                recordings.append(CardVoice(texts, synth, cache=cache))
            return choices, recordings

        drawing_job(run, f"FLUX vytvára štyri návrhy · {device.currentText()}")

    def export():
        index = group.checkedId()
        if index < 0 or not projects:
            return
        if not destination.text().strip():
            status.setText("Najprv vyberte priečinok na uloženie kartičky.")
            destination.setFocus()
            return
        try:
            parent = Path(destination.text().strip()).expanduser()
            base_card = Path(base.text().strip()).expanduser() if base.text().strip() else None
            require_local_export(parent, base_card=base_card)
            if not parent.is_dir() or (base_card is not None and not base_card.is_dir()):
                raise ValueError("Vyberte existujúci priečinok.")
        except (OSError, RuntimeError, ValueError) as exc:
            status.setText(str(exc))
            return
        project = projects[index]
        selected_voice = voice
        busy(True)
        save_job(lambda: export_card_project(project, synth=selected_voice, base_card=base_card, parent=parent),
                 f"Ukladám návrh {index + 1}, slovenský hlas a QR kódy.")

    word.textChanged.connect(reset)
    generate.clicked.connect(propose)
    cancel.clicked.connect(cancelled.set)
    group.idClicked.connect(select)
    save.clicked.connect(export)
    reset()
    return widget
