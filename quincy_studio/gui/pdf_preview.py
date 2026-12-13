"""Native preview for worksheets and coloring pages."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget


def show_pdf_preview(parent: QWidget, source: Path | bytes, title: str) -> None:
    """Show a local or embedded PDF in a nonmodal window."""
    from PySide6.QtCore import Qt, QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

    dialog = QDialog(parent)
    dialog.setObjectName("pdfPreview")
    dialog.setWindowTitle(title)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    layout = QVBoxLayout(dialog)
    toolbar = QHBoxLayout()
    layout.addLayout(toolbar)
    error = _add_document(dialog, layout, toolbar, source)

    status = QLabel(error or "")
    status.setWordWrap(True)
    status.setVisible(bool(error))
    layout.addWidget(status)

    toolbar.addStretch()
    if isinstance(source, Path):
        open_external = QPushButton("Otvoriť v prehliadači PDF")
        open_external.setObjectName("pdfOpenExternal")
        open_external.setAutoDefault(False)

        def open_in_viewer():
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(source.absolute()))):
                message = "PDF sa nepodarilo otvoriť v predvolenom prehliadači."
                status.setText(f"{error}\n{message}" if error else message)
                status.show()

        open_external.clicked.connect(open_in_viewer)
        toolbar.addWidget(open_external)

    close = QPushButton("Zavrieť")
    close.setAutoDefault(False)
    close.clicked.connect(dialog.close)
    toolbar.addWidget(close)
    if error:
        dialog.setMinimumWidth(420)
    else:
        dialog.resize(800, 760)
    dialog.show()


def _add_document(dialog, layout, toolbar, source: Path | bytes) -> str | None:
    from PySide6.QtCore import QBuffer, QIODevice, QPointF, QSignalBlocker
    from PySide6.QtWidgets import QComboBox, QLabel, QSpinBox

    try:
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView
    except ImportError:
        return "Náhľad PDF v tejto inštalácii nie je dostupný."

    # The document must outlive the view, which listens for its status changes.
    view = QPdfView(dialog)
    document = QPdfDocument(dialog)
    if isinstance(source, Path):
        document.load(str(source))
    else:
        buffer = QBuffer(document)
        buffer.setData(source)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        document.load(buffer)

    if document.status() != QPdfDocument.Status.Ready or not document.pageCount():
        view.hide()
        view.deleteLater()
        document.deleteLater()
        return "PDF sa nepodarilo načítať."

    view.setDocument(document)
    view.setPageMode(QPdfView.PageMode.MultiPage)
    view.setZoomMode(QPdfView.ZoomMode.FitInView)
    layout.addWidget(view, 1)

    page = QSpinBox()
    page.setRange(1, document.pageCount())
    page.setSuffix(f" / {document.pageCount()}")
    page.setAccessibleName("Strana")
    label = QLabel("Strana")
    label.setBuddy(page)
    toolbar.addWidget(label)
    toolbar.addWidget(page)

    navigator = view.pageNavigator()
    page.valueChanged.connect(lambda value: navigator.jump(value - 1, QPointF()))

    def update_page(index: int):
        with QSignalBlocker(page):
            page.setValue(index + 1)

    navigator.currentPageChanged.connect(update_page)

    zoom = QComboBox()
    zoom.setAccessibleName("Priblíženie")
    zooms = [
        ("Celá strana", QPdfView.ZoomMode.FitInView, None),
        ("Na šírku", QPdfView.ZoomMode.FitToWidth, None),
        ("100 %", QPdfView.ZoomMode.Custom, 1.0),
        ("150 %", QPdfView.ZoomMode.Custom, 1.5),
        ("200 %", QPdfView.ZoomMode.Custom, 2.0),
    ]
    zoom.addItems([label for label, _, _ in zooms])

    def change_zoom(index: int):
        _, mode, factor = zooms[index]
        view.setZoomMode(mode)
        if factor is not None:
            view.setZoomFactor(factor)

    zoom.currentIndexChanged.connect(change_zoom)
    toolbar.addWidget(zoom)
    return None
