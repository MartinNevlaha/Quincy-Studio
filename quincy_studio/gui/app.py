"""Lazy PySide6 application assembly for Quincy Studio SK.

No PySide6 symbol is imported at module import time; ``create_app`` and
``build_main_window`` are the only entry points. The UI is Slovak-first,
offline-first and marks unverified drawing semantics as HVP.
"""
from __future__ import annotations

from pathlib import Path

from .card_authoring import build_card_authoring
from .card_simulator import build_card_simulator
from .lesson_authoring import build_lesson_authoring
from .project_editor import build_project_editor
from .scenario_editor import build_scenario_editor
from .sd_dashboard import build_sd_dashboard, build_validation_report
from .studio_home import build_studio_home, build_studio_shell
from .updates import build_update_checker
from .widgets import build_drawing_editor, build_simulator

_MODELS = Path(__file__).resolve().parents[2] / "models"
_DEFAULT_FLUX = _MODELS / "quincydraw" / "flux-klein"
_DEFAULT_DRAWING_MODEL = _MODELS / "quincydraw" / "quincy-draw.onnx"
_DEFAULT_VISION_MODEL = _MODELS / "quincyvision" / "quincyvision-345.onnx"


def create_app(argv: list[str] | None = None):
    """Return the process QApplication, creating it only when needed."""
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication(list(argv) if argv is not None else [])


def _build_menu(window, groups):
    from PySide6.QtGui import QAction, QKeySequence

    actions = {}
    for menu_name, entries in groups:
        menu = window.menuBar().addMenu(menu_name)
        for name, text, shortcut, callback in entries:
            action = QAction(text, window)
            action.setObjectName(name)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            if callback is not None:
                action.triggered.connect(callback)
            menu.addAction(action)
            actions[name] = action
    return actions


def build_main_window(
    *,
    drawing_gallery_path: Path | None = None,
    drawing_flux_path: Path | None = None,
    drawing_model_path: Path | None = None,
    vision_model_path: Path | None = None,
):
    """Assemble the main window and its card authoring form."""
    from PySide6.QtWidgets import QMainWindow, QTabWidget

    class StudioWindow(QMainWindow):
        def closeEvent(self, event):
            if not dashboard.confirm_close():
                tabs.setCurrentWidget(dashboard)
                event.ignore()
                return
            if not drawing_editor.confirm_discard_project_drawing() or not project_editor.confirm_discard():
                event.ignore()
                return
            card_simulator.stop()
            super().closeEvent(event)

    window = StudioWindow()
    window.setWindowTitle("Quincy Studio SK")
    window.resize(1080, 720)
    tabs = QTabWidget()
    card_simulator = build_card_simulator()

    def show_export(origin, path, folder=None, *, title="", documents=()):
        if card_simulator.show_export(path, folder, title=title, documents=documents):
            card_simulator.set_export_return(lambda: tabs.setCurrentWidget(origin))
            tabs.setCurrentWidget(card_simulator)
        else:
            window.statusBar().showMessage("Export bol uložený. Náhľad sa nepodarilo otvoriť.", 8000)

    local_drawing_model = drawing_model_path or _DEFAULT_DRAWING_MODEL
    card_authoring = build_card_authoring(
        flux_path=drawing_flux_path or _DEFAULT_FLUX,
        gallery_path=drawing_gallery_path or drawing_flux_path or _DEFAULT_FLUX,
        drawing_model_path=local_drawing_model,
        on_export=show_export,
    )
    lesson_authoring = build_lesson_authoring(
        drawing_flux_path or _DEFAULT_FLUX, drawing_model_path=local_drawing_model, on_export=show_export,
    )
    scenario_editor = build_scenario_editor(on_export=show_export)
    simulator = build_simulator()
    report = build_validation_report()

    def show_simulation(drawing):
        simulator.set_drawing(drawing)
        tabs.setCurrentWidget(simulator)

    def show_card(source, folder=None):
        card_simulator.load_source(source, folder)
        tabs.setCurrentWidget(card_simulator)

    def show_validation(path, result):
        report.show_report(path, result)
        tabs.setCurrentWidget(report)

    dashboard = build_sd_dashboard(on_validate=show_validation, on_simulate=show_card)
    drawing_editor = build_drawing_editor(
        on_simulate=show_simulation, vision_path=vision_model_path or _DEFAULT_VISION_MODEL,
    )

    def edit_project_drawing(drawing, apply_callback):
        if not drawing_editor.confirm_discard_project_drawing():
            return

        def apply(edited):
            if apply_callback(edited) is False:
                return False
            tabs.setCurrentWidget(project_editor)
            return True

        drawing_editor.load_project_drawing(drawing, apply)
        tabs.setCurrentWidget(drawing_editor)

    def prepare_project_save(path):
        if drawing_editor.has_project_drawing_changes():
            raise ValueError("Najprv preneste rozpracovanú kresbu tlačidlom Použiť v projekte.")
        drawing_editor.finish_project_edit()
        card_simulator.release_source(path)

    project_editor = build_project_editor(
        on_simulate=show_card, on_edit_drawing=edit_project_drawing,
        can_replace=drawing_editor.confirm_discard_project_drawing, before_save=prepare_project_save,
        on_loaded=drawing_editor.finish_project_edit,
    )

    def focus(tab, operation=None):
        def activate():
            tabs.setCurrentWidget(tab)
            if operation is not None:
                operation()
        return activate

    home = build_studio_home((
        ("homeCreateLesson", "Vytvoriť lekciu", "Pripravte aktivitu s kresbami a pracovným listom.",
         focus(lesson_authoring)),
        ("homeCreateCard", "Vytvoriť kartičku", "Pridajte obrázok a hlas pre robota Quincy.",
         focus(card_authoring)),
        ("homeOpenProject", "Otvoriť projekt", "Pokračujte v úpravách uloženého súboru Quincy.",
         focus(project_editor, project_editor.choose_package)),
        ("homePrepareCard", "Pripraviť pamäťovú kartu", "Vložte kartu robota a vyberte lekciu.",
         focus(dashboard)),
    ))

    for page, title in (
        (home, "Úvod"), (dashboard, "SD karta"), (drawing_editor, "Editor kresieb"),
        (simulator, "Simulátor"), (report, "Validácia"), (card_authoring, "Nová karta"),
        (scenario_editor, "Scenáre"), (lesson_authoring, "Lekcie"),
        (project_editor, "Projekt .quincy"), (card_simulator, "Simulátor karty"),
    ):
        tabs.addTab(page, title)

    window.setCentralWidget(build_studio_shell(tabs, (
        ("studioGoHome", "Úvod", home),
        ("studioGoLessons", "Lekcie", lesson_authoring),
        ("studioGoCards", "Kartičky robota", card_authoring),
        ("studioGoProjects", "Rozpracovaný projekt", project_editor),
        ("studioGoSd", "Pamäťová karta", dashboard),
    )))

    window.update_checker = build_update_checker(window)
    actions = _build_menu(window, (
        ("&Súbor", (
            ("studioHomeAction", "Úvod", "Ctrl+Home", focus(home)),
            ("importQuincy", "&Otvoriť projekt Quincy…", "Ctrl+O", focus(project_editor, project_editor.choose_package)),
            ("saveQuincy", "&Uložiť projekt .quincy…", "Ctrl+S", focus(project_editor, project_editor.choose_save)),
            ("closeStudio", "&Ukončiť", "Ctrl+Q", window.close),
        )),
        ("&SD karta", (
            ("chooseSdTarget", "Vybrať &SD kartu…", "", focus(dashboard, dashboard.choose_target)),
            ("backupSd", "&Záloha…", "", focus(dashboard, dashboard.run_backup)),
            ("validateSd", "&Overiť", "Ctrl+Shift+V", focus(dashboard, dashboard.run_validation)),
            ("previewSd", "Skúšobný zápis", "", focus(dashboard, dashboard.run_preview)),
            ("writeSd", "&Zapísať…", "", focus(dashboard, dashboard.run_write)),
            ("restoreSd", "Obnoviť zo zálohy…", "", focus(dashboard, dashboard.run_restore)),
            ("sdReport", "Výsledky validácie", "", focus(report)),
        )),
        ("&Nástroje", (
            ("openDrawingEditor", "Editor kresieb", "F5", focus(drawing_editor)),
            ("openScenarioEditor", "Scenáre", "", focus(scenario_editor)),
            ("openDrawingSimulator", "Simulátor pohybu ramien", "", focus(simulator)),
            ("openCardSimulator", "Simulátor celej karty", "", focus(card_simulator)),
        )),
        ("&Pomocník", (
            ("checkStudioUpdates", "Skontrolovať aktualizácie…", "", window.update_checker.check),
            ("automaticStudioUpdates", "Kontrolovať aktualizácie automaticky", "", None),
        )),
    ))
    automatic_updates = actions["automaticStudioUpdates"]
    automatic_updates.setCheckable(True)
    automatic_updates.setChecked(window.update_checker.automatic_enabled())
    automatic_updates.toggled.connect(window.update_checker.set_automatic)
    automatic_updates.setEnabled(window.update_checker.available)
    actions["checkStudioUpdates"].setEnabled(window.update_checker.available)
    sd_actions = {
        "sdChooseTarget": "chooseSdTarget", "sdBackupCreate": "backupSd", "sdValidate": "validateSd",
        "sdPreview": "previewSd", "sdWrite": "writeSd", "sdRestore": "restoreSd",
    }

    def update_sd_menu(availability):
        for button, action in sd_actions.items():
            actions[action].setEnabled(availability[button])

    def show_inserted_card():
        window.statusBar().showMessage("Studio našlo pamäťovú kartu Quincy.", 8000)
        if tabs.currentWidget() is home:
            tabs.setCurrentWidget(dashboard)

    dashboard.cardDetected.connect(show_inserted_card)
    dashboard.actionAvailabilityChanged.connect(update_sd_menu)
    update_sd_menu(dashboard.availability())
    version = window.update_checker.version
    window.statusBar().showMessage(f"Verzia {version} · Funguje bez internetu" if version else "Funguje bez internetu")
    return window


def main(argv: list[str] | None = None) -> int:
    """Run the desktop application; kept separate so tests never start a loop."""
    app = create_app(argv)
    window = build_main_window()
    window.show()
    window.update_checker.start()
    return app.exec()


if __name__ == "__main__":  # pragma: no cover - manual desktop entry point
    raise SystemExit(main())
