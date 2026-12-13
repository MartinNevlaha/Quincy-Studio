"""Build an IAS scenario by arranging editable blocks in order."""

from __future__ import annotations

from pathlib import Path

from quincy_formats.errors import QuincyError
from quincy_studio.audio.piper import PiperSynthesizer
from quincy_studio.authoring.scenario import Ask, Draw, End, Narrate, Repeat, compile_scenario, export_scenario, preview_scenario
from quincy_studio.gui.authoring_jobs import bind_authoring_job
from quincy_studio.gui.sd_volumes import require_local_export
from quincy_studio.importers.vectorize import compile_robot_drawing, import_robot_drawing


def _block_label(block):
    if isinstance(block, Narrate):
        return f"Hlas · {block.text}"
    if isinstance(block, Draw):
        return f"Kresba · {len(block.strokes)} ťahov"
    if isinstance(block, Ask):
        return f"Otázka · {block.question}"
    if isinstance(block, Repeat):
        return f"Opakovať {block.count}× · " + " / ".join(_block_label(item) for item in block.blocks)
    return "Koniec"


def build_scenario_editor(*, on_export=None):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QAbstractItemView, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog,
        QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
    )

    widget = QWidget()
    widget.setObjectName("scenarioEditor")
    layout = QVBoxLayout(widget)
    header = QFormLayout()
    title = QLineEdit()
    title.setObjectName("scenarioTitle")
    folder = QLineEdit("scen001")
    folder.setMaxLength(7)
    header.addRow("Názov karty", title)
    header.addRow("ID karty", folder)
    layout.addLayout(header)
    row = QHBoxLayout()
    kind = QComboBox()
    kind.setAccessibleName("Typ bloku")
    for text, value in (("Prehrať hlas", Narrate), ("Nakresliť obrázok", Draw),
                        ("Položiť otázku a čakať na kartu", Ask), ("Opakovať vybrané bloky", Repeat),
                        ("Ukončiť scenár", End)):
        kind.addItem(text, value)
    row.addWidget(kind, 1)
    add = QPushButton("Pridať blok")
    add.setObjectName("addScenarioBlock")
    row.addWidget(add)
    edit = QPushButton("Upraviť")
    row.addWidget(edit)
    unwrap = QPushButton("Rozbaliť opakovanie")
    unwrap.setObjectName("unwrapScenarioRepeat")
    unwrap.setEnabled(False)
    row.addWidget(unwrap)
    remove = QPushButton("Odstrániť")
    row.addWidget(remove)
    layout.addLayout(row)

    blocks = QListWidget()
    blocks.setAccessibleName("Poradie blokov scenára")
    blocks.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    blocks.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
    layout.addWidget(blocks, 2)
    preview = QPlainTextEdit()
    preview.setObjectName("scenarioIas")
    preview.setAccessibleName("Náhľad súboru IAS")
    preview.setReadOnly(True)
    layout.addWidget(preview, 1)
    actions = QHBoxLayout()
    preview_button = QPushButton("Zobraziť IAS")
    preview_button.setObjectName("previewScenario")
    save_button = QPushButton("Uložiť IAS…")
    save_button.setObjectName("saveScenarioIas")
    package_button = QPushButton("Uložiť kartu .quincy…")
    for button in (preview_button, save_button, package_button):
        actions.addWidget(button)
    layout.addLayout(actions)
    status = QLabel()
    status.setTextFormat(Qt.TextFormat.PlainText)
    status.setWordWrap(True)
    layout.addWidget(status)
    role = Qt.ItemDataRole.UserRole

    def success(completed):
        path, title = completed
        if on_export is not None:
            on_export(widget, path, title=title)
        return f"Karta bola uložená do {path}."

    job = bind_authoring_job(widget, package_button, status, success=success)

    def new_value(block_type, old=None):
        if block_type is Narrate:
            text, accepted = QInputDialog.getText(widget, "Hlas", "Text na prečítanie", text=old.text if old else "")
            return Narrate(text) if accepted else None
        if block_type is Draw:
            filename, _ = QFileDialog.getOpenFileName(widget, "Kresba pre robota", "", "Obrázky (*.svg *.png *.jpg *.jpeg)")
            if not filename:
                return None
            drawing = import_robot_drawing(filename)
            compile_robot_drawing(drawing)
            return Draw(drawing)
        if block_type is Ask:
            prior = (old.question, old.answer, old.correct, old.wrong, old.tip) if old else ("", "a", "Správne.", "Skús znova.", "")
            fields = []
            for label, initial in zip(("Otázka", "Písmeno alebo číslica na karte", "Správna odpoveď",
                                       "Nesprávna odpoveď", "Pomôcka"), prior, strict=True):
                value, accepted = QInputDialog.getText(widget, "Otázka", label, text=initial)
                if not accepted:
                    return None
                fields.append(value)
            return Ask(*fields)
        if block_type is Repeat:
            if old:
                selected = old.blocks
            else:
                rows = sorted(blocks.row(item) for item in blocks.selectedItems())
                if not rows or rows != list(range(rows[0], rows[-1] + 1)):
                    raise ValueError("Na opakovanie vyberte súvislý úsek blokov.")
                selected = tuple(blocks.item(i).data(role) for i in rows)
            count, accepted = QInputDialog.getInt(widget, "Opakovanie", "Počet opakovaní", old.count if old else 2, 2, 10)
            return Repeat(count, selected) if accepted else None
        return End()

    def insert_or_edit(*, change=False):
        item = blocks.currentItem() if change else None
        if change and item is None:
            return
        old = item.data(role) if item else None
        block_type = type(old) if change else kind.currentData()
        try:
            block = new_value(block_type, old)
        except (ValueError, OSError, ImportError) as exc:
            status.setText(str(exc))
            return
        if block is None:
            return
        if item is None:
            item = QListWidgetItem()
            if isinstance(block, Repeat):
                rows = sorted(blocks.row(selected) for selected in blocks.selectedItems())
                for index in reversed(rows):
                    blocks.takeItem(index)
                blocks.insertItem(rows[0], item)
            else:
                blocks.addItem(item)
        item.setText(_block_label(block))
        item.setData(role, block)
        blocks.setCurrentItem(item)
        unwrap.setEnabled(isinstance(item.data(role), Repeat))
        preview.clear()

    def remove_selected():
        for index in sorted((blocks.row(item) for item in blocks.selectedItems()), reverse=True):
            blocks.takeItem(index)
        preview.clear()

    def unwrap_repeat():
        item = blocks.currentItem()
        if item is None or not isinstance(item.data(role), Repeat):
            return
        index = blocks.row(item)
        children = item.data(role).blocks
        blocks.takeItem(index)
        for offset, child in enumerate(children):
            row = QListWidgetItem(_block_label(child))
            row.setData(role, child)
            blocks.insertItem(index + offset, row)
        blocks.setCurrentRow(index)
        preview.clear()

    def compile_current():
        project = compile_scenario(title.text(), folder.text(), [blocks.item(i).data(role) for i in range(blocks.count())])
        preview.setPlainText(preview_scenario(project))
        return project

    def do_action(action):
        try:
            project = compile_current()
            if action == "preview":
                status.setText("IAS prešiel kontrolou formátu.")
                return
            if action == "ias":
                filename, _ = QFileDialog.getSaveFileName(widget, "Uložiť IAS", "01.ias", "Quincy IAS (*.ias)")
                if filename:
                    require_local_export(Path(filename))
                    Path(filename).write_text(preview_scenario(project), encoding="ascii", newline="")
                    status.setText(f"IAS bol uložený do {filename}.")
                return
            filename, _ = QFileDialog.getSaveFileName(widget, "Uložiť kartu", f"{project.card_folder}.quincy", "Quincy (*.quincy)")
            if not filename:
                return
            destination = Path(filename).absolute()
            require_local_export(destination)
            if not destination.suffix:
                destination = destination.with_suffix(".quincy")
            if destination.suffix.lower() != ".quincy":
                raise ValueError("Názov súboru musí mať príponu .quincy.")

            def create():
                path = export_scenario(project, destination, synth=PiperSynthesizer())
                return path, project.title_sk

            job(create, "Pripravujem hlasové klipy a kartu.")
        except (ValueError, OSError, QuincyError) as exc:
            preview.clear()
            status.setText(f"Skontrolujte zadanie. {exc}")

    add.clicked.connect(lambda: insert_or_edit())
    edit.clicked.connect(lambda: insert_or_edit(change=True))
    unwrap.clicked.connect(unwrap_repeat)
    blocks.currentItemChanged.connect(lambda item, _old: unwrap.setEnabled(item is not None and isinstance(item.data(role), Repeat)))
    blocks.itemDoubleClicked.connect(lambda _item: insert_or_edit(change=True))
    remove.clicked.connect(remove_selected)
    preview_button.clicked.connect(lambda: do_action("preview"))
    save_button.clicked.connect(lambda: do_action("ias"))
    package_button.clicked.connect(lambda: do_action("package"))
    return widget
