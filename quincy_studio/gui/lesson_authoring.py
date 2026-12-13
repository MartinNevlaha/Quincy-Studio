"""A Slovak form for generating a complete lesson offline."""

from __future__ import annotations

from pathlib import Path

from quincy_studio.ai.flux_drawing import FluxDrawingModel
from quincy_studio.ai.onnx_drawing import load_drawing_model
from quincy_studio.audio.piper import PiperSynthesizer
from quincy_studio.authoring.lesson import LESSON_TOPICS, export_lesson
from quincy_studio.engine import plan_lesson
from quincy_studio.gui.authoring_jobs import bind_authoring_job


def build_lesson_authoring(flux_path: Path | None, *, drawing_model_path: Path | None = None, on_export=None):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QCompleter, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
        QPushButton, QSpinBox, QWidget,
    )

    widget = QWidget()
    widget.setObjectName("lessonAuthoring")
    form = QFormLayout(widget)
    intro = QLabel("Zadajte tému, vek detí a trvanie. Quincy pripraví kresby a pracovný list na vytlačenie.")
    intro.setWordWrap(True)
    form.addRow(intro)
    topic = QLineEdit()
    topic.setObjectName("lessonTopic")
    topic.setPlaceholderText("Napríklad Lesné zvieratá alebo mačka, pes")
    completer = QCompleter(sorted(LESSON_TOPICS), topic)
    completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    topic.setCompleter(completer)
    form.addRow("Téma", topic)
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
    base = QLineEdit()
    base.setPlaceholderText("Voliteľné, ak chcete pripraviť obsah na SD kartu")
    browse = QPushButton("Vybrať…")
    browse.setAccessibleName("Vybrať pôvodnú SD kartu pre lekciu")
    row = QHBoxLayout()
    row.addWidget(base)
    row.addWidget(browse)
    form.addRow("Pôvodná SD karta", row)
    button = QPushButton("Vytvoriť a uložiť lekciu…")
    button.setObjectName("exportLesson")
    form.addRow(button)
    status = QLabel()
    status.setTextFormat(Qt.TextFormat.PlainText)
    status.setWordWrap(True)
    status.setObjectName("lessonExportStatus")
    form.addRow(status)

    def success(completed):
        result, title, folder = completed
        if on_export is not None:
            documents = (("Pracovný list", result.worksheet), ("Omaľovánky", result.coloring))
            on_export(widget, result.package, folder, title=title, documents=documents)
        return f"Lekcia bola uložená do {result.root}."

    job = bind_authoring_job(widget, button, status, success=success)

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
        years, minutes = age.value(), duration.value()

        def create():
            if use_bundled:
                model = load_drawing_model(drawing_model_path)
            else:
                model = FluxDrawingModel(flux_path)
            lesson = plan_lesson(name, age=years, minutes=minutes, model=model)
            project = lesson.project
            result = export_lesson(lesson, Path(output) / project.card_folder,
                                   synth=PiperSynthesizer(), base_card=base_card)
            return result, project.title_sk, project.card_folder

        job(create, "Pripravujem kresby a pracovný list. Môže to chvíľu trvať.")

    button.clicked.connect(export)
    browse.clicked.connect(pick_base)
    return widget
