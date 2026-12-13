"""Exercise the dashboard against small mounted-directory substitutes."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QComboBox, QFileDialog, QGroupBox, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QTreeWidget,
)

from quincy_formats import build_manifest, read_manifest, verify_manifest, write_manifest
from quincy_studio.gui.sd_dashboard import build_sd_dashboard as _dashboard, build_validation_report


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _wait_for(predicate: Callable[[], bool]) -> None:
    deadline = monotonic() + 5
    while not predicate() and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.01)
    assert predicate(), "SD operation did not settle"


def _button(widget: QGroupBox, name: str) -> QPushButton:
    return widget.findChild(QPushButton, name)


def _paths(widget: QGroupBox, **paths: Path) -> None:
    for role, path in paths.items():
        widget.findChild(QLineEdit, f"sd{role.title()}").setText(str(path))


def _operation(widget: QGroupBox, action: str) -> None:
    button = _button(widget, action)
    assert button.isEnabled()
    button.click()
    _wait_for(lambda: widget.findChild(QLineEdit, "sdTarget").isEnabled())


def _details(widget: QGroupBox) -> str:
    return widget.findChild(QPlainTextEdit, "sdOperationDetails").toPlainText()


@pytest.fixture
def sd_paths(tmp_path):
    target, source, backup = (tmp_path / name for name in ("card", "staging", "backup"))
    for root, version in ((target, b"1\n"), (source, b"2\n")):
        root.mkdir()
        (root / "Version.txt").write_bytes(version)
    (target / "keep.txt").write_bytes(b"operator file")
    return target, source, backup


def test_choose_target_scans_read_only_and_can_open_simulator(app, sd_paths, monkeypatch):
    target, _, _ = sd_paths
    calls = []
    dashboard = _dashboard(on_simulate=calls.append)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(target))

    dashboard.choose_target()
    _wait_for(lambda: dashboard.findChild(QLineEdit, "sdTarget").isEnabled())
    _button(dashboard, "sdSimulate").click()

    assert calls == [target]
    assert "2 súbor" in _details(dashboard)
    assert not (target / "manifest.json").exists()


def test_run_validation_reports_actual_issues_and_clears_previous_result(app, sd_paths):
    target, source, _ = sd_paths
    (target / "card001").mkdir()
    (target / "card001" / "01.ias").write_text("{[P:/card001/missing.snd][B:]}\n")
    write_manifest(build_manifest(target), target / "manifest.json")
    (target / "keep.txt").write_text("changed")
    report = build_validation_report()
    dashboard = _dashboard(on_validate=report.show_report)
    tree = report.findChild(QTreeWidget)
    _paths(dashboard, target=target)
    _operation(dashboard, "sdValidate")

    actual = [[tree.topLevelItem(i).text(j) for j in range(tree.columnCount())]
              for i in range(tree.topLevelItemCount())]
    assert any("IAS_MISSING_ASSET" in row and "card001/01.ias:1" in row for row in actual)
    assert any("MANIFEST_HASH_MISMATCH" in row and "keep.txt" in row for row in actual)

    _paths(dashboard, target=source)
    _operation(dashboard, "sdValidate")

    assert tree.topLevelItemCount() == 0
    assert "0 chýb" in report.findChild(QLabel, "validationSummary").text()


def test_sd_availability_tracks_preview_and_clears_when_source_changes(app, sd_paths):
    target, source, backup = sd_paths
    dashboard = _dashboard()
    changes = []
    signal = getattr(dashboard, "actionAvailabilityChanged", None)
    assert signal is not None, "SD action availability must be observable by the menu"
    signal.connect(changes.append)
    assert dashboard.availability()["sdChooseTarget"]
    assert not dashboard.availability()["sdWrite"]

    _paths(dashboard, target=target, source=source, backup=backup)
    _operation(dashboard, "sdBackupCreate")
    _operation(dashboard, "sdPreview")
    assert changes[-1]["sdWrite"]
    assert dashboard.availability() == changes[-1]

    dashboard.set_source(source / "different")
    assert not changes[-1]["sdWrite"]
    assert not _button(dashboard, "sdWrite").isEnabled()


def test_sd_cannot_close_while_operation_is_active(app, sd_paths):
    target, _, backup = sd_paths
    dashboard = _dashboard()
    _paths(dashboard, target=target, backup=backup)
    assert hasattr(dashboard, "confirm_close"), "The close event needs an SD operation guard"
    assert dashboard.confirm_close()

    _button(dashboard, "sdBackupCreate").click()

    assert not dashboard.confirm_close()
    assert "Počkajte" in dashboard.findChild(QLabel, "sdOperationStatus").text()
    _wait_for(lambda: dashboard.findChild(QLineEdit, "sdTarget").isEnabled())
    assert dashboard.confirm_close()
    assert (backup / "Version.txt").read_bytes() == b"1\n"


def test_run_write_needs_verified_backup_preview_and_confirmation(app, sd_paths, monkeypatch):
    target, source, backup = sd_paths
    dashboard = _dashboard()
    _paths(dashboard, target=target, source=source, backup=backup)
    write = _button(dashboard, "sdWrite")

    _operation(dashboard, "sdPreview")
    assert not write.isEnabled()
    _operation(dashboard, "sdBackupCreate")
    assert verify_manifest(backup, read_manifest(backup / "manifest.json")).ok
    assert not write.isEnabled()
    _operation(dashboard, "sdPreview")
    assert write.isEnabled()
    assert "Version.txt" in _details(dashboard)
    assert (target / "Version.txt").read_bytes() == b"1\n"

    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    _operation(dashboard, "sdWrite")
    assert (target / "Version.txt").read_bytes() == b"1\n"

    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    _operation(dashboard, "sdWrite")
    assert (target / "Version.txt").read_bytes() == b"2\n"
    assert (target / "keep.txt").read_bytes() == b"operator file"
    assert (backup / "Version.txt").read_bytes() == b"1\n"
    assert not (target / "manifest.json").exists()
    assert not write.isEnabled()


@pytest.mark.parametrize("changed", ["source", "target", "backup"])
def test_run_write_changed_tree_during_confirmation_aborts(app, sd_paths, monkeypatch, changed):
    target, source, backup = sd_paths
    dashboard = _dashboard()
    _paths(dashboard, target=target, source=source, backup=backup)
    _operation(dashboard, "sdBackupCreate")
    _operation(dashboard, "sdPreview")
    assert _button(dashboard, "sdWrite").isEnabled()

    def confirm(*_):
        path = {"source": source, "target": target, "backup": backup}[changed]
        (path / "added.txt").write_bytes(b"changed after preview")
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", confirm)
    _operation(dashboard, "sdWrite")

    assert (target / "Version.txt").read_bytes() == b"1\n"
    assert not _button(dashboard, "sdWrite").isEnabled()


def test_run_preview_bad_source_cannot_unlock_write(app, sd_paths):
    target, source, backup = sd_paths
    (source / "broken.snd").write_bytes(b"x")
    dashboard = _dashboard()
    _paths(dashboard, target=target, source=source, backup=backup)
    _operation(dashboard, "sdBackupCreate")
    _operation(dashboard, "sdPreview")

    assert "SND_ODD_LENGTH" in _details(dashboard)
    assert not _button(dashboard, "sdWrite").isEnabled()


def test_run_backup_rejects_directory_inside_target(app, sd_paths):
    target, _, _ = sd_paths
    nested_backup = target / "unsafe-backup"
    dashboard = _dashboard()
    _paths(dashboard, target=target, backup=nested_backup)
    _operation(dashboard, "sdBackupCreate")

    assert not nested_backup.exists()
    assert "oddelené" in _details(dashboard)


def test_run_restore_verified_backup_restores_bytes_and_keeps_extra_files(app, sd_paths, monkeypatch):
    target, _, backup = sd_paths
    dashboard = _dashboard()
    _paths(dashboard, target=target, backup=backup)
    _operation(dashboard, "sdBackupCreate")
    (target / "Version.txt").write_bytes(b"3\n")
    (target / "extra.txt").write_bytes(b"extra")
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)

    _operation(dashboard, "sdRestore")

    assert (target / "Version.txt").read_bytes() == b"1\n"
    assert (target / "extra.txt").read_bytes() == b"extra"
    assert not (target / "manifest.json").exists()


@pytest.mark.parametrize("operation", ["write", "restore"])
def test_sd_mutation_refreshes_existing_full_target_manifest(app, sd_paths, monkeypatch, operation):
    target, source, backup = sd_paths
    dashboard = _dashboard()
    _paths(dashboard, target=target, source=source, backup=backup)
    manifest_path = target / "manifest.json"
    write_manifest(build_manifest(target, language="hu"), manifest_path)
    _operation(dashboard, "sdBackupCreate")
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)

    if operation == "write":
        _operation(dashboard, "sdPreview")
        _operation(dashboard, "sdWrite")
        assert (target / "Version.txt").read_bytes() == b"2\n"
    else:
        (target / "Version.txt").write_bytes(b"3\n")
        (target / "keep.txt").write_bytes(b"changed")
        write_manifest(build_manifest(target, language="hu"), manifest_path)
        _operation(dashboard, "sdRestore")
        assert (target / "Version.txt").read_bytes() == b"1\n"

    manifest = read_manifest(manifest_path)
    assert verify_manifest(target, manifest).issues == ()
    assert set(manifest.entries) == {"Version.txt", "keep.txt"}
    assert manifest.language == "hu"


def test_inserted_quincy_card_is_backed_up_before_lesson_confirmation(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QStandardPaths
    from quincy_studio.gui import sd_dashboard
    from quincy_studio.gui.sd_volumes import MountedQuincyCard
    from quincy_studio.packaging.quincy_pkg import pack

    card = tmp_path / "card"
    (card / "Effects").mkdir(parents=True)
    (card / "Effects" / "CardDetectSound.snd").write_bytes(b"\x00\x01" * 10)
    (card / "Version.txt").write_bytes(b"1\n")

    source = tmp_path / "lesson"
    (source / "newcard").mkdir(parents=True)
    (source / "newcard" / "01.ias").write_text("{[P:/newcard/S01.snd][B:]}\n")
    (source / "newcard" / "S01.snd").write_bytes(b"\x01\x00" * 10)
    (source / "Version.txt").write_bytes(b"999\n")
    (source / "tlac").mkdir()
    (source / "tlac" / "pracovny-list.pdf").write_bytes(b"%PDF-1.4")
    lesson = pack(source, tmp_path / "lesson.quincy", title="Lekcia")
    before = build_manifest(card)

    mounted = []
    monkeypatch.setattr(sd_dashboard, "mounted_quincy_cards", lambda: tuple(mounted), raising=False)
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(tmp_path / "app"))
    dashboard = _dashboard()
    lesson_button = _button(dashboard, "sdChooseLesson")
    assert lesson_button is not None, "SD tab needs the guided lesson picker"
    assert not lesson_button.isEnabled()

    mounted.append(MountedQuincyCard(card, b"sd-test", False, (0, 0)))
    _wait_for(lesson_button.isEnabled)
    backup = Path(dashboard.findChild(QLineEdit, "sdBackup").text())
    assert verify_manifest(backup, read_manifest(backup / "manifest.json")).ok
    assert (backup / "Effects" / "CardDetectSound.snd").is_file()
    assert before == build_manifest(card)

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(lesson), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    _operation(dashboard, "sdChooseLesson")
    _wait_for(_button(dashboard, "sdWrite").isEnabled)
    assert before == build_manifest(card)

    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    _operation(dashboard, "sdWrite")
    assert (card / "newcard" / "S01.snd").read_bytes() == b"\x01\x00" * 10
    assert (card / "Version.txt").read_bytes() == b"1\n"
    assert not (card / "tlac").exists()

    mounted.clear()
    _wait_for(lambda: not dashboard.findChild(QLineEdit, "sdTarget").text())
    assert not lesson_button.isEnabled()


def test_disk_image_requires_selection_and_does_not_hide_inserted_card(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QStandardPaths
    from quincy_studio.gui import sd_dashboard
    from quincy_studio.gui.sd_volumes import MountedQuincyCard

    image = tmp_path / "testovaci-obraz"
    physical = tmp_path / "karta-robota"
    for root in (image, physical):
        root.mkdir()
        (root / "Version.txt").write_bytes(b"117\n")
    connected = [MountedQuincyCard(image, b"/dev/loop75", False, (0, 1))]
    monkeypatch.setattr(sd_dashboard, "mounted_quincy_cards", lambda: tuple(connected))
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(tmp_path / "app"))
    dashboard = _dashboard()
    chooser = dashboard.findChild(QComboBox, "sdDetectedCards")
    target = dashboard.findChild(QLineEdit, "sdTarget")
    lesson = _button(dashboard, "sdChooseLesson")

    _wait_for(lambda: chooser.count() == 2)
    assert "Obraz karty" in chooser.itemText(1)
    assert not target.text()
    assert not lesson.isEnabled()

    connected.append(MountedQuincyCard(physical, b"/dev/sdb1", False, (0, 2)))
    _wait_for(lesson.isEnabled)
    assert target.text() == str(physical)
    assert f"Kontrolovaná karta: {physical}" in _details(dashboard)

    chooser.activated.emit(1)
    _wait_for(lesson.isEnabled)
    assert target.text() == str(image)
    assert f"Kontrolovaný obraz karty: {image}" in _details(dashboard)
    dashboard.close()


def test_inserted_card_with_content_errors_shows_backup_and_error_status(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QStandardPaths
    from quincy_studio.gui import sd_dashboard
    from quincy_studio.gui.sd_volumes import MountedQuincyCard

    card = tmp_path / "card"
    program = card / "outer00" / "mini000"
    program.mkdir(parents=True)
    (program / "01.ias").write_text("{[P:/mini000/intro.snd]}\n", encoding="ascii")
    (program / "intro.snd").write_bytes(b"\x00\x01")
    (card / "Version.txt").write_bytes(b"117\n")
    before = build_manifest(card)
    connected = MountedQuincyCard(card, b"card-test", False, (0, 0))
    monkeypatch.setattr(sd_dashboard, "mounted_quincy_cards", lambda: (connected,))
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(tmp_path / "app"))
    dashboard = _dashboard()
    _wait_for(_button(dashboard, "sdChooseLesson").isEnabled)

    status = dashboard.findChild(QLabel, "sdOperationStatus").text()
    assert "Záloha je uložená" in status and "chyby" in status
    assert "IAS_CARD_MISPLACED" in _details(dashboard)
    backup = Path(dashboard.findChild(QLineEdit, "sdBackup").text())
    assert verify_manifest(backup, read_manifest(backup / "manifest.json")).ok
    assert before == build_manifest(card)
    dashboard.close()


def test_guided_write_refuses_card_removed_during_confirmation(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QStandardPaths
    from quincy_studio.gui import sd_dashboard
    from quincy_studio.gui.sd_volumes import MountedQuincyCard
    from quincy_studio.packaging.quincy_pkg import pack

    card = tmp_path / "card"
    (card / "Effects").mkdir(parents=True)
    (card / "Effects" / "CardDetectSound.snd").write_bytes(b"\x00\x01")
    (card / "Version.txt").write_bytes(b"1\n")
    before = build_manifest(card)
    source = tmp_path / "source"
    (source / "newcard").mkdir(parents=True)
    (source / "newcard" / "01.ias").write_text("{[P:/newcard/S01.snd][B:]}\n")
    (source / "newcard" / "S01.snd").write_bytes(b"\x01\x00")
    package = pack(source, tmp_path / "lesson.quincy", title="Lekcia")
    connected = [MountedQuincyCard(card, b"card-test", False, (0, 0))]
    monkeypatch.setattr(sd_dashboard, "mounted_quincy_cards", lambda: tuple(connected))
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(tmp_path / "app"))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(package), ""))
    prompted = []

    def remove_then_confirm(*_):
        connected.clear()
        prompted.append(True)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", remove_then_confirm)
    dashboard = _dashboard()
    lesson = _button(dashboard, "sdChooseLesson")
    _wait_for(lesson.isEnabled)
    _operation(dashboard, "sdChooseLesson")
    _wait_for(lambda: prompted and not dashboard.findChild(QLineEdit, "sdTarget").text())
    assert before == build_manifest(card)
    assert not _button(dashboard, "sdWrite").isEnabled()


def test_slovak_install_checks_english_card_and_confirms_before_writing(app, tmp_path, monkeypatch):
    from hashlib import sha256
    import json
    from PySide6.QtCore import QStandardPaths
    from quincy_studio.gui import sd_dashboard
    from quincy_studio.gui.sd_volumes import MountedQuincyCard
    from quincy_studio.packaging.quincy_pkg import pack

    card = tmp_path / "card"
    (card / "Effects").mkdir(parents=True)
    (card / "base000").mkdir()
    (card / "Version.txt").write_bytes(b"117\nOriginal version information\n")
    (card / "Effects/CardDetectSound.snd").write_bytes(b"\x01\x00")
    (card / "Effects/PowerOnSound.snd").write_bytes(b"\x02\x00")
    (card / "base000/01.ias").write_bytes(b"{[P:/Effects/PowerOnSound.snd][B:]}\n")
    files_before = build_manifest(card)

    changes = tmp_path / "changes"
    (changes / "Effects").mkdir(parents=True)
    (changes / "Effects/PowerOnSound.snd").write_bytes(b"\x03\x00")
    metadata = {
        "format": 1, "version": "117",
        "basis": {
            name: files_before.entries[name].sha256
            for name in ("Effects/CardDetectSound.snd", "base000/01.ias")
        },
        "changes": {"Effects/PowerOnSound.snd": [sha256(b"\x02\x00").hexdigest()]},
    }
    (changes / "slovak-update.json").write_text(json.dumps(metadata), encoding="utf-8")
    package = pack(changes, tmp_path / "slovak.quincy", title="Slovenská SD karta")
    connected = (MountedQuincyCard(card, b"card-test", False, (0, 0)),)
    monkeypatch.setattr(sd_dashboard, "mounted_quincy_cards", lambda: connected)
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(tmp_path / "app"))
    approvals = []

    def confirm(*_):
        assert (card / "Effects/PowerOnSound.snd").read_bytes() == b"\x02\x00"
        approvals.append(True)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", confirm)
    dashboard = _dashboard(slovak_package=package)
    install = _button(dashboard, "sdInstallSlovak")
    assert not install.isHidden() and not install.isEnabled()
    _wait_for(install.isEnabled)
    _operation(dashboard, "sdInstallSlovak")
    _wait_for(lambda: (card / "Effects/PowerOnSound.snd").read_bytes() == b"\x03\x00")
    _wait_for(install.isEnabled)
    assert approvals == [True]
    assert (card / "Version.txt").read_bytes() == b"117\nOriginal version information\n"
    assert (card / "base000/01.ias").read_bytes() == b"{[P:/Effects/PowerOnSound.snd][B:]}\n"
    backup = Path(dashboard.findChild(QLineEdit, "sdBackup").text())
    assert (backup / "Effects/PowerOnSound.snd").read_bytes() == b"\x02\x00"


def test_backup_cannot_write_into_another_quincy_card(app, sd_paths):
    target, other, _ = sd_paths
    (other / "Effects").mkdir()
    (other / "Effects/PowerOnSound.snd").write_bytes(b"\x00\x08")
    dashboard = _dashboard()
    destination = other / "new-backup"
    _paths(dashboard, target=target, backup=destination)
    assert not _button(dashboard, "sdWorkingCopy").isEnabled()
    assert not _button(dashboard, "sdRestore").isEnabled()
    _operation(dashboard, "sdBackupCreate")
    assert not destination.exists()
    assert "mimo karty" in _details(dashboard)


def test_repeat_backup_uses_new_directory_and_preserves_old(app, sd_paths):
    target, _, backup = sd_paths
    dashboard = _dashboard()
    _paths(dashboard, target=target, backup=backup)
    _operation(dashboard, "sdBackupCreate")
    (target / "Version.txt").write_bytes(b"2\n")
    _operation(dashboard, "sdBackupCreate")
    new = Path(dashboard.findChild(QLineEdit, "sdBackup").text())
    assert new != backup and new.parent == backup.parent
    assert (backup / "Version.txt").read_bytes() == b"1\n"
    assert (new / "Version.txt").read_bytes() == b"2\n"
    assert verify_manifest(new, read_manifest(new / "manifest.json")).ok


def test_restore_backs_up_current_files_first_and_aborts_on_error(app, sd_paths, tmp_path, monkeypatch):
    from PySide6.QtCore import QStandardPaths
    from quincy_studio.gui import sd_dashboard

    target, _, backup = sd_paths
    dashboard = _dashboard()
    _paths(dashboard, target=target, backup=backup)
    _operation(dashboard, "sdBackupCreate")
    (target / "Version.txt").write_bytes(b"3\n")
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(tmp_path / "app"))

    def fail(*args, **kwargs):
        raise OSError("no space")

    with monkeypatch.context() as patch:
        patch.setattr(sd_dashboard, "backup_sd_image", fail)
        _operation(dashboard, "sdRestore")
        assert (target / "Version.txt").read_bytes() == b"3\n"

    _operation(dashboard, "sdRestore")
    snapshot, = (tmp_path / "app/backups").iterdir()
    assert str(snapshot) in _details(dashboard)
    assert (snapshot / "Version.txt").read_bytes() == b"3\n"
    assert (target / "Version.txt").read_bytes() == b"1\n"


def test_choose_working_folder_enables_guided_lesson_and_backup(app, sd_paths, tmp_path, monkeypatch):
    from PySide6.QtCore import QStandardPaths
    from quincy_studio.gui import sd_dashboard
    from quincy_studio.packaging.quincy_pkg import pack

    target, source, _ = sd_paths
    (target / "Effects").mkdir()
    (target / "Effects/PowerOnSound.snd").write_bytes(b"\x00\x00")
    (source / "newcard").mkdir()
    (source / "newcard/01.ias").write_bytes(b"{[B:]}\n")
    lesson = pack(source, tmp_path / "lekcia.quincy", title="Lekcia")
    monkeypatch.setattr(sd_dashboard, "mounted_quincy_cards", lambda: ())
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(tmp_path / "app"))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(target))
    dashboard = _dashboard()
    dashboard.show()
    assert _button(dashboard, "sdBackupCreate").isVisible()
    _operation(dashboard, "sdChooseTarget")
    assert _button(dashboard, "sdChooseLesson").isEnabled()
    backup = Path(dashboard.findChild(QLineEdit, "sdBackup").text())
    assert verify_manifest(backup, read_manifest(backup / "manifest.json")).ok
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(lesson), ""))
    _operation(dashboard, "sdChooseLesson")
    _wait_for(_button(dashboard, "sdWrite").isEnabled)
    assert not (target / "newcard").exists()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    _operation(dashboard, "sdWrite")
    assert (target / "newcard/01.ias").read_bytes() == b"{[B:]}\n"
    assert not (backup / "newcard").exists()
    dashboard.close()


def test_working_copy_becomes_target_without_touching_card_or_backup(app, sd_paths, tmp_path, monkeypatch):
    target, _, backup = sd_paths
    (target / "Effects").mkdir()
    (target / "Effects/PowerOnSound.snd").write_bytes(b"\x00\x08")
    original = build_manifest(target)
    dashboard = _dashboard()
    _paths(dashboard, target=target, backup=backup)
    _operation(dashboard, "sdBackupCreate")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path))
    assert _button(dashboard, "sdWorkingCopy") is not None
    _operation(dashboard, "sdWorkingCopy")
    copy = Path(dashboard.findChild(QLineEdit, "sdTarget").text())
    assert copy not in (backup, target) and copy.parent == tmp_path
    assert build_manifest(copy) == build_manifest(target) == build_manifest(backup) == original
    assert not (copy / "manifest.json").exists()
    assert _button(dashboard, "sdChooseLesson").isEnabled()
    (copy / "Version.txt").write_bytes(b"2\n")
    assert build_manifest(target) == build_manifest(backup) == original


def test_working_copy_refuses_damaged_backup(app, sd_paths, tmp_path, monkeypatch):
    target, _, backup = sd_paths
    dashboard = _dashboard()
    _paths(dashboard, target=target, backup=backup)
    _operation(dashboard, "sdBackupCreate")
    (backup / "Version.txt").write_bytes(b"tampered")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path))
    assert _button(dashboard, "sdWorkingCopy") is not None
    _operation(dashboard, "sdWorkingCopy")
    assert dashboard.findChild(QLineEdit, "sdTarget").text() == str(target)
    assert (target / "Version.txt").read_bytes() == b"1\n"
    assert not list(tmp_path.glob("Quincy-*"))


@pytest.mark.parametrize("consent", [False, True])
def test_known_repairs_need_consent_and_only_change_new_copy(app, tmp_path, monkeypatch, consent):
    target = tmp_path / "card"
    (target / "Effects").mkdir(parents=True)
    (target / "Effects/PowerOnSound.snd").write_bytes(b"\x00\x08")
    (target / "Version.txt").write_bytes(b"117\n")
    (target / "fork000/bee0000").mkdir(parents=True)
    (target / "fork000/bee0000/01.ias").write_bytes(b"{[B:]}\n")
    (target / "zoo0000").mkdir()
    (target / "zoo0000/S06.snd").write_bytes(b"\x00\x08")
    (target / "zoo0000/01.ias").write_bytes(b"{[P:/zoo0000/S06.snd]\r\n")
    before = build_manifest(target)
    dashboard = _dashboard()
    backup = tmp_path / "backup"
    _paths(dashboard, target=target, backup=backup)
    _operation(dashboard, "sdBackupCreate")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path))
    result = QMessageBox.StandardButton.Yes if consent else QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, "question", lambda *_: result)
    _operation(dashboard, "sdWorkingCopy")
    copy = Path(dashboard.findChild(QLineEdit, "sdTarget").text())
    assert copy not in (target, backup)
    assert build_manifest(target) == build_manifest(backup) == before
    if consent:
        assert (copy / "bee0000/01.ias").is_file()
        assert not (copy / "fork000/bee0000").exists()
        assert (copy / "zoo0000/01.ias").read_bytes() == b"{[P:/zoo0000/S06.snd]}\r\n"
        assert build_manifest(Path(dashboard.findChild(QLineEdit, "sdBackup").text())) == build_manifest(copy)
    else:
        assert build_manifest(copy) == before


def test_sd_errors_group_legacy_recordings_without_hiding_other_errors():
    from quincy_formats import ValidationIssue, ValidationReport
    from quincy_studio.gui.sd_dashboard import _card_issues

    report = ValidationReport((
        ValidationIssue("error", "SND_SAMPLE_RANGE", "Effects/ChargeModeSound.snd", "raw PCM16"),
        ValidationIssue("error", "SND_SAMPLE_RANGE", "cat0000/S00.snd", "raw PCM16"),
        ValidationIssue("error", "IAS_MISSING_ASSET", "cat0000/01.ias", "missing drawing"),
    ))
    details = "\n".join(_card_issues(report))
    assert details.count("Nainštalovať slovenčinu") == 1
    assert "Vybrať lekciu" in details and "IAS_MISSING_ASSET" in details
    assert "Effects/ChargeModeSound.snd" in details and "cat0000/S00.snd" in details
