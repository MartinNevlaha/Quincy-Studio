"""A Slovak form for generating a complete lesson offline."""

from __future__ import annotations

from pathlib import Path

from quincy_studio.ai.flux_drawing import FluxDrawingModel
from quincy_studio.ai.onnx_drawing import load_drawing_model
from quincy_studio.audio.piper import PiperSynthesizer
from quincy_studio.authoring.lesson import LESSON_TOPICS, export_lesson
from quincy_studio.authoring.nlp import normalize_input
from quincy_studio.engine import plan_lesson
from quincy_studio.gui.sd_volumes import require_local_export
from quincy_studio.gui.authoring_jobs import bind_authoring_job


def build_lesson_authoring(
    flux_path: Path | None, *, drawing_model_path: Path | None = None,
    on_edit=None, on_simulate=None, on_transfer=None, on_export=None,
):
    from PySide6.QtCore import Qt, QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import (
        QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
        QPushButton, QSpinBox, QWidget,
    )

    widget = QWidget()
    widget.setObjectName("lessonAuthoring")
    form = QFormLayout(widget)
    form.setVerticalSpacing(12)
    form.setContentsMargins(22, 24, 22, 20)
    heading = QLabel("Nová lekcia")
    heading.setProperty("studioHeading", True)
    form.addRow(heading)
    intro = QLabel("Vyberte tému alebo napíšte vlastné motívy oddelené čiarkou. K lekcii dostanete aj QR kartičky a omaľovánky.")
    intro.setWordWrap(True)
    form.addRow(intro)
    themes = QComboBox(objectName="lessonThemes")
    themes.setEditable(True)
    themes.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    themes.addItems(sorted(LESSON_TOPICS))
    themes.setCurrentIndex(-1)
    topic = themes.lineEdit()
    topic.setObjectName("lessonTopic")
    topic.setMaxLength(85)
    topic.setPlaceholderText("Napríklad Lesné zvieratá alebo mačka, pes")
    form.addRow("Téma", themes)
    age = QSpinBox()
    age.setObjectName("lessonAge")
    age.setRange(3, 10)
    age.setValue(5)
    age.setSuffix(" rokov")
    form.addRow("Vek", age)
    duration = QSpinBox()
    duration.setObjectName("lessonDuration")
    duration.setRange(5, 30)
    duration.setValue(10)
    duration.setSuffix(" min")
    form.addRow("Trvanie", duration)
    preview = QLabel()
    preview.setWordWrap(True)
    preview.setTextFormat(Qt.TextFormat.PlainText)
    form.addRow("Motívy", preview)

    def update_preview():
        value = topic.text().strip()
        names = next((words for name, words in LESSON_TOPICS.items()
                      if normalize_input(name) == normalize_input(value)), value.split(","))
        selected = [word.strip() for word in names if word.strip()][:min(5, duration.value() // 5)]
        preview.setText(", ".join(selected) or "Približne päť minút na jeden motív.")

    topic.textChanged.connect(update_preview)
    duration.valueChanged.connect(update_preview)
    update_preview()
    base = QLineEdit(objectName="lessonBase")
    base.setPlaceholderText("Voliteľné, len na vytvorenie samostatného priečinka sd")
    browse = QPushButton("Vybrať…")
    browse.setAccessibleName("Vybrať pôvodnú SD kartu pre lekciu")
    row = QHBoxLayout()
    row.addWidget(base)
    row.addWidget(browse)
    form.addRow("Pôvodná SD karta", row)
    button = QPushButton("Vytvoriť a uložiť lekciu…")
    button.setObjectName("exportLesson")
    button.setProperty("studioPrimary", True)
    form.addRow(button)
    status = QLabel()
    status.setTextFormat(Qt.TextFormat.PlainText)
    status.setWordWrap(True)
    status.setObjectName("lessonExportStatus")
    form.addRow(status)
    results = QWidget()
    actions = QHBoxLayout(results)
    actions.setContentsMargins(0, 0, 0, 0)
    form.addRow(results)
    results.hide()
    saved = None
    primary_folder = None

    def show_folder():
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(saved.root))):
            status.setText(f"Priečinok sa nedá otvoriť. Súbory nájdete v {saved.root}.")

    for label, key, callback in (
        ("Otvoriť priečinok", "lessonFolder", show_folder),
        ("Upraviť", "lessonEdit", lambda: on_edit(saved.package)),
        ("Vyskúšať v simulátore", "lessonSimulate", lambda: on_simulate(saved.package, primary_folder)),
        ("Pripraviť na kartu", "lessonTransfer", lambda: on_transfer(saved.package)),
    ):
        if key != "lessonFolder" and not {"lessonEdit": on_edit, "lessonSimulate": on_simulate,
                                          "lessonTransfer": on_transfer}[key]:
            continue
        action = QPushButton(label, objectName=key)
        action.clicked.connect(callback)
        actions.addWidget(action)

    def completed(completed_export):
        nonlocal saved, primary_folder
        result, primary_folder, title = completed_export
        saved = result
        results.show()
        if on_export and (result.root / "lekcia.quincy").is_file():
            documents = (("Pracovný list", result.worksheet), ("Omaľovánky", result.coloring))
            on_export(widget, result.package, primary_folder, title=title, documents=documents)
        return f"Lekcia bola uložená do {result.root}."

    job = bind_authoring_job(widget, button, status, success=completed)

    def pick_base():
        folder = QFileDialog.getExistingDirectory(widget, "Pôvodná SD karta", base.text())
        if folder:
            base.setText(folder)

    def export():
        name = topic.text().strip()
        if not name:
            status.setText("Zadajte tému lekcie alebo motívy oddelené čiarkou.")
            return
        use_bundled = drawing_model_path is not None and drawing_model_path.is_file() and (
            flux_path is None or not FluxDrawingModel.is_available(flux_path)
        )
        if flux_path is None and not use_bundled:
            status.setText("Chýba model kresieb. Znova nainštalujte úplný offline balík Quincy Studio.")
            return
        base_card = Path(base.text()).expanduser() if base.text().strip() else None
        if base_card is not None and not (base_card / "Effects").is_dir():
            status.setText("V priečinku pôvodnej SD karty chýba Effects.")
            return
        output = QFileDialog.getExistingDirectory(widget, "Uložiť priečinok lekcie do…")
        if not output:
            return
        try:
            require_local_export(Path(output), base_card=base_card)
        except (ValueError, OSError) as exc:
            status.setText(str(exc))
            return
        years, minutes = age.value(), duration.value()
        results.hide()

        def create():
            if use_bundled:
                model = load_drawing_model(drawing_model_path)
            else:
                model = FluxDrawingModel(flux_path)
            lesson = plan_lesson(name, age=years, minutes=minutes, model=model)
            folder = lesson.project.card_folder
            target = Path(output) / folder
            edition = 1
            while target.exists() or target.is_symlink():
                edition += 1
                target = Path(output) / f"{folder}-{edition}"
            result = export_lesson(lesson, target, synth=PiperSynthesizer(), base_card=base_card)
            return result, folder, name

        job(create, "Pripravujem kresby a pracovný list. Môže to chvíľu trvať.")

    button.clicked.connect(export)
    browse.clicked.connect(pick_base)
    return widget
