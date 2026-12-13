"""Desktop entry point for the existing word-to-card export service."""
from __future__ import annotations

from pathlib import Path
from secrets import randbits

from quincy_formats.errors import QuincyError
from quincy_studio.ai.flux_drawing import FluxDrawingModel
from quincy_studio.ai.onnx_drawing import load_drawing_model
from quincy_studio.audio.piper import PiperSynthesizer
from quincy_studio.authoring.knowledge import quickdraw_categories
from quincy_studio.authoring.nlp import match_category
from quincy_studio.authoring.quincydraw import GalleryModel
from quincy_studio.engine import export_card
from quincy_studio.gui.authoring_jobs import bind_authoring_job
from quincy_studio.gui.sd_volumes import require_local_export


def build_card_authoring(
    *,
    flux_path: Path,
    gallery_path: Path,
    drawing_model_path: Path | None = None,
    on_export=None,
):
    """Build the Slovak card form with local FLUX or its prepared gallery."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QCompleter, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
        QPushButton, QWidget,
    )

    widget = QWidget()
    widget.setObjectName("cardAuthoring")
    form = QFormLayout(widget)
    form.setVerticalSpacing(12)
    form.setContentsMargins(22, 24, 22, 20)
    heading = QLabel("Nová kartička")
    heading.setProperty("studioHeading", True)
    form.addRow(heading)
    intro = QLabel("Zadajte motív a vyberte miesto v počítači. Studio uloží kartičku s hlasom aj QR kódy na vytlačenie.")
    intro.setWordWrap(True)
    form.addRow(intro)
    word = QLineEdit()
    word.setObjectName("cardWord")
    word.setPlaceholderText("Napríklad mačka alebo jablko")
    completion = QCompleter(sorted(category.name_sk for category in quickdraw_categories()), word)
    completion.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    word.setCompleter(completion)
    form.addRow("Nakresli", word)

    def add_directory(label: str, name: str):
        field = QLineEdit()
        field.setObjectName(name)
        field.setAccessibleName(label)
        browse = QPushButton("Vybrať…")
        browse.setAccessibleName(f"Vybrať priečinok – {label}")

        def choose():
            path = QFileDialog.getExistingDirectory(widget, label, field.text())
            if path:
                field.setText(path)

        browse.clicked.connect(choose)
        row = QHBoxLayout()
        row.addWidget(field)
        row.addWidget(browse)
        form.addRow(label, row)
        return field

    destination = add_directory("Kam uložiť kartičku", "cardDestination")
    destination.setPlaceholderText("Vyberte priečinok v počítači")
    base = add_directory("Pôvodná SD karta", "cardBase")
    base.setPlaceholderText("Voliteľné, len na vytvorenie samostatného priečinka sd")
    live_flux = FluxDrawingModel.is_available(flux_path)
    local_drawing = drawing_model_path is not None and drawing_model_path.is_file()
    gallery = (gallery_path / "gallery").is_dir()
    if live_flux:
        source_text = "FLUX.2 Klein · nová kresba"
    elif local_drawing:
        source_text = "Quincy vytvorí novú kresbu bez internetu"
    elif gallery:
        source_text = "FLUX.2 Klein · pripravené kresby"
    else:
        source_text = "FLUX.2 Klein · chýba lokálny balík"
    source = QLabel(source_text)
    source.setObjectName("cardDrawingModel")
    form.addRow("Zdroj kresby", source)
    status = QLabel()
    status.setObjectName("cardExportStatus")
    status.setWordWrap(True)
    status.setTextFormat(Qt.TextFormat.PlainText)
    button = QPushButton("Vytvoriť kartu")
    button.setObjectName("createCard")
    button.setEnabled(live_flux or local_drawing or gallery)
    form.addRow(button)
    form.addRow(status)
    if not button.isEnabled():
        status.setText("Na vytvorenie karty pripravte lokálny FLUX alebo galériu FLUX.")

    def success(result):
        name, report = result
        if on_export is not None:
            match = match_category(name)
            title = match.category.name_sk if match is not None else name
            package = report.dest / "karticka.quincy"
            on_export(widget, package if package.exists() else report.dest, report.folder, title=title)
        return f"Karta {report.folder} bola vytvorená v {report.dest}."

    job = bind_authoring_job(widget, button, status, success=success)

    def export():
        name = word.text().strip()
        paths = [field.text().strip() for field in (base, destination)]
        if not name or not paths[1]:
            status.setText("Zadajte motív a vyberte priečinok na uloženie.")
            return
        base_card = Path(paths[0]).expanduser() if paths[0] else None
        parent = Path(paths[1]).expanduser()
        try:
            require_local_export(parent, base_card=base_card)
            for path in (base_card, parent):
                if path is not None and not path.is_dir():
                    raise NotADirectoryError(path)
        except (QuincyError, OSError, ImportError, ValueError) as exc:
            status.setText(f"Kartu sa nepodarilo vytvoriť. {exc}")
            return

        def create(model, **kwargs):
            report = export_card(
                name, model=model, synth=PiperSynthesizer(), base_card=base_card,
                parent=parent, **kwargs,
            )
            return name, report

        if live_flux:
            job(
                lambda: create(FluxDrawingModel(flux_path), variants=1, seed=randbits(31)),
                "FLUX vytvára novú kresbu. Zvyčajne to trvá približne minútu.",
            )
        elif local_drawing:
            job(
                lambda: create(load_drawing_model(drawing_model_path), variants=4, seed=randbits(31)),
                "Pripravujem kresbu a slovenský hlas.",
            )
        else:
            try:
                result = create(GalleryModel(gallery_path))
            except KeyError:
                status.setText(f"V pripravenej galérii FLUX chýba kresba pre „{name}“.")
            except (QuincyError, OSError, ImportError, ValueError) as exc:
                status.setText(f"Kartu sa nepodarilo vytvoriť. {exc}")
            else:
                status.setText(success(result))

    button.clicked.connect(export)
    return widget
