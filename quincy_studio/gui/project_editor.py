"""Slovak desktop editor for the source and card assets inside a .quincy package."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from zipfile import BadZipFile

from quincy_formats import PmdSegment, QuincyError, read_pmd
from quincy_studio.packaging.project_archive import ProjectArchive

from .authoring_jobs import AUTHORING_EXECUTOR
from .sd_volumes import require_local_export

_PACKAGE_ERRORS = (OSError, QuincyError, RuntimeError, ValueError, BadZipFile)
_PACKAGE_FILTER = "Quincy (*.quincy)"


def build_project_editor(
    *, on_simulate=None, on_edit_drawing=None, can_replace=None, on_loaded=None, on_document=None, before_save=None, synthesizer=None,
):
    """Build the portable project editor without importing Qt at module import time."""
    from PySide6.QtCore import QSignalBlocker, Qt, QTimer
    from PySide6.QtWidgets import (
        QApplication, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
        QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QSplitter,
        QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
    )

    class ProjectEditor(QWidget):
        def __init__(self):
            super().__init__()
            self.setObjectName("projectEditor")
            self.document = None
            self.projects = {}
            self._session = object()
            self._pending_save = None
            self._save_timer = QTimer(self)
            self._save_timer.setInterval(50)
            self._save_timer.timeout.connect(self._finish_save)

            layout = QVBoxLayout(self)
            actions = QHBoxLayout()
            self.open_button = QPushButton("Otvoriť .quincy…", objectName="openProject")
            self.save_button = QPushButton("Uložiť .quincy…", objectName="saveProject")
            self.replay_button = QPushButton("Náhľad uloženej karty", objectName="simulateProject")
            for button in (self.open_button, self.save_button, self.replay_button):
                actions.addWidget(button)
            actions.addStretch()
            layout.addLayout(actions)

            self.cards = QComboBox(objectName="projectCard")
            cards_label = QLabel("Karta")
            cards_label.setBuddy(self.cards)
            cards = QFormLayout()
            cards.addRow(cards_label, self.cards)
            layout.addLayout(cards)

            body = QSplitter(Qt.Orientation.Horizontal)
            self.tree = QTreeWidget(objectName="projectTree")
            self.tree.setHeaderLabel("Obsah karty")
            self.tree.setAccessibleName("Lekcie, kroky, kvízy a vetvy karty")
            body.addWidget(self.tree)
            details = QScrollArea()
            details.setWidgetResizable(True)
            contents = QWidget()
            self.details = QFormLayout(contents)
            self.details.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            self.details.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
            details.setWidget(contents)
            body.addWidget(details)
            body.setStretchFactor(1, 2)
            layout.addWidget(body, 1)

            self.status = QLabel("Otvorte balík .quincy.", objectName="projectStatus")
            self.status.setTextFormat(Qt.TextFormat.PlainText)
            self.status.setWordWrap(True)
            layout.addWidget(self.status)

            self.open_button.clicked.connect(self.choose_package)
            self.save_button.clicked.connect(self.choose_save)
            self.replay_button.clicked.connect(self._simulate)
            self.cards.currentIndexChanged.connect(self._show_card)
            self.tree.currentItemChanged.connect(self._show_details)
            self._show_card()

        def choose_package(self):
            """Open a native dialog for a package and preserve unsaved edits on cancel."""
            if self._pending_save is not None:
                return False
            start = str(self.document.package.path.parent) if self.document else ""
            filename, _ = QFileDialog.getOpenFileName(self, "Otvoriť balík Quincy", start, _PACKAGE_FILTER)
            return bool(filename) and self.confirm_discard() and (
                can_replace is None or can_replace()
            ) and self.load_package(filename)

        def confirm_discard(self):
            """Ask before discarding pending changes to the opened project."""
            if self._pending_save is not None:
                return False
            return not self._dirty() or QMessageBox.question(
                self, "Neuložené zmeny", "Zahodiť neuložené zmeny v balíku?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
            ) == QMessageBox.StandardButton.Yes

        def load_package(self, path):
            """Load a verified package and leave the current project intact if import fails."""
            if self._pending_save is not None:
                return False
            try:
                document = ProjectArchive.load(path)
            except _PACKAGE_ERRORS as exc:
                self.status.setText(f"Balík sa nepodarilo otvoriť. {exc}")
                return False
            self._session = object()
            self._load_document(document)
            title = document.package.manifest.get("title") or document.package.path.stem
            if document.projects:
                self.status.setText(f"Otvorený balík {title}.")
            else:
                self.status.setText(f"Balík {title} neobsahuje editovateľný zdroj. Karty môžete spustiť v simulátore.")
            if on_loaded is not None:
                on_loaded()
            return True

        def choose_save(self):
            """Save the current source and all cards to a chosen .quincy file."""
            if self._pending_save is not None or not self.projects:
                return False
            path = self.document.package.path
            suggestion = path.with_stem(f"{path.stem}-upraveny") if self._dirty() else path
            filename, _ = QFileDialog.getSaveFileName(self, "Uložiť balík Quincy", str(suggestion), _PACKAGE_FILTER)
            if not filename:
                return False
            target = self._save_target(filename)
            if target is None:
                return False
            if not Path(filename).suffix and (target.exists() or target.is_symlink()):
                if QMessageBox.question(
                    self, "Nahradiť balík", f"Nahradiť existujúci súbor {target.name}?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
                ) != QMessageBox.StandardButton.Yes:
                    return False
            if not self._prepare_save(target):
                return False
            self._pending_save = AUTHORING_EXECUTOR.submit(
                self.document.save, target, tuple(self.projects.values()), synthesizer=synthesizer,
            )
            self.setEnabled(False)
            self.status.setText("Ukladám balík a pripravujem zmenené hlasové nahrávky.")
            self._save_timer.start()
            return True

        def _save_target(self, path):
            target = Path(path)
            if not target.suffix:
                target = target.with_suffix(".quincy")
            if target.suffix.lower() != ".quincy":
                self.status.setText("Názov súboru musí mať príponu .quincy.")
                return None
            return target.absolute()

        def _prepare_save(self, target):
            try:
                require_local_export(target)
                if before_save is not None:
                    before_save(target)
            except _PACKAGE_ERRORS as exc:
                self.status.setText(f"Balík sa nepodarilo pripraviť na uloženie. {exc}")
                return False
            return True

        def _finish_save(self):
            if self._pending_save is None or not self._pending_save.done():
                return
            completed, self._pending_save = self._pending_save, None
            self._save_timer.stop()
            self.setEnabled(True)
            try:
                saved = completed.result()
            except _PACKAGE_ERRORS as exc:
                self.status.setText(f"Balík sa nepodarilo uložiť. {exc}")
            else:
                self._saved(saved)

        def save_package(self, path):
            """Save atomically and retain the current session when packaging fails."""
            if self._pending_save is not None or not self.projects:
                return False
            target = self._save_target(path)
            if target is None or not self._prepare_save(target):
                return False
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                saved = self.document.save(target, tuple(self.projects.values()), synthesizer=synthesizer)
            except _PACKAGE_ERRORS as exc:
                self.status.setText(f"Balík sa nepodarilo uložiť. {exc}")
                return False
            finally:
                QApplication.restoreOverrideCursor()
            self._saved(saved)
            return True

        def _saved(self, saved):
            self._load_document(saved, selected=self.cards.currentData())
            self.status.setText(f"Balík uložený do {saved.package.path}.")

        def _dirty(self):
            return self.document is not None and tuple(self.projects.values()) != self.document.projects

        def _load_document(self, document, *, selected=None):
            self.document = document
            if on_document is not None:
                on_document(document.package.path, document.package.manifest.get("title") or document.package.path.stem)
            self.projects = {project.card_folder: project for project in document.projects}
            with QSignalBlocker(self.cards):
                self.cards.clear()
                for folder in document.folders:
                    self.cards.addItem(self._card_label(folder), folder)
                index = self.cards.findData(selected) if selected else 0
                self.cards.setCurrentIndex(max(0, index))
            self._show_card()

        def _card_label(self, folder):
            project = self.projects.get(folder)
            return f"{project.title_sk} · {folder}" if project is not None else folder

        def _show_card(self):
            folder = self.cards.currentData()
            self.save_button.setEnabled(bool(self.projects))
            self.replay_button.setEnabled(bool(folder) and on_simulate is not None)
            self.tree.clear()
            project = self.projects.get(folder)
            if project is None:
                self._show_details()
                return
            root = self._node(self.tree, "Karta", ("project", -1, -1))
            for index, lesson in enumerate(project.lesson_specs):
                item = self._node(root, f"Lekcia {index + 1}", ("lesson", index, -1))
                for kind, title, values in (
                    ("steps", "Krok", lesson.steps), ("quizzes", "Kvíz", lesson.quizzes),
                    ("branches", "Vetva príbehu", lesson.branches),
                ):
                    for child in range(len(values)):
                        self._node(item, f"{title} {child + 1}", (kind, index, child))
            self.tree.expandAll()
            self.tree.setCurrentItem(root)

        @staticmethod
        def _node(parent, title, location):
            item = QTreeWidgetItem(parent, [title])
            item.setData(0, Qt.ItemDataRole.UserRole, location)
            return item

        def _show_details(self):
            while self.details.rowCount():
                self.details.removeRow(0)
            item = self.tree.currentItem()
            folder = self.cards.currentData()
            if item is None:
                if folder:
                    self.details.addRow(QLabel("Táto karta je dostupná na simuláciu."))
                return

            location = item.data(0, Qt.ItemDataRole.UserRole)
            kind = location[0]
            entity = self._entity(folder, location)

            def edit(**fields):
                self._edit(folder, location, **fields)

            if kind == "project":
                self._text("Slovenský názov", "projectTitleSlovak", entity.title_sk, lambda value: edit(title_sk=value))
                self._text("Anglický názov", "projectTitleEnglish", entity.title_en, lambda value: edit(title_en=value))
                self.details.addRow("Jazyk nahrávok", QLabel(entity.language.upper()))
                self.details.addRow("Priečinok", QLabel(entity.card_folder))
            elif kind in ("lesson", "steps"):
                self._text("Hovorený text", "projectNarration", entity.prompt,
                           lambda value: edit(prompt=value or None), multiline=True)
                self._drawing(folder, location, entity.drawing)
            elif kind == "quizzes":
                for label, name, key, multi, placeholder in (
                    ("QR odpoveď", "Answer", "answer", False, ""),
                    ("Otázka", "Prompt", "prompt_sk", True, ""),
                    ("Správna odpoveď", "Correct", "correct_sk", True, ""),
                    ("Nesprávna odpoveď", "Wrong", "wrong_sk", True, "Použiť spoločnú nahrávku"),
                    ("Nápoveda", "Tip", "tip_sk", True, ""),
                ):
                    self._text(label, f"projectQuiz{name}", getattr(entity, key),
                               lambda value, field=key: edit(**{field: value or None if field == "wrong_sk" else value}),
                               multiline=multi, placeholder=placeholder)
            elif kind == "branches":
                self._text("QR odpoveď", "projectBranchAnswer", entity.answer, lambda value: edit(answer=value))
                self._text("Slovenský popis", "projectBranchLabelSlovak", entity.label_sk, lambda value: edit(label_sk=value))
                self._text("Anglický popis", "projectBranchLabelEnglish", entity.label_en, lambda value: edit(label_en=value))
                step = QSpinBox(objectName="projectBranchTarget")
                step.setRange(0, 2**31 - 1)
                step.setValue(min(entity.next_step, step.maximum()))
                step.valueChanged.connect(lambda value: edit(next_step=value))
                self.details.addRow("Cieľový krok (od 0)", step)
                note = QLabel("Vetvy sú súčasťou zdroja projektu. Ich vykonanie na robote nie je overené.")
                note.setWordWrap(True)
                self.details.addRow(note)

        def _text(self, label, name, value, on_change, *, multiline=False, placeholder=""):
            if multiline:
                field = QPlainTextEdit(objectName=name)
                field.setPlainText(value or "")
                field.setFixedHeight(round(field.fontMetrics().lineSpacing() * 3.2))
                field.textChanged.connect(lambda: on_change(field.toPlainText()))
            else:
                field = QLineEdit(value or "", objectName=name)
                field.textChanged.connect(on_change)
            field.setPlaceholderText(placeholder)
            caption = QLabel(label)
            caption.setBuddy(field)
            self.details.addRow(caption, field)

        def _drawing(self, folder, location, drawing):
            session = self._session

            def apply(value):
                if session is not self._session:
                    return False
                if self._pending_save is not None:
                    self.status.setText("Počkajte na dokončenie ukladania balíka.")
                    return False
                self._edit(folder, location, drawing=value)
                selected = self.tree.currentItem()
                if self.cards.currentData() == folder and selected is not None:
                    if selected.data(0, Qt.ItemDataRole.UserRole) == location:
                        self._show_details()
                return True

            def import_pmd():
                filename, _ = QFileDialog.getOpenFileName(self, "Import kresby", "", "Quincy PMD (*.pmd *.PMD)")
                if filename:
                    try:
                        apply(read_pmd(filename))
                    except _PACKAGE_ERRORS as exc:
                        self.status.setText(f"Kresbu sa nepodarilo importovať. {exc}")

            row = QHBoxLayout()
            if drawing is None:
                description = "Bez kresby"
            else:
                segments = (drawing,) if isinstance(drawing, PmdSegment) else drawing.segments
                description = f"{len(segments)} ťahov, {sum(len(segment.points) for segment in segments)} bodov"
            row.addWidget(QLabel(description))
            replace_button = QPushButton("Importovať PMD…", objectName="replaceProjectDrawing")
            replace_button.clicked.connect(import_pmd)
            row.addWidget(replace_button)
            if drawing is not None and on_edit_drawing is not None:
                edit_button = QPushButton("Upraviť kresbu…", objectName="editProjectDrawing")
                edit_button.clicked.connect(lambda: on_edit_drawing(drawing, apply))
                row.addWidget(edit_button)
            self.details.addRow("Kresba", row)

        def _entity(self, folder, location):
            kind, index, child = location
            project = self.projects[folder]
            if kind == "project":
                return project
            lesson = project.lesson_specs[index]
            return lesson if kind == "lesson" else getattr(lesson, kind)[child]

        def _edit(self, folder, location, **fields):
            kind, index, child = location
            project = self.projects[folder]
            current = self._entity(folder, location)
            result = replace(current, **fields)
            if result == current:
                return
            if kind == "project":
                project = result
            else:
                lesson = project.lesson_specs[index]
                if kind != "lesson":
                    result = replace(lesson, **{kind: _replaced(getattr(lesson, kind), child, result)})
                project = replace(project, lesson_specs=_replaced(project.lesson_specs, index, result))
            self.projects[folder] = project
            if "title_sk" in fields:
                with QSignalBlocker(self.cards):
                    self.cards.setItemText(self.cards.findData(folder), self._card_label(folder))
            self.status.setText(
                "Neuložené zmeny. Simulátor prehrá uloženú verziu." if self._dirty() else "Všetky zmeny sú uložené."
            )

        def _simulate(self):
            folder = self.cards.currentData()
            if self.document is not None and folder and on_simulate is not None:
                on_simulate(self.document.package.path, folder)

    return ProjectEditor()


def _replaced(values, index, value):
    return (*values[:index], value, *values[index + 1:])
