"""Desktop tools for importing, correcting and previewing robot strokes."""

from __future__ import annotations

from pathlib import Path

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment, QuincyError
from quincy_formats.kinematics import coord_to_angles_lut
from quincy_formats.pmd import serialize_pmd, write_pmd
from quincy_studio.ai.dataset import decode_pmd_to_strokes
from quincy_studio.ai.photo_vision import PHOTO_MODEL_NAME, OnnxPhotoClassifier
from quincy_studio.authoring.knowledge import quickdraw_categories
from quincy_studio.engine import OnnxDrawingClassifier, recognize_drawing
from quincy_studio.gui.sd_volumes import require_local_export
from quincy_studio.importers.vectorize import compile_robot_drawing, import_robot_drawing

def build_drawing_editor(*, on_simulate=None, vision_path: Path | None = None):
    from PySide6.QtCore import QSignalBlocker, Qt
    from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import (
        QComboBox, QFileDialog, QGraphicsScene, QGraphicsView, QHeaderView, QHBoxLayout,
        QLabel, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
    )

    widget = QWidget()
    widget.setObjectName("drawingEditor")
    layout = QVBoxLayout(widget)
    layout.addWidget(QLabel("Editor kresieb"))
    sources = QHBoxLayout()
    mode = QComboBox()
    mode.addItem("Kresba na papieri", False)
    mode.addItem("Obrys predmetu na fotografii", True)
    mode.setAccessibleName("Spôsob spracovania obrázka")
    contrast = QSpinBox()
    contrast.setRange(1, 255)
    contrast.setValue(24)
    contrast.setAccessibleName("Minimálny kontrast čiary")
    import_button = QPushButton("Importovať obrázok…")
    import_button.setObjectName("importDrawing")
    sources.addWidget(import_button)
    sources.addWidget(mode)
    sources.addWidget(QLabel("Kontrast"))
    sources.addWidget(contrast)
    recognize_photo = QPushButton("Rozpoznať fotku…", objectName="recognizePhoto")
    photo_path = vision_path.with_name(PHOTO_MODEL_NAME) if vision_path is not None else None
    photo_available = photo_path is not None and photo_path.is_file()
    recognize_photo.setVisible(photo_available)
    sources.addWidget(recognize_photo)
    layout.addLayout(sources)

    body = QHBoxLayout()
    scene = QGraphicsScene(widget)
    scene.setObjectName("drawingScene")
    view = QGraphicsView(scene)
    view.setObjectName("drawingView")
    view.setAccessibleName("Náhľad kresby")
    view.setRenderHint(QPainter.RenderHint.Antialiasing)
    view.setMinimumHeight(260)
    body.addWidget(view, 2)
    edit = QVBoxLayout()
    strokes = QComboBox()
    strokes.setAccessibleName("Vybraný ťah")
    edit.addWidget(strokes)
    points = QTableWidget(0, 2)
    points.setObjectName("drawingPoints")
    points.setHorizontalHeaderLabels(["X (cm)", "Y (cm)"])
    points.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    edit.addWidget(points, 1)
    remove = QPushButton("Odstrániť ťah")
    edit.addWidget(remove)
    body.addLayout(edit, 1)
    layout.addLayout(body, 1)

    actions = QHBoxLayout()
    simulate = QPushButton("Zobraziť v simulátore")
    simulate.setObjectName("simulateDrawing")
    save = QPushButton("Uložiť PMD…")
    save.setObjectName("saveDrawing")
    apply_project = QPushButton("Použiť v projekte")
    apply_project.setObjectName("applyProjectDrawing")
    leave_project = QPushButton("Zrušiť úpravu projektu")
    apply_project.hide()
    leave_project.hide()
    recognition = QPushButton("Rozpoznať motív")
    recognition.setObjectName("recognizeDrawing")
    vision_available = vision_path is not None and vision_path.is_file()
    recognition.setVisible(vision_available or photo_available)
    actions.addWidget(recognition)
    actions.addWidget(simulate)
    actions.addWidget(save)
    actions.addWidget(apply_project)
    actions.addWidget(leave_project)
    layout.addLayout(actions)
    status = QLabel()
    status.setObjectName("drawingStatus")
    status.setWordWrap(True)
    status.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(status)
    paths = []
    classifier = None
    photo_classifier = None
    source_photo = None
    project_edit = None

    def redraw():
        scene.clear()
        selected = strokes.currentIndex()
        for index, path in enumerate(paths):
            pen = QPen(QColor("#136d98" if index == selected else "#48586a"), 1.8)
            pen.setCosmetic(True)
            x, y = path[0]
            if len(path) == 1:
                scene.addEllipse(x - 0.035, y - 0.035, 0.07, 0.07, pen)
                continue
            line = QPainterPath()
            line.moveTo(x, y)
            for x, y in path[1:]:
                line.lineTo(x, y)
            scene.addPath(line, pen)
        if paths:
            scene.setSceneRect(scene.itemsBoundingRect().adjusted(-0.4, -0.4, 0.4, 0.4))
            view.fitInView(scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def show_points(index):
        with QSignalBlocker(points):
            path = paths[index] if index >= 0 else []
            points.setRowCount(len(path))
            for row, point in enumerate(path):
                for column, coordinate in enumerate(point):
                    points.setItem(row, column, QTableWidgetItem(f"{coordinate:.3f}"))
        redraw()

    def refresh(selected=0):
        with QSignalBlocker(strokes):
            strokes.clear()
            for index, path in enumerate(paths, 1):
                strokes.addItem(f"Ťah {index} · {len(path)} bodov")
            strokes.setCurrentIndex(min(selected, len(paths) - 1))
        show_points(strokes.currentIndex())
        for action in (remove, simulate, save):
            action.setEnabled(bool(paths))
        apply_project.setEnabled(bool(paths))
        recognition.setEnabled(bool(paths) and (vision_available or photo_available and source_photo is not None))
        status.setText(f"{len(paths)} ťahov, {sum(map(len, paths))} bodov" if paths else "Vyberte obrázok na import.")

    def point_changed(row, column):
        nonlocal source_photo
        index = strokes.currentIndex()
        path = paths[index]
        point = list(path[row])
        try:
            new_value = float(points.item(row, column).text().replace(",", "."))
            if not -30 <= new_value <= 30:
                raise ValueError
        except ValueError:
            show_points(index)
            status.setText("Zadajte číslo v rozsahu −30 až 30 cm.")
            return
        point[column] = new_value
        path[row] = tuple(point)
        source_photo = None
        recognition.setEnabled(vision_available)
        redraw()

    def choose_image():
        nonlocal source_photo
        filename, _ = QFileDialog.getOpenFileName(widget, "Import kresby", "", "Obrázky (*.svg *.png *.jpg *.jpeg)")
        if not filename:
            return
        subject_outline = mode.currentData()
        try:
            new_paths = import_robot_drawing(filename, subject_outline=subject_outline, contrast=contrast.value())
        except (ValueError, OSError, ImportError) as exc:
            status.setText(f"Obrázok sa nepodarilo spracovať. {exc}")
            return
        paths[:] = new_paths
        is_paper_image = not subject_outline and Path(filename).suffix.casefold() != ".svg"
        source_photo = Path(filename) if is_paper_image else None
        refresh()

    def delete_stroke():
        nonlocal source_photo
        index = strokes.currentIndex()
        paths.pop(index)
        source_photo = None
        refresh(index)

    def recognize(photo=None):
        nonlocal classifier, photo_classifier
        try:
            if photo_available and (photo is not None or source_photo is not None):
                if photo_classifier is None:
                    photo_classifier = OnnxPhotoClassifier(photo_path)
                result = photo_classifier.recognize(photo if photo is not None else source_photo)
            else:
                if classifier is None:
                    classifier = OnnxDrawingClassifier(vision_path)
                result = recognize_drawing(classifier, paths)
        except (ValueError, ImportError, OSError) as exc:
            status.setText(f"Rozpoznávanie sa nepodarilo. {exc}")
            return
        if result.label is None:
            status.setText(f"Motív sa nepodarilo určiť (neistota {result.uncertainty * 100:.0f} %).")
        else:
            label = next((category.name_sk for category in quickdraw_categories() if category.key == result.label), result.label)
            status.setText(f"Odhad motívu: {label} (istota {result.confidence * 100:.0f} %).")

    def choose_photo():
        filename, _ = QFileDialog.getOpenFileName(widget, "Rozpoznať fotografiu kresby", "",
                                                 "Fotografie (*.png *.jpg *.jpeg *.webp)")
        if filename:
            recognize(Path(filename))

    def export(*, preview):
        try:
            drawing = project_drawing() if project_edit is not None else compile_robot_drawing(paths)
            if isinstance(drawing, PmdSegment):
                drawing = PmdDrawing(None, (drawing,))
            if preview:
                if on_simulate is not None:
                    on_simulate(drawing)
                status.setText("Kresba je pripravená v simulátore.")
                return
            filename, _ = QFileDialog.getSaveFileName(widget, "Uložiť kresbu", "kresba.pmd", "Quincy PMD (*.pmd)")
            if filename:
                target = Path(filename)
                require_local_export(target)
                if not target.suffix:
                    target = target.with_suffix(".pmd")
                    with target.open("xb") as handle:
                        handle.write(serialize_pmd(drawing))
                elif target.suffix.lower() == ".pmd":
                    write_pmd(target, drawing)
                else:
                    raise ValueError("Názov súboru musí mať príponu .pmd.")
                status.setText(f"Kresba uložená do {target}.")
        except (ValueError, OSError, QuincyError) as exc:
            status.setText(f"Kresba neprešla kontrolou. {exc}")

    def finish_project_edit():
        nonlocal project_edit
        project_edit = None
        apply_project.hide()
        leave_project.hide()

    def load_project_drawing(drawing, callback):
        nonlocal project_edit, source_photo
        pmd = PmdDrawing(None, (drawing,)) if isinstance(drawing, PmdSegment) else drawing
        try:
            imported_paths = decode_pmd_to_strokes(pmd)
        except ArithmeticError as exc:
            status.setText(f"Kresba obsahuje uhly, ktoré sa nedajú zobraziť. {exc}")
            return
        paths[:] = imported_paths
        source_photo = None
        originals = {
            id(path): (path, tuple(path), segment)
            for path, segment in zip(paths, (line for line in pmd.segments if line.points), strict=True)
        }
        project_edit = (drawing, originals, callback)
        apply_project.show()
        leave_project.show()
        refresh()

    def drawing_changed(originals):
        return len(paths) != len(originals) or any(
            id(path) not in originals or tuple(path) != originals[id(path)][1] for path in paths
        )

    def project_drawing():
        original, originals, _ = project_edit
        if not drawing_changed(originals):
            return original
        if not paths:
            raise ValueError("Kresba musí obsahovať aspoň jeden ťah.")
        segments = []
        for path in paths:
            _, coords, segment = originals.get(id(path), (None, (), None))
            if segment is not None and tuple(path) == coords:
                segments.append(segment)
                continue
            motors = tuple(
                segment.points[index] if index < len(coords) and point == coords[index]
                else PmdPoint(*coord_to_angles_lut(*point, closest=True))
                for index, point in enumerate(path)
            )
            segments.append(PmdSegment(motors))
        return PmdDrawing(None, tuple(segments))

    def has_project_drawing_changes():
        return project_edit is not None and drawing_changed(project_edit[1])

    def confirm_discard_project_drawing():
        if not has_project_drawing_changes():
            return True
        return QMessageBox.question(
            widget, "Neuložená kresba", "Zahodiť úpravy kresby, ktoré ešte nie sú prenesené do projektu?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def apply_to_project():
        if project_edit is None:
            return
        _, _, callback = project_edit
        try:
            if callback(project_drawing()) is False:
                status.setText("Úprava už nepatrí k otvorenému projektu.")
                return
        except (ValueError, OSError, QuincyError) as exc:
            status.setText(f"Kresbu sa nepodarilo použiť v projekte. {exc}")
            return
        finish_project_edit()
        status.setText("Kresba bola prenesená do projektu.")

    mode.currentIndexChanged.connect(lambda: contrast.setEnabled(not mode.currentData()))
    strokes.currentIndexChanged.connect(show_points)
    points.cellChanged.connect(point_changed)
    import_button.clicked.connect(choose_image)
    remove.clicked.connect(delete_stroke)
    recognition.clicked.connect(lambda: recognize())
    recognize_photo.clicked.connect(choose_photo)
    simulate.clicked.connect(lambda: export(preview=True))
    save.clicked.connect(lambda: export(preview=False))
    apply_project.clicked.connect(apply_to_project)
    leave_project.clicked.connect(finish_project_edit)
    widget.load_project_drawing = load_project_drawing
    widget.has_project_drawing_changes = has_project_drawing_changes
    widget.confirm_discard_project_drawing = confirm_discard_project_drawing
    widget.finish_project_edit = finish_project_edit
    refresh()
    return widget
