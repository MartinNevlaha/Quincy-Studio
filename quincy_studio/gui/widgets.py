"""Slovak Qt Widgets building blocks, including voice/lesson editors.

PySide6 imports stay lazy; drawing geometry is HARDWARE_VALIDATION_PENDING.
"""
from __future__ import annotations

from quincy_formats import PmdDrawing
from quincy_formats.kinematics import angles_to_coord
from .drawing_editor import build_drawing_editor
from .lesson_editor import add_approved_clip_step, build_lesson, build_lesson_editor, build_quiz_item, format_quiz_step
from .voice_editor import build_voice_editor

HVP_NOTE = (
    "Geometria výpočtu uhlov (coordcalc.py) je odhad. "
    "HARDWARE_VALIDATION_PENDING: overte kreslenie na fyzickom robote."
)
OFFLINE_NOTE = "LEN OFFLINE — lokálne modely"
PX_PER_CM = 24.0
ORIGIN_X_PX = 360.0
MOTOR_SPACE_CM = 2.5

def _label(text: str):
    from PySide6.QtWidgets import QLabel

    label = QLabel(text)
    label.setWordWrap(True)
    return label

def _pen(color: str):
    from PySide6.QtGui import QColor, QPen

    return QPen(QColor(color))

def render_drawing(scene, drawing: PmdDrawing) -> int:
    """Render each motor-angle point as an arm-position dot on a cm grid."""
    from PySide6.QtGui import QBrush, QColor

    scene.clear()
    count = 0
    for segment in drawing.segments:
        for point in segment.points:
            x_cm, y_cm = angles_to_coord(point.left_angle_deg, point.right_angle_deg)
            px, py = ORIGIN_X_PX + x_cm * PX_PER_CM, y_cm * PX_PER_CM
            scene.addEllipse(px - 4, py - 4, 8, 8, _pen("#D9483B"), QBrush(QColor("#D9483B")))
            count += 1
    return count

def render_simulation(scene, drawing: PmdDrawing, *, step: int = 0) -> int:
    """Render the two-link arm reaching the pen position for the given step."""
    from PySide6.QtGui import QPainterPath

    points = [point for segment in drawing.segments for point in segment.points]
    if not points:
        return 0
    index = max(0, min(step, len(points) - 1))
    point = points[index]
    x_cm, y_cm = angles_to_coord(point.left_angle_deg, point.right_angle_deg)
    pen_x, pen_y = ORIGIN_X_PX + x_cm * PX_PER_CM, y_cm * PX_PER_CM + 60
    left_x = ORIGIN_X_PX - MOTOR_SPACE_CM / 2 * PX_PER_CM; right_x = 2 * ORIGIN_X_PX - left_x
    motor_y = 60.0
    scene.clear()
    ink = QPainterPath()
    remaining = index + 1
    for segment in drawing.segments:
        for offset, marker in enumerate(segment.points[:remaining]):
            x, y = angles_to_coord(marker.left_angle_deg, marker.right_angle_deg)
            screen = (ORIGIN_X_PX + x * PX_PER_CM, y * PX_PER_CM + 60)
            if offset == 0:
                ink.moveTo(*screen)
            else:
                ink.lineTo(*screen)
        remaining -= len(segment.points)
        if remaining <= 0:
            break
    scene.addPath(ink, _pen("#17242d"))
    scene.addLine(left_x, motor_y, pen_x, pen_y, _pen("#2F5D8C"))
    scene.addLine(right_x, motor_y, pen_x, pen_y, _pen("#2F5D8C"))
    scene.addEllipse(pen_x - 5, pen_y - 5, 10, 10, _pen("#D9483B"))
    readout = f"L {point.left_angle_deg:.1f}°   R {point.right_angle_deg:.1f}°   [{index + 1}/{len(points)}]"
    scene.addText(readout).setPos(12, 4)
    return index + 1

def build_sd_dashboard():
    from .sd_dashboard import build_sd_dashboard as build

    return build()

def build_simulator():
    """Arm-movement simulator viewport with playback controls."""
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtGui import QPainter
    from PySide6.QtWidgets import QGraphicsScene, QGraphicsView, QHBoxLayout, QPushButton, QSlider, QVBoxLayout, QWidget

    class Simulator(QWidget):
        def __init__(self):
            super().__init__()
            self.setObjectName("simulator")
            self.drawing = None
            layout = QVBoxLayout(self)
            self.scene = QGraphicsScene(0, 0, 740, 590, self)
            view = QGraphicsView(self.scene)
            view.setObjectName("simulatorView")
            view.setAccessibleName("Simulácia pohybu ramien")
            view.setRenderHint(QPainter.RenderHint.Antialiasing)
            layout.addWidget(view, 1)
            self.position = QSlider(Qt.Orientation.Horizontal)
            self.position.setObjectName("simulationStep")
            self.position.setAccessibleName("Krok simulácie")
            self.position.valueChanged.connect(self.render)
            layout.addWidget(self.position)
            self.timer = QTimer(self, interval=45)
            self.timer.timeout.connect(self.advance)
            row = QHBoxLayout()
            self.buttons = []
            for label, slot in (("Prehrať", self.play), ("Pozastaviť", self.timer.stop),
                                ("Od začiatku", self.restart), ("Ďalší krok", self.advance)):
                button = QPushButton(label)
                button.clicked.connect(slot)
                row.addWidget(button)
                self.buttons.append(button)
            layout.addLayout(row)
            layout.addWidget(_label(HVP_NOTE))
            self.set_drawing(None)

        def set_drawing(self, drawing):
            self.timer.stop()
            self.drawing = drawing
            count = sum(len(segment.points) for segment in drawing.segments) if drawing else 0
            self.position.setRange(0, max(0, count - 1))
            self.position.setValue(0)
            self.position.setEnabled(count > 0)
            for button in self.buttons:
                button.setEnabled(count > 0)
            if count:
                self.render(0)
            else:
                self.scene.clear()
                self.scene.addText("Otvorte kresbu v editore a spustite simuláciu.").setPos(12, 4)

        def render(self, step):
            if self.drawing is not None:
                render_simulation(self.scene, self.drawing, step=step)

        def advance(self):
            if self.position.value() >= self.position.maximum():
                self.timer.stop()
                return
            self.position.setValue(self.position.value() + 1)

        def restart(self):
            self.timer.stop()
            self.position.setValue(0)

        def play(self):
            if self.position.value() >= self.position.maximum():
                self.position.setValue(0)
            self.timer.start()

    return Simulator()

def build_validation_report():
    from .sd_dashboard import build_validation_report as build

    return build()
