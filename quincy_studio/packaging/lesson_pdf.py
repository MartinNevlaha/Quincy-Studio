"""Printable A4 worksheets, answer cards and vector coloring pages."""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from quincy_formats.kinematics import angles_to_coord
from quincy_studio.authoring.spelling import letter_cards
from quincy_studio.qr.payload import format_payload
from quincy_studio.qr.render import qr_matrix

if TYPE_CHECKING:
    from quincy_studio.authoring.lesson import GeneratedLesson

_FONT = "QuincySans"
_MARGIN = 48


@cache
def _register_font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    system_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for path in (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                 Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
                 Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"), system_fonts / "arial.ttf"):
        if path.is_file():
            pdfmetrics.registerFont(TTFont(_FONT, str(path)))
            return
    raise OSError("A TrueType font with Slovak letters is required (DejaVu Sans, Liberation Sans, Noto Sans or Arial).")


def _paragraph(canvas, text, x, y, width, size=13):
    from reportlab.lib.utils import simpleSplit

    canvas.setFont(_FONT, size)
    for line in simpleSplit(text, _FONT, size, width):
        canvas.drawString(x, y, line)
        y -= size * 1.45
    return y


def _header(canvas, title, caption, *, width, height):
    canvas.setFillColorRGB(0.13, 0.30, 0.35)
    y = _paragraph(canvas, caption, _MARGIN, height - 46, width - 2 * _MARGIN, 11)
    y = _paragraph(canvas, title, _MARGIN, y - 16, width - 2 * _MARGIN, 24)
    canvas.setStrokeColorRGB(0.54, 0.65, 0.66)
    canvas.line(_MARGIN, y - 5, width - _MARGIN, y - 5)
    canvas.setFillColorRGB(0.12, 0.17, 0.19)
    return y - 34


def _qr(canvas, raw, label, x, top, size=76):
    matrix = qr_matrix(raw)
    module = size / len(matrix)
    canvas.setFillColorRGB(0, 0, 0)
    squares = canvas.beginPath()
    for row, bits in enumerate(matrix):
        for column, bit in enumerate(bits):
            if bit:
                squares.rect(x + column * module, top - (row + 1) * module, module, module)
    canvas.drawPath(squares, fill=1, stroke=0)
    canvas.setFont(_FONT, 10)
    canvas.drawCentredString(x + size / 2, top - size - 13, label)
    canvas.drawCentredString(x + size / 2, top - size - 29, raw)


def _draw(canvas, drawing, left, bottom, width, height):
    paths = [[angles_to_coord(p.left_angle_deg, p.right_angle_deg) for p in segment.points]
             for segment in drawing.segments if segment.points]
    xs, ys = zip(*(point for path in paths for point in path))
    min_x, min_y = min(xs), min(ys)
    span_x, span_y = max(xs) - min_x, max(ys) - min_y
    scale = min(width / max(span_x, 0.1), height / max(span_y, 0.1))
    x_offset = left + (width - span_x * scale) / 2
    y_offset = bottom + (height + span_y * scale) / 2
    canvas.setStrokeColorRGB(0.07, 0.09, 0.1)
    canvas.setFillColorRGB(0.07, 0.09, 0.1)
    canvas.setLineWidth(2)
    canvas.setLineCap(1)
    canvas.setLineJoin(1)
    for path in paths:
        coords = [(x_offset + (x - min_x) * scale, y_offset - (y - min_y) * scale) for x, y in path]
        if len(coords) == 1:
            canvas.circle(*coords[0], 1, stroke=0, fill=1)
            continue
        outline = canvas.beginPath()
        outline.moveTo(*coords[0])
        for point in coords[1:]:
            outline.lineTo(*point)
        canvas.drawPath(outline)


def write_lesson_pdfs(lesson: GeneratedLesson, worksheet: Path, coloring: Path) -> None:
    """Write a worksheet with printable QR cards and one coloring page per motif."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen.canvas import Canvas

    _register_font()
    width, height = A4
    usable = width - 2 * _MARGIN
    title = lesson.project.title_sk
    work = Canvas(str(worksheet), pagesize=A4)
    work.setTitle(f"Pracovný list - {title}")
    book = Canvas(str(coloring), pagesize=A4)
    book.setTitle(f"Omaľovánky - {title}")
    for index, activity in enumerate(lesson.activities, 1):
        y = _header(work, title, f"Pracovný list  /  {index} z {len(lesson.activities)}", width=width, height=height)
        y = _paragraph(work, activity.title.capitalize(), _MARGIN, y, usable, 20)
        y = _paragraph(work, activity.question, _MARGIN, y - 8, usable)
        y = _paragraph(work, activity.exercise, _MARGIN, y - 15, usable)
        work.setStrokeColorRGB(0.63, 0.69, 0.69)
        work.roundRect(_MARGIN, 100, usable, y - 128, 10)
        _paragraph(work, "Moja kresba", _MARGIN + 15, y - 48, usable - 30, 10)
        work.showPage()

        y = _header(book, activity.title.capitalize(), f"Omaľovánky  /  {title}", width=width, height=height)
        _draw(book, activity.drawing, _MARGIN + 15, 105, usable - 30, y - 148)
        book.showPage()

    y = _header(work, "Kvíz a kartičky", title, width=width, height=height)
    y = _paragraph(work, lesson.final_question, _MARGIN, y, usable)
    y = _paragraph(work, f"Vek {lesson.age} rokov  /  približne {lesson.minutes} minút", _MARGIN, y - 12, usable, 11)
    y -= 36
    _qr(work, format_payload("A", lesson.project.card_folder).raw, "Spusti lekciu", _MARGIN, y)
    for i, activity in enumerate(lesson.activities):
        row, column = divmod(i + 1, 3)
        _qr(work, format_payload("A", activity.card.card_folder).raw, activity.title,
            _MARGIN + column * (usable / 3), y - row * 116)
    y -= 255
    work.setFillColorRGB(0.13, 0.30, 0.35)
    y = _paragraph(work, "Odpovede na otázky", _MARGIN, y, usable, 15) - 13
    for i, activity in enumerate(lesson.activities):
        row, column = divmod(i, 3)
        _qr(work, format_payload("B", activity.answer).raw, activity.title,
            _MARGIN + column * (usable / 3), y - row * 116)
    work.showPage()
    letters = letter_cards(activity.title for activity in lesson.activities)
    for start in range(0, len(letters), 20):
        y = _header(work, title, "Hláskovanie", width=width, height=height)
        y = _paragraph(work, "Spusti kartičku obrázka. Po kreslení prikladaj písmená v poradí. "
                       "Rovnakú kartičku môžeš použiť viackrát.", _MARGIN, y, usable) - 18
        for i, (token, label) in enumerate(letters[start:start + 20]):
            row, column = divmod(i, 4)
            _qr(work, format_payload("B", token).raw, label, _MARGIN + column * usable / 4, y - row * 121)
        work.showPage()
    work.save()
    book.save()
