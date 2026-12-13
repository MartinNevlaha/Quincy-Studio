"""Directory-based SD management with a verified backup and a fresh write preview."""

from __future__ import annotations

import hashlib
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from itertools import combinations
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import uuid4

from quincy_formats import (
    ContentSet,
    Manifest,
    ManifestError,
    QuincyError,
    SdImageError,
    ValidationIssue,
    ValidationReport,
    WriteReport,
    backup_sd_image,
    build_manifest,
    manifest_digest,
    read_manifest,
    restore_sd_image,
    scan_sd_image,
    validate_sd_image,
    write_content_set,
    write_manifest,
)
from quincy_formats.manifest import MANIFEST_FILENAME, SD_HOST_METADATA_DIRS as _HOST_METADATA
from quincy_studio.packaging.sd_lesson import stage_sd_lesson
from quincy_studio.packaging.sd_slovak import SLOVAK_SD_PACKAGE, stage_slovak_update

from .sd_volumes import MountedQuincyCard, mounted_quincy_cards


_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="quincy-sd")
_OPERATION_ERRORS = (OSError, QuincyError, ValueError, RuntimeError)
_SEVERITY = {"error": "Chyba", "warning": "Upozornenie"}


@dataclass(frozen=True)
class _TreeState:
    root: Path
    identity: tuple[int, int]
    directories: frozenset[str]
    files: Manifest
    manifest_checksum: str | None


@dataclass(frozen=True)
class _Preview:
    target: _TreeState
    source: _TreeState
    backup: _TreeState | None
    content: ContentSet
    writes: WriteReport
    validation: ValidationReport
    backup_matches: bool

    @property
    def can_write(self) -> bool:
        return bool(self.backup_matches and self.validation.ok and self.writes.copied)


def _directory(value: str, *, must_exist: bool = True) -> Path:
    if not value:
        raise ValueError("Vyberte priečinok.")
    path = Path(value).expanduser().resolve(strict=must_exist)
    if (must_exist or path.exists()) and not path.is_dir():
        raise NotADirectoryError(f"Očakáva sa priečinok: {path}")
    return path


def _identity(path: Path) -> tuple[int, int]:
    info = path.stat()
    return info.st_dev, info.st_ino


def _require_separate(*paths: Path) -> None:
    def contains(parent: Path, child: Path) -> bool:
        if child.is_relative_to(parent):
            return True
        if not parent.exists():
            return False
        identity = _identity(parent)
        return any(
            _identity(ancestor) == identity
            for ancestor in (child, *child.parents)
            if ancestor.exists()
        )

    for first, second in combinations(paths, 2):
        if contains(first, second) or contains(second, first):
            raise ValueError("Cieľ, zdroj a záloha musia byť oddelené priečinky.")


def _require_backup_off_card(target: Path, backup: Path) -> None:
    if os.path.ismount(target):
        parent = next(path for path in (backup, *backup.parents) if path.exists())
        if target.stat().st_dev == parent.stat().st_dev:
            raise ValueError("Zálohu uložte mimo zväzku SD karty.")


def _safe_directories(
    root: Path, *, writable: bool = False, ignored_root_dirs: frozenset[str] = frozenset(),
) -> frozenset[str]:
    device = root.stat().st_dev
    directories: set[str] = set()

    def raise_access_error(exc: OSError) -> None:
        raise exc

    for folder, subfolders, files in os.walk(root, onerror=raise_access_error):
        if Path(folder) == root:
            subfolders[:] = [name for name in subfolders if name.casefold() not in ignored_root_dirs]
        for name in (*subfolders, *files):
            path = Path(folder) / name
            info = path.lstat()
            if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(f"Priečinok obsahuje odkaz alebo špeciálnu položku: {path}")
            if info.st_dev == device and stat.S_ISDIR(info.st_mode) and not os.path.ismount(path):
                directories.add(path.relative_to(root).as_posix())
            elif (
                info.st_dev != device
                or not stat.S_ISREG(info.st_mode)
                or (writable and info.st_nlink > 1)
            ):
                raise ValueError(f"Priečinok obsahuje odkaz alebo špeciálnu položku: {path}")
    return frozenset(directories)


def _tree_state(
    root: Path, *, writable: bool = False, ignored_root_dirs: frozenset[str] = frozenset(),
) -> _TreeState:
    identity = _identity(root)
    directories = _safe_directories(root, writable=writable, ignored_root_dirs=ignored_root_dirs)
    files = build_manifest(root, ignored_root_dirs=ignored_root_dirs)
    checksum = None
    if (path := root / MANIFEST_FILENAME).is_file():
        with path.open("rb") as handle:
            checksum = hashlib.file_digest(handle, "sha256").hexdigest()
    if _identity(root) != identity:
        raise ValueError(f"Priečinok sa počas kontroly zmenil: {root}")
    return _TreeState(root, identity, directories, files, checksum)


def _validate(root: Path, manifest: Manifest | None = None) -> ValidationReport:
    path = root / MANIFEST_FILENAME
    try:
        if manifest is None and path.is_file():
            manifest = read_manifest(path)
    except ManifestError as exc:
        report = validate_sd_image(root)
        return ValidationReport((
            ValidationIssue("error", "MANIFEST_INVALID", MANIFEST_FILENAME, str(exc)),
            *report.issues,
        ))
    return validate_sd_image(root, manifest=manifest)


def _validate_target(value: str) -> tuple[Path, ValidationReport]:
    root = Path(value).expanduser()
    try:
        root = _directory(value)
        _safe_directories(root)
        return root, _validate(root)
    except _OPERATION_ERRORS as exc:
        return root, ValidationReport((ValidationIssue("error", "SD_READ_FAILED", str(root), str(exc)),))


def _create_backup(
    target_text: str, backup_text: str, source_text: str, *, ignored_root_dirs: frozenset[str] = frozenset(),
) -> WriteReport:
    target = _directory(target_text)
    backup = _directory(backup_text, must_exist=False)
    other_paths = (_directory(source_text, must_exist=False),) if source_text else ()
    _require_separate(target, backup, *other_paths)
    _require_backup_off_card(target, backup)
    _safe_directories(target, ignored_root_dirs=ignored_root_dirs)
    return backup_sd_image(target, backup, ignored_root_dirs=ignored_root_dirs)


def _check_destination_layout(destination: Path, manifest: Manifest) -> None:
    for name in manifest.entries:
        path = destination / name
        parents = (destination / parent for parent in Path(name).parents if parent != Path("."))
        if path.is_dir() or any(parent.is_file() for parent in parents):
            raise ValueError(f"Cesta súboru v cieli koliduje s priečinkom alebo súborom: {name}")


def _existing_manifest(root: Path) -> Manifest | None:
    path = root / MANIFEST_FILENAME
    if not path.is_file():
        return None
    try:
        return read_manifest(path)
    except ManifestError:
        # A verified overlay can also repair a malformed existing manifest.
        return Manifest()


def _refresh_manifest(
    root: Path, previous: Manifest | None, report: WriteReport, *, ignored_root_dirs: frozenset[str] = frozenset(),
) -> WriteReport:
    if previous is None or not report.manifest_ok:
        return report
    try:
        fresh = build_manifest(
            root, language=previous.language, generated_by=previous.generated_by, ignored_root_dirs=ignored_root_dirs,
        )
        for name, old_entry in previous.entries.items():
            entry = fresh.entries.get(name)
            if entry is not None and entry.sha256 == old_entry.sha256 and old_entry.metadata:
                fresh.entries[name] = replace(entry, metadata=old_entry.metadata)
        with NamedTemporaryFile(dir=root, prefix=".quincy-manifest-", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            write_manifest(fresh, temporary)
            with temporary.open("rb+") as handle:
                os.fsync(handle.fileno())
            os.replace(temporary, root / MANIFEST_FILENAME)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError as exc:
        raise SdImageError(root, f"Súbory boli zapísané, manifest sa nepodarilo aktualizovať: {exc}") from exc
    return report


def _inspect_write_paths(
    target_text: str, source_text: str, backup_text: str, *,
    ignored_root_dirs: frozenset[str] = frozenset(),
) -> tuple[_TreeState, _TreeState, _TreeState | None]:
    target = _directory(target_text)
    source = _directory(source_text)
    backup = _directory(backup_text, must_exist=False) if backup_text else None
    if backup is not None:
        _require_separate(target, source, backup)
        _require_backup_off_card(target, backup)
    else:
        _require_separate(target, source)
    return (
        _tree_state(target, writable=True, ignored_root_dirs=ignored_root_dirs),
        _tree_state(source),
        _tree_state(backup) if backup is not None and backup.is_dir() else None,
    )


def _build_preview(
    target_text: str, source_text: str, backup_text: str, *, ignored_root_dirs: frozenset[str] = frozenset(),
    resulting_card_validation: ValidationReport | None = None,
) -> _Preview:
    target, source, backup = _inspect_write_paths(
        target_text, source_text, backup_text, ignored_root_dirs=ignored_root_dirs,
    )
    manifest = source.files
    if source.manifest_checksum is not None:
        manifest = read_manifest(source.root / MANIFEST_FILENAME)
    content = ContentSet(manifest.language, source.root, (), manifest)
    validation = resulting_card_validation
    if validation is None:
        validation = _validate(source.root, manifest)
    _check_destination_layout(target.root, manifest)
    writes = write_content_set(content, target.root, backup_path=backup.root if backup else None)
    backup_matches = (
        backup is not None
        and writes.manifest_ok
        and manifest_digest(backup.files) == manifest_digest(target.files)
        and manifest_digest(read_manifest(backup.root / MANIFEST_FILENAME)) == manifest_digest(backup.files)
    )
    return _Preview(target, source, backup, content, writes, validation, backup_matches)


def _apply_preview(
    preview: _Preview, target_text: str, source_text: str, backup_text: str, *,
    card: MountedQuincyCard | None = None,
) -> WriteReport:
    ignored = _HOST_METADATA if card is not None else frozenset()
    current = _inspect_write_paths(target_text, source_text, backup_text, ignored_root_dirs=ignored)
    if current != (preview.target, preview.source, preview.backup) or preview.backup is None:
        raise ValueError("Cieľ, zdroj alebo záloha sa zmenili. Zopakujte skúšobný zápis.")
    target = preview.target.root
    _check_destination_layout(target, preview.content.manifest)
    previous = _existing_manifest(target)
    if card is not None:
        _require_connected(card)
    report = write_content_set(
        preview.content, target, dry_run=False, backup_path=preview.backup.root,
    )
    return _refresh_manifest(target, previous, report, ignored_root_dirs=ignored)


def _restore_paths(target_text: str, backup_text: str):
    target, backup = _directory(target_text), _directory(backup_text)
    _require_separate(target, backup)
    _require_backup_off_card(target, backup)
    return target, backup, _identity(target), _identity(backup)


def _restore(target_text: str, backup_text: str, selected) -> WriteReport:
    if _restore_paths(target_text, backup_text) != selected:
        raise ValueError("Cieľ alebo záloha sa zmenili. Znova vyberte priečinky.")
    target, backup, _, _ = selected
    _safe_directories(target, writable=True)
    _safe_directories(backup)
    _check_destination_layout(target, read_manifest(backup / MANIFEST_FILENAME))
    previous = _existing_manifest(target)
    report = restore_sd_image(backup, target, overwrite=True)
    return _refresh_manifest(target, previous, report)


def _require_connected(card: MountedQuincyCard) -> None:
    if card not in mounted_quincy_cards():
        raise ValueError("SD karta bola odpojená alebo vymenená. Vložte ju znova.")


def _prepare_card(card: MountedQuincyCard, backup: Path) -> ValidationReport:
    _require_connected(card)
    _require_backup_off_card(card.root, backup)
    _require_separate(card.root, backup)
    before = _tree_state(card.root, ignored_root_dirs=_HOST_METADATA)
    result = _validate(card.root)
    backup.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".zaloha-", dir=backup.parent) as temp:
        staging = Path(temp) / "card"
        _create_backup(str(card.root), str(staging), "", ignored_root_dirs=_HOST_METADATA)
        _require_connected(card)
        if (_tree_state(card.root, ignored_root_dirs=_HOST_METADATA) != before
                or read_manifest(staging / MANIFEST_FILENAME).entries != before.files.entries):
            raise ValueError("Obsah SD karty sa počas zálohovania zmenil. Skúste to znova.")
        staging.rename(backup)
    return result


def _issue_path(issue: ValidationIssue) -> str:
    if issue.line_no is None:
        return issue.path
    return f"{issue.path}:{issue.line_no}"


def _issue_text(issue: ValidationIssue) -> str:
    return f"{_SEVERITY[issue.severity]} · {issue.code} · {_issue_path(issue)}\n{issue.message}"


def _validation_summary(report: ValidationReport) -> str:
    errors = sum(issue.severity == "error" for issue in report.issues)
    warnings = len(report.issues) - errors
    state = "Overené" if report.ok else "Kontrola zistila chyby"
    return f"{state} · {errors} chýb · {warnings} upozornení"


def build_sd_dashboard(*, on_validate=None, on_simulate=None, slovak_package: Path | None = None):
    """Create the SD tab and expose the same actions to the main menu."""
    from PySide6.QtCore import QStandardPaths, QTimer, Qt, Signal
    from PySide6.QtWidgets import (
        QComboBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
        QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
    )

    local_slovak_package = slovak_package or Path(__file__).resolve().parents[2] / SLOVAK_SD_PACKAGE

    class SdDashboard(QGroupBox):
        actionAvailabilityChanged = Signal(dict)
        cardDetected = Signal()

        def __init__(self):
            super().__init__("SD karta")
            self.setObjectName("sdDashboard")
            self._preview = None
            self._job = None
            self._timer = QTimer(self, interval=40)
            self._timer.timeout.connect(self._finish)
            self._editors = []
            self._availability = {}
            self._card = None
            self._cards = ()
            self._discovery = None
            self._ready = False
            self._choosing = False
            self._lesson_temp = None
            self._lesson_name = None
            self._slovak_installation = False

            layout = QVBoxLayout(self)
            label = QLabel("Vložte SD kartu robota. Studio ju skontroluje a uloží zálohu do počítača.")
            label.setWordWrap(True)
            layout.addWidget(label)
            self._card_choice = QComboBox()
            self._card_choice.setAccessibleName("Nájdené SD karty")
            self._card_choice.setObjectName("sdDetectedCards")
            self._card_choice.setVisible(False)
            self._card_choice.activated.connect(self._select_detected_card)
            layout.addWidget(self._card_choice)

            primary = QHBoxLayout()
            self._choose_lesson_button = QPushButton("Vybrať lekciu…")
            self._choose_lesson_button.setObjectName("sdChooseLesson")
            self._choose_lesson_button.clicked.connect(self._choose_lesson)
            primary.addWidget(self._choose_lesson_button)
            self._install_slovak_button = QPushButton("Nainštalovať slovenčinu")
            self._install_slovak_button.setObjectName("sdInstallSlovak")
            self._install_slovak_button.setVisible(local_slovak_package.is_file())
            self._install_slovak_button.clicked.connect(self._install_slovak)
            primary.addWidget(self._install_slovak_button)
            self._retry = QPushButton("Zopakovať prípravu karty")
            self._retry.setVisible(False)
            self._retry.clicked.connect(self._retry_prepare)
            primary.addWidget(self._retry)
            layout.addLayout(primary)

            advanced = QPushButton("Ručná správa karty")
            advanced.setCheckable(True)
            layout.addWidget(advanced)
            manual = QWidget()
            manual.setVisible(False)
            advanced.toggled.connect(manual.setVisible)
            layout.addWidget(manual)
            manual_layout = QVBoxLayout(manual)
            manual_layout.setContentsMargins(0, 0, 0, 0)
            self._form = QFormLayout()
            manual_layout.addLayout(self._form)
            self._target = self._add_path("SD karta robota", "sdTarget", "Vybrať kartu…", self.choose_target)
            self._source = self._add_path("Obsah na pridanie", "sdSource", "Vybrať obsah…", self._choose_source)
            self._backup = self._add_path("Miesto na zálohu", "sdBackup", "Vybrať miesto…", self._choose_backup)
            self._backup.setPlaceholderText("Nový priečinok alebo existujúca záloha")

            actions = QGridLayout()
            manual_layout.addLayout(actions)
            buttons = (
                ("Vytvoriť zálohu", "sdBackupCreate", self.run_backup),
                ("Overiť kartu", "sdValidate", self.run_validation),
                ("Skontrolovať zmeny", "sdPreview", self.run_preview),
                ("Zapísať na kartu", "sdWrite", self.run_write),
                ("Obnoviť zo zálohy", "sdRestore", self.run_restore),
                ("Otvoriť v simulátore", "sdSimulate", self._open_simulator),
            )
            self._buttons = {}
            for index, (text, name, action) in enumerate(buttons):
                button = QPushButton(text)
                button.setObjectName(name)
                button.clicked.connect(action)
                if name == "sdWrite":
                    primary.addWidget(button)
                else:
                    actions.addWidget(button, index // 3, index % 3)
                self._buttons[name] = button
            self._buttons["sdWrite"].setToolTip(
                "Zápis vyžaduje overenú zálohu aktuálnej karty a úspešný skúšobný zápis."
            )
            self._status = QLabel()
            self._status.setObjectName("sdOperationStatus")
            self._status.setTextFormat(Qt.TextFormat.PlainText)
            self._status.setWordWrap(True)
            layout.addWidget(self._status)
            self._details = QPlainTextEdit(readOnly=True)
            self._details.setObjectName("sdOperationDetails")
            self._details.setAccessibleName("Výsledok operácie na SD karte")
            layout.addWidget(self._details, 1)
            self._show("Čakám na SD kartu robota.")
            self._monitor = QTimer(self, interval=1000)
            self._monitor.timeout.connect(self._poll_cards)
            self._monitor.start()
            self._refresh()

        def _add_path(self, title, name, button_text, action):
            field = QLineEdit()
            field.setObjectName(name)
            field.setAccessibleName(title)
            field.textChanged.connect(self._path_changed)
            browse = QPushButton(button_text)
            browse.setObjectName(name.replace("sd", "sdChoose", 1))
            browse.setAccessibleName(f"Vybrať priečinok – {title}")
            browse.clicked.connect(action)
            row = QHBoxLayout()
            row.addWidget(field, 1)
            row.addWidget(browse)
            self._form.addRow(title, row)
            self._editors.extend((field, browse))
            return field

        def _fields(self):
            return tuple(field.text().strip() for field in (self._target, self._source, self._backup))

        def _show(self, status, details=""):
            self._status.setText(status)
            self._details.setPlainText(details)

        def availability(self) -> dict[str, bool]:
            """Return current action states for controls outside the SD tab."""
            return self._availability.copy()

        def confirm_close(self) -> bool:
            """Keep the window available until an active SD operation is reported."""
            if self._job is None:
                return True
            heading, _, _ = self._job
            self._status.setText(f"{heading} prebieha. Počkajte, kým sa operácia dokončí.")
            return False

        def _refresh(self):
            target, source, backup = (bool(value) for value in self._fields())
            idle = self._job is None
            self._choose_lesson_button.setEnabled(idle and self._ready)
            self._install_slovak_button.setEnabled(idle and self._ready and local_slovak_package.is_file())
            self._card_choice.setEnabled(idle)
            self._retry.setEnabled(idle)
            card_writable = self._card is None or not self._card.read_only
            for editor in self._editors:
                editor.setEnabled(idle)
            enabled = {
                "sdBackupCreate": target and backup,
                "sdValidate": target,
                "sdPreview": target and source,
                "sdWrite": card_writable and self._preview is not None and self._preview.can_write,
                "sdRestore": card_writable and target and backup,
                "sdSimulate": target and on_simulate is not None,
            }
            for name, value in enabled.items():
                self._buttons[name].setEnabled(idle and value)
            states = {name: idle and value for name, value in enabled.items()}
            states["sdChooseTarget"] = idle
            if states != self._availability:
                self._availability = states
                self.actionAvailabilityChanged.emit(self.availability())

        def _path_changed(self):
            self._preview = None
            self._lesson_name = None
            self._slovak_installation = False
            if self._card is not None and Path(self._target.text()) != self._card.root:
                self._card = None
                self._ready = False
                self._retry.setVisible(False)
            self._show("Priečinok bol zmenený.")
            self._refresh()

        def _start(self, heading, task, success):
            if self._job is not None:
                return
            self._show(f"{heading} prebieha…")
            self._job = (heading, _EXECUTOR.submit(task), success)
            self._refresh()
            self._timer.start()

        def _finish(self):
            heading, future, success = self._job
            if not future.done():
                return
            self._timer.stop()
            self._job = None
            try:
                success(future.result())
            except _OPERATION_ERRORS as exc:
                self._show(f"{heading} sa nepodarilo.", str(exc))
            finally:
                self._refresh()

        def choose_target(self):
            if self._job is not None:
                return
            path = QFileDialog.getExistingDirectory(self, "Vyberte vloženú SD kartu", self._target.text())
            if not path:
                return
            if self._card is not None:
                self._forget_card()
            self._target.setText(path)
            self._preview = None
            if not self._backup.text():
                parent = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
                if parent:
                    self._backup.setText(str(Path(parent) / "backups" / self._backup_name(path)))

            def scan():
                root = _directory(path)
                _safe_directories(root)
                return scan_sd_image(root)

            def scanned(image):
                folders = sum(child.is_dir() for child in image.root.iterdir())
                size = sum(entry.size for entry in image.files.values())
                self._show("SD karta načítaná.", f"{image.root}\n{len(image.files)} súborov · {folders} priečinkov · {size:,} bajtov")

            self._start("Načítanie SD karty", scan, scanned)

        def _poll_cards(self):
            if self._job is not None or self._choosing:
                return
            if self._discovery is None:
                self._discovery = _EXECUTOR.submit(mounted_quincy_cards)
                return
            if not self._discovery.done():
                return
            discovery, self._discovery = self._discovery, None
            try:
                cards = discovery.result()
            except _OPERATION_ERRORS as exc:
                self._show("Pri hľadaní SD karty nastala chyba.", str(exc))
                return
            if cards == self._cards:
                return
            self._cards = cards
            if self._card is not None and self._card not in cards:
                self._forget_card()
                self._show("SD karta bola odpojená. Vložte kartu robota.")
            self._card_choice.clear()
            self._card_choice.addItem("Vyberte SD kartu")
            for card in cards:
                label = f"Obraz karty · {card.root}" if card.is_disk_image else str(card.root)
                self._card_choice.addItem(label)
            self._card_choice.setVisible(bool(cards))
            if self._card in cards:
                self._card_choice.setCurrentIndex(cards.index(self._card) + 1)
            elif not self._target.text() and cards:
                physical_cards = [card for card in cards if not card.is_disk_image]
                if len(physical_cards) == 1:
                    self._begin_prepare(physical_cards[0])
                else:
                    message = ("Našlo sa viac kariet Quincy. Vyberte tú, ktorú chcete použiť."
                               if physical_cards else "Vyberte obraz zo zoznamu alebo vložte SD kartu robota.")
                    self._show(message)
                    self.cardDetected.emit()

        def _forget_card(self):
            self._card = None
            self._ready = False
            self._retry.setVisible(False)
            self._target.clear()
            self._source.clear()
            self._backup.clear()
            if self._lesson_temp is not None:
                self._lesson_temp.cleanup()
                self._lesson_temp = None
            self._refresh()

        def _select_detected_card(self, index):
            if index == 0:
                self._forget_card()
                self._show("Vyberte SD kartu alebo obraz karty.")
            elif self._cards[index - 1] != self._card:
                self._forget_card()
                self._begin_prepare(self._cards[index - 1])

        def _retry_prepare(self):
            if self._card is not None:
                self._begin_prepare(self._card)

        def _new_backup_path(self):
            location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
            if not location:
                raise ValueError("Počítač neposkytol priečinok na zálohu.")
            name = self._backup_name("Quincy") + "-" + uuid4().hex[:8]
            return Path(location) / "backups" / name

        def _begin_prepare(self, card):
            self._card = card
            self._ready = False
            self._target.setText(str(card.root))
            if card in self._cards:
                self._card_choice.setCurrentIndex(self._cards.index(card) + 1)
            self._retry.setVisible(True)
            self.cardDetected.emit()
            try:
                backup = self._new_backup_path()
            except ValueError as exc:
                self._show(str(exc))
                return
            self._backup.setText(str(backup))

            def prepared(report):
                self._ready = not card.read_only
                self._retry.setVisible(False)
                if card.read_only:
                    state = "Záloha je uložená. SD karta je chránená proti zápisu."
                elif not report.ok:
                    state = "Záloha je uložená. Kontrola našla chyby v pôvodnom obsahu karty."
                else:
                    state = "SD karta je pripravená. Vyberte lekciu."
                label = "Kontrolovaný obraz karty" if card.is_disk_image else "Kontrolovaná karta"
                details = [f"{label}: {card.root}", f"Overená záloha: {backup}", _validation_summary(report)]
                details.extend(_issue_text(issue) for issue in sorted(report.issues, key=lambda item: item.severity))
                self._show(state, "\n".join(details))

            self._start("Kontrola a zálohovanie SD karty", lambda: _prepare_card(card, backup), prepared)

        def _choose_lesson(self):
            if self._job is not None or not self._ready:
                return
            self._choosing = True
            try:
                filename, _ = QFileDialog.getOpenFileName(self, "Vyberte lekciu", "", "Lekcie Quincy (*.quincy)")
            finally:
                self._choosing = False
            if not filename:
                return
            card = self._card
            destination = self._new_package_stage()
            backup = Path(self._backup.text())
            new_backup = self._new_backup_path()

            def make_preview():
                _require_connected(card)
                stage_sd_lesson(Path(filename), destination)
                preview = _build_preview(str(card.root), str(destination), str(backup), ignored_root_dirs=_HOST_METADATA)
                if not preview.backup_matches:
                    _prepare_card(card, new_backup)
                    preview = _build_preview(
                        str(card.root), str(destination), str(new_backup), ignored_root_dirs=_HOST_METADATA,
                    )
                _require_connected(card)
                return preview

            self._start(
                "Príprava lekcie", make_preview,
                lambda preview: self._review_package_preview(preview, destination, Path(filename).stem),
            )

        def _new_package_stage(self):
            self._preview = None
            if self._lesson_temp is not None:
                self._lesson_temp.cleanup()
            self._lesson_temp = TemporaryDirectory(prefix="quincy-sd-content-")
            return Path(self._lesson_temp.name)

        def _review_package_preview(self, preview, destination, name, *, slovak=False):
            self._source.setText(str(destination))
            if preview.backup is not None:
                self._backup.setText(str(preview.backup.root))
            self._lesson_name = name
            self._slovak_installation = slovak
            self._show_preview(preview, name, slovak=slovak)
            if preview.can_write:
                QTimer.singleShot(0, self.run_write)

        def _install_slovak(self):
            if not self._install_slovak_button.isEnabled() or self._card is None:
                return
            card = self._card
            backup = Path(self._backup.text())
            fallback = self._new_backup_path()
            destination = self._new_package_stage()

            def make_preview():
                _require_connected(card)
                current = _tree_state(card.root, ignored_root_dirs=_HOST_METADATA)
                selected = backup
                if (not selected.is_dir() or manifest_digest(_tree_state(selected).files)
                        != manifest_digest(current.files)):
                    _prepare_card(card, fallback)
                    selected = fallback
                validation = stage_slovak_update(local_slovak_package, selected, destination)
                preview = _build_preview(
                    str(card.root), str(destination), str(selected), ignored_root_dirs=_HOST_METADATA,
                    resulting_card_validation=validation,
                )
                _require_connected(card)
                return preview

            self._start(
                "Kontrola kompatibility so slovenčinou", make_preview,
                lambda preview: self._review_package_preview(preview, destination, "Slovenčina", slovak=True),
            )

        @staticmethod
        def _backup_name(path):
            name = Path(path).name or "sd"
            return f"{name}-{datetime.now():%Y%m%d-%H%M%S}"

        def set_source(self, path):
            """Select an existing staging directory as the source for preview."""
            if self._job is None:
                self._source.setText(str(path))

        def _choose_source(self):
            path = QFileDialog.getExistingDirectory(self, "Vyberte priečinok s pripraveným obsahom", self._source.text())
            if path:
                self.set_source(path)

        def _choose_backup(self):
            initial = self._backup.text() or self._target.text()
            path = QFileDialog.getExistingDirectory(self, "Záloha alebo nadradený priečinok novej zálohy", initial)
            if path:
                folder = Path(path)
                if not (folder / MANIFEST_FILENAME).exists():
                    folder /= self._backup_name(self._target.text())
                self._backup.setText(str(folder))

        def _open_simulator(self):
            try:
                root = _directory(self._fields()[0])
            except _OPERATION_ERRORS as exc:
                self._show("SD kartu sa nepodarilo otvoriť.", str(exc))
            else:
                on_simulate(root)

        def run_backup(self):
            if not self._buttons["sdBackupCreate"].isEnabled():
                return
            self._preview = None
            target, source, backup = self._fields()
            self._start(
                "Vytvorenie zálohy", lambda: _create_backup(target, backup, source),
                lambda report: self._show(
                    "Záloha vytvorená a overená.", f"{report.backup_path}\n{len(report.copied)} súborov · SHA-256",
                ),
            )

        def run_validation(self):
            if not self._buttons["sdValidate"].isEnabled():
                return
            target = self._fields()[0]

            def validated(result):
                path, report = result
                self._show(_validation_summary(report), "\n\n".join(_issue_text(issue) for issue in report.issues))
                if on_validate is not None:
                    on_validate(path, report)

            self._start("Overenie karty", lambda: _validate_target(target), validated)

        def run_preview(self):
            if not self._buttons["sdPreview"].isEnabled():
                return
            paths = self._fields()
            self._preview = None

            ignored = _HOST_METADATA if self._card is not None else frozenset()
            self._start("Skúšobný zápis", lambda: _build_preview(*paths, ignored_root_dirs=ignored), self._show_preview)

        def _show_preview(self, preview, lesson_name=None, *, slovak=False):
            self._preview = preview
            checks = [f"Zdroj · {_validation_summary(preview.validation)}"]
            if not preview.backup_matches:
                checks.append("Na zápis vytvorte alebo vyberte overenú zálohu aktuálneho obsahu karty.")
            checks.extend(_issue_text(issue) for issue in (*preview.validation.issues, *preview.writes.issues))
            files = [
                f"{'Prepíše sa' if name in preview.target.files.entries else 'Pridá sa'} · {name}"
                for name in preview.writes.copied
            ]
            count, same = len(files), len(preview.writes.skipped)
            if slovak and preview.can_write:
                status = "Slovenčina je pripravená. Potvrďte zápis na kartu."
            elif slovak and not count and preview.validation.ok:
                status = "Táto slovenská sada už je na karte."
            elif lesson_name and preview.can_write:
                status = f"Lekcia {lesson_name} je pripravená. Potvrďte zápis na kartu."
            elif lesson_name and not count and preview.validation.ok:
                status = f"Lekcia {lesson_name} už je na tejto karte."
            else:
                status = f"Skúšobný zápis · {count} na zápis · {same} bez zmeny"
            self._show(status, "\n".join(checks + files))

        def _confirm(self, title, message):
            return QMessageBox.question(
                self, title, message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) == QMessageBox.StandardButton.Yes

        def run_write(self):
            if not self._buttons["sdWrite"].isEnabled():
                return
            preview = self._preview
            card = self._card
            lesson = f"{self._lesson_name} · " if self._lesson_name else ""
            slovak = self._slovak_installation
            self._choosing = True
            try:
                approved = self._confirm(
                    "Zapísať na SD kartu",
                    f"{lesson}Zapísať {len(preview.writes.copied)} súborov na kartu {preview.target.root}?"
                    + ("\nAktualizujú sa hlasové hlášky, lekcie a hláskovanie." if slovak else "")
                    + f"\n\nOverená záloha\n{preview.backup.root}",
                )
            finally:
                self._choosing = False
            if not approved:
                return
            paths = self._fields()
            self._preview = None
            self._start(
                "Zápis na SD kartu", lambda: _apply_preview(preview, *paths, card=card),
                lambda result: self._written(result, guided=card is not None, slovak=slovak),
            )

        def run_restore(self):
            if not self._buttons["sdRestore"].isEnabled():
                return
            target, _, backup = self._fields()
            try:
                selected = _restore_paths(target, backup)
            except _OPERATION_ERRORS as exc:
                self._show("Obnovenie sa nepodarilo.", str(exc))
                return
            if not self._confirm(
                "Obnoviť zo zálohy", f"Obnoviť súbory zo zálohy?\n{selected[1]}\n\nCieľ\n{selected[0]}",
            ):
                return
            target, _, backup = self._fields()
            self._preview = None
            self._start("Obnovenie zo zálohy", lambda: _restore(target, backup, selected), self._written)

        def _written(self, report, *, guided=False, slovak=False):
            state = "Súbory zapísané a overené." if report.manifest_ok else "Overenie zapísaných súborov zlyhalo."
            if guided and report.manifest_ok:
                item = "Slovenčina" if slovak else "Lekcia"
                state = f"{item} je na karte. Vysuňte ju cez operačný systém."
            details = [f"{len(report.copied)} zapísaných súborov · {len(report.skipped)} bez zmeny"]
            details.extend(_issue_text(issue) for issue in report.issues if not guided or issue.code != "MANIFEST_EXTRA")
            self._show(state, "\n\n".join(details))

    return SdDashboard()


def build_validation_report():
    """Create a report view populated by explicit validation of the selected SD root."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

    class ValidationView(QWidget):
        def __init__(self):
            super().__init__()
            self.setObjectName("validationReport")
            layout = QVBoxLayout(self)
            layout.addWidget(QLabel("Validácia SD karty"))
            self._summary = QLabel("Spustite overenie karty na karte SD karta.")
            self._summary.setObjectName("validationSummary")
            self._summary.setTextFormat(Qt.TextFormat.PlainText)
            self._summary.setWordWrap(True)
            layout.addWidget(self._summary)
            self._tree = QTreeWidget()
            self._tree.setHeaderLabels(("Stav", "Kód", "Súbor / riadok", "Podrobnosť"))
            self._tree.setAccessibleName("Správa o validácii")
            self._tree.setRootIsDecorated(False)
            layout.addWidget(self._tree, 1)
            hardware = QLabel("HARDWARE_VALIDATION_PENDING · Pohyb robota a prehrávanie overte na zariadení.")
            hardware.setWordWrap(True)
            layout.addWidget(hardware)

        def show_report(self, path: Path, report: ValidationReport):
            self._summary.setText(f"{path}\n{_validation_summary(report)}")
            self._tree.clear()
            for issue in report.issues:
                texts = (_SEVERITY[issue.severity], issue.code, _issue_path(issue), issue.message)
                item = QTreeWidgetItem(texts)
                for column, value in enumerate(texts):
                    item.setToolTip(column, value)
                self._tree.addTopLevelItem(item)
            for column in range(3):
                self._tree.resizeColumnToContents(column)

    return ValidationView()
