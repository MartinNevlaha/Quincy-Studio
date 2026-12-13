import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6", reason="PySide6 is an optional [gui] extra")

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLabel, QPushButton, QSpinBox, QWidget


@pytest.fixture
def parent():
    app = QApplication.instance() or QApplication([])
    window = QWidget()
    yield window
    for dialog in window.findChildren(QDialog):
        dialog.close()
    app.processEvents()
    window.close()


@pytest.fixture
def document_path(tmp_path):
    path = tmp_path / "pracovný list.pdf"
    writer = QPdfWriter(str(path))
    painter = QPainter(writer)
    painter.drawText(100, 100, "First page")
    assert writer.newPage()
    painter.drawText(100, 100, "Second page")
    painter.end()
    return path


@pytest.mark.parametrize("embedded", [False, True])
def test_preview_navigates_multipage_pdf(parent, document_path, embedded):
    pdf_widgets = pytest.importorskip("PySide6.QtPdfWidgets")
    from quincy_studio.gui.pdf_preview import show_pdf_preview

    source = document_path.read_bytes() if embedded else document_path
    show_pdf_preview(parent, source, "Pracovný list")
    QApplication.processEvents()

    dialog = parent.findChild(QDialog)
    assert dialog.isVisible()
    assert not dialog.isModal()
    assert dialog.windowTitle() == "Pracovný list"
    view = dialog.findChild(pdf_widgets.QPdfView)
    assert view.document().pageCount() == 2
    assert view.zoomMode() == view.ZoomMode.FitInView
    assert (dialog.findChild(QPushButton, "pdfOpenExternal") is None) == embedded

    dialog.findChild(QComboBox).setCurrentIndex(1)
    assert view.zoomMode() == view.ZoomMode.FitToWidth
    page = dialog.findChild(QSpinBox)
    page.setValue(2)
    assert view.pageNavigator().currentPage() == 1
    assert view.document().getAllText(1).text().strip() == "Second page"


def test_preview_uses_external_viewer_when_qt_pdf_is_unavailable(parent, document_path, monkeypatch):
    from quincy_studio.gui.pdf_preview import show_pdf_preview

    opened_urls = []
    monkeypatch.setitem(sys.modules, "PySide6.QtPdfWidgets", None)
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened_urls.append(url) or True)
    show_pdf_preview(parent, document_path, "Pracovný list")

    dialog = parent.findChild(QDialog)
    assert dialog.isVisible()
    assert dialog.findChild(QLabel).text()
    assert not opened_urls
    dialog.findChild(QPushButton, "pdfOpenExternal").click()
    assert opened_urls == [QUrl.fromLocalFile(str(document_path))]


def test_preview_shows_error_for_invalid_embedded_pdf(parent):
    pytest.importorskip("PySide6.QtPdf")
    pytest.importorskip("PySide6.QtPdfWidgets")
    from quincy_studio.gui.pdf_preview import show_pdf_preview

    show_pdf_preview(parent, b"broken pdf", "Omaľovánky")

    dialog = parent.findChild(QDialog)
    assert dialog.isVisible()
    assert "nepodarilo načítať" in dialog.findChild(QLabel).text()
