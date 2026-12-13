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

from .sd_volumes import MountedQuincyCard, has_quincy_layout, mounted_quincy_cards, require_local_export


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
    require_local_export(backup)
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
    writes = write_content_set(
        content, target.root, backup_path=backup.root if backup else None, ignored_root_dirs=ignored_root_dirs,
    )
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
        preview.content, target, dry_run=False, backup_path=preview.backup.root, ignored_root_dirs=ignored,
    )
    return _refresh_manifest(target, previous, report, ignored_root_dirs=ignored)


def _restore_paths(target_text: str, backup_text: str):
    target, backup = _directory(target_text), _directory(backup_text)
    _require_separate(target, backup)
    _require_backup_off_card(target, backup)
    return target, backup, _identity(target), _identity(backup)


def _restore(target_text: str, backup_text: str, selected, snapshot: Path, card: MountedQuincyCard | None) -> WriteReport:
    if _restore_paths(target_text, backup_text) != selected:
        raise ValueError("Cieľ alebo záloha sa zmenili. Znova vyberte priečinky.")
    target, backup, _, _ = selected
    _require_connected(card)
    _require_separate(target, backup, snapshot)
    ignored = _HOST_METADATA if card else frozenset()
    before = _tree_state(target, writable=True, ignored_root_dirs=ignored)
    _safe_directories(backup)
    manifest = read_manifest(backup / MANIFEST_FILENAME)
    _check_destination_layout(target, manifest)
    _create_backup(target_text, str(snapshot), backup_text, ignored_root_dirs=ignored)
    _require_connected(card)
    if (_restore_paths(target_text, backup_text) != selected
            or read_manifest(backup / MANIFEST_FILENAME) != manifest
            or _tree_state(target, writable=True, ignored_root_dirs=ignored) != before
            or read_manifest(snapshot / MANIFEST_FILENAME).entries != before.files.entries):
        raise ValueError("Obsah sa počas zálohovania zmenil. Zopakujte obnovu.")
    previous = _existing_manifest(target)
    report = restore_sd_image(backup, target, overwrite=True, ignored_root_dirs=ignored)
    return _refresh_manifest(target, previous, report, ignored_root_dirs=ignored)


_NESTED_CARDS = ("jacket0/apple00", "fork000/bee0000")
_ZOO_LINE = b"{[P:/zoo0000/S06.snd]"


def _copy_repairs(root: Path) -> tuple[str, ...]:
    """Offer narrowly defined v117 fixes only on a fresh copy."""
    version = root / "Version.txt"
    if not version.is_file():
        return ()
    with version.open("rb") as stream:
        if stream.readline(16).strip() != b"117":
            return ()
    repairs = [name for name in _NESTED_CARDS
               if (root / name / "01.ias").is_file() and not (root / Path(name).name).exists()]
    zoo = root / "zoo0000/01.ias"
    if zoo.is_file() and zoo.stat().st_size < 65536 and _ZOO_LINE in zoo.read_bytes().splitlines():
        repairs.append("zoo0000/01.ias")
    return tuple(repairs)


def _working_copy(target_text: str, backup_text: str, destination: Path, card: MountedQuincyCard | None,
                  *, repairs: tuple[str, ...] = ()):
    target, backup, _, _ = _restore_paths(target_text, backup_text)
    _require_separate(target, backup, destination)
    _require_backup_off_card(target, destination)
    require_local_export(destination.parent)
    _require_connected(card)
    _safe_directories(backup)
    current = _tree_state(target, ignored_root_dirs=_HOST_METADATA if card else frozenset())
    manifest = read_manifest(backup / MANIFEST_FILENAME)
    if manifest_digest(current.files) != manifest_digest(manifest):
        raise ValueError("Vybraná záloha nezodpovedá aktuálnej karte. Vytvorte novú zálohu.")
    with TemporaryDirectory(prefix=".quincy-copy-", dir=destination.parent) as temp:
        staged = Path(temp) / "sd"
        restore_sd_image(backup, staged)
        if manifest_digest(build_manifest(staged)) != manifest_digest(current.files):
            raise ValueError("Obsah pracovnej kópie sa nezhoduje so zálohou.")
        if repairs:
            if repairs != _copy_repairs(staged):
                raise ValueError("Obsah zálohy sa zmenil. Skontrolujte ju znova.")
            for name in repairs:
                path = staged / name
                if name in _NESTED_CARDS:
                    path.rename(staged / path.name)
                else:
                    lines = path.read_bytes().splitlines(keepends=True)
                    path.write_bytes(b"".join(line.replace(_ZOO_LINE, _ZOO_LINE + b"}")
                                              if line.rstrip(b"\r\n") == _ZOO_LINE else line for line in lines))
            if not _validate(staged).ok:
                raise ValueError("Aj po oprave zostali chyby. Zvoľte kópiu bez opráv a pozrite si kontrolu karty.")
        ready = has_quincy_layout(staged)
        staged.rename(destination)
    return ready


def _require_connected(card: MountedQuincyCard | None) -> None:
    if card is not None and card not in mounted_quincy_cards():
        raise ValueError("SD karta bola odpojená alebo vymenená. Vložte ju znova.")


def _prepare_card(root: Path, backup: Path, card: MountedQuincyCard | None) -> ValidationReport:
    _require_connected(card)
    _require_backup_off_card(root, backup)
    _require_separate(root, backup)
    require_local_export(backup)
    ignored = _HOST_METADATA if card else frozenset()
    identity = _identity(root)
    backup.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".zaloha-", dir=backup.parent) as temp:
        staging = Path(temp) / "card"
        _create_backup(str(root), str(staging), "", ignored_root_dirs=ignored)
        _require_connected(card)
        if _identity(root) != identity:
            raise ValueError("Obsah SD karty sa počas zálohovania zmenil. Skúste to znova.")
        staging.rename(backup)
    return _validate(root)


def _issue_path(issue: ValidationIssue) -> str:
    if issue.line_no is None:
        return issue.path
    return f"{issue.path}:{issue.line_no}"


def _issue_message(issue: ValidationIssue) -> str:
    if issue.code == "IAS_SYNTAX" and "missing closing '}'" in issue.message:
        return "Na konci príkazu chýba uzatváracia zátvorka }."
    if issue.code == "IAS_SCAN_TRUNCATED":
        return "Program je veľmi dlhý. Studio skontrolovalo iba prvých 100 000 riadkov."
    if issue.code == "PMD_ANGLE_OUT_OF_DOMAIN":
        return "Uhol motora je mimo bežného rozsahu. Kresbu pred použitím skontrolujte."
    if issue.code == "VERSION_TXT_MISSING":
        return "Chýba súbor s verziou karty. Pri samostatnej lekcii sa použije verzia z karty."
    return issue.message


def _issue_text(issue: ValidationIssue) -> str:
    return f"{_SEVERITY[issue.severity]} · {_issue_path(issue)} · {issue.code}\n{_issue_message(issue)}"


def _card_issues(report: ValidationReport) -> list[str]:
    sounds = [issue.path for issue in report.issues if issue.code == "SND_SAMPLE_RANGE"]
    details = []
    if sounds:
        details.append(
            f"Zvuk môže v robotovi šumieť. Počet nahrávok mimo rozsahu Quincy je {len(sounds)}. "
            "Po overení zálohy vyberte pre slovenskú sadu 117 možnosť Nainštalovať slovenčinu. "
            "Vlastné lekcie preneste znova cez Vybrať lekciu…"
        )
    details.extend(_issue_text(issue) for issue in sorted(report.issues, key=lambda item: item.severity)
                   if issue.code != "SND_SAMPLE_RANGE")
    if sounds:
        details.append("SND_SAMPLE_RANGE · " + "\n".join(sounds))
    return details


def _validation_summary(report: ValidationReport) -> str:
    errors = sum(issue.severity == "error" for issue in report.issues)
    warnings = len(report.issues) - errors
    state = "Overené" if report.ok else "Kontrola zistila chyby"
    return f"{state} · {errors} chýb · {warnings} upozornení"


def build_sd_dashboard(*, on_validate=None, on_simulate=None, on_report=None, slovak_package: Path | None = None):
    """Create the SD tab and expose the same actions to the main menu."""
    from PySide6.QtCore import QStandardPaths, QTimer, Qt, Signal
    from PySide6.QtWidgets import (
        QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
        QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
    )

    local_slovak_package = slovak_package or Path(__file__).resolve().parents[2] / SLOVAK_SD_PACKAGE

    class SdDashboard(QGroupBox):
        actionAvailabilityChanged = Signal(dict)
        cardDetected = Signal()
        statusChanged = Signal(str)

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
            layout.setContentsMargins(20, 20, 20, 18)
            title = QLabel("Pamäťová karta")
            title.setProperty("studioHeading", True)
            layout.addWidget(title)
            label = QLabel("Vložte kartu alebo vyberte jej kópiu v počítači. Studio najprv vytvorí a overí zálohu.")
            label.setWordWrap(True)
            layout.addWidget(label)
            self._card_choice = QComboBox()
            self._card_choice.setAccessibleName("Nájdené SD karty")
            self._card_choice.setObjectName("sdDetectedCards")
            self._card_choice.setVisible(False)
            self._card_choice.activated.connect(self._select_detected_card)
            layout.addWidget(self._card_choice)

            self._form = QFormLayout()
            layout.addLayout(self._form)
            self._target = self._add_path("Karta alebo kópia", "sdTarget", "Vybrať priečinok…", self.choose_target)
            self._target.setReadOnly(True)
            self._target.setPlaceholderText("Vyberte priečinok s obsahom karty Quincy")
            self._open_backup = QPushButton("Otvoriť zálohu", objectName="sdOpenBackup")
            self._open_backup.clicked.connect(self._open_backup_directory)
            self._backup = self._add_path("Záloha", "sdBackup", "Vybrať zálohu…", self._choose_backup, self._open_backup)
            self._backup.setPlaceholderText("Nový priečinok alebo existujúca záloha")
            tools = QHBoxLayout()
            layout.addLayout(tools)
            primary = QHBoxLayout()
            self._choose_lesson_button = QPushButton("Vybrať lekciu…")
            self._choose_lesson_button.setObjectName("sdChooseLesson")
            self._choose_lesson_button.clicked.connect(self._choose_lesson)
            primary.addWidget(self._choose_lesson_button)
            self._install_slovak_button = QPushButton("Nainštalovať slovenčinu")
            self._install_slovak_button.setObjectName("sdInstallSlovak")
            self._install_slovak_button.setToolTip("Skontroluje verziu 117 a pripraví zoznam zmien na potvrdenie.")
            self._install_slovak_button.clicked.connect(self.request_slovak)
            primary.addWidget(self._install_slovak_button)
            self._retry = QPushButton("Zopakovať prípravu karty")
            self._retry.setVisible(False)
            self._retry.clicked.connect(self._retry_prepare)
            primary.addWidget(self._retry)
            layout.addLayout(primary)
            self._pending_lesson = QPushButton(objectName="sdPendingLesson")
            self._pending_lesson.hide()
            self._pending_lesson.clicked.connect(lambda: self.prepare_lesson(self._pending_package))
            layout.addWidget(self._pending_lesson)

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
            self._source = self._add_path("Obsah na pridanie", "sdSource", "Vybrať obsah…", self._choose_source)
            actions = QHBoxLayout()
            manual_layout.addLayout(actions)
            buttons = (
                ("Vytvoriť zálohu", "sdBackupCreate", self.run_backup),
                ("Pracovať na kópii…", "sdWorkingCopy", self._make_working_copy),
                ("Overiť kartu", "sdValidate", self.run_validation),
                ("Skontrolovať zmeny", "sdPreview", self.run_preview),
                ("Zapísať na kartu", "sdWrite", self.run_write),
                ("Obnoviť zo zálohy", "sdRestore", self.run_restore),
                ("Otvoriť v simulátore", "sdSimulate", self._open_simulator),
            )
            self._buttons = {}
            for text, name, action in buttons:
                button = QPushButton(text)
                button.setObjectName(name)
                button.clicked.connect(action)
                if name == "sdWrite":
                    primary.addWidget(button)
                elif name in {"sdPreview", "sdRestore"}:
                    actions.addWidget(button)
                else:
                    tools.addWidget(button)
                self._buttons[name] = button
            self._buttons["sdWrite"].setToolTip(
                "Zápis vyžaduje overenú zálohu aktuálnej karty a úspešný skúšobný zápis."
            )
            self._install_slovak_button.setProperty("studioPrimary", True)
            self._buttons["sdBackupCreate"].setProperty("studioPrimary", True)
            self._buttons["sdWorkingCopy"].setToolTip(
                "Vytvorí nový priečinok z overenej zálohy a prepne ďalšie operácie na túto kópiu."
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

        def _add_path(self, title, name, button_text, action, extra=None):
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
            if extra is not None:
                row.addWidget(extra)
            self._form.addRow(title, row)
            self._editors.extend((field, browse))
            return field

        def _fields(self):
            return tuple(field.text().strip() for field in (self._target, self._source, self._backup))

        def _show(self, status, details=""):
            self._status.setText(status)
            self.statusChanged.emit(status)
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
            self._pending_lesson.setEnabled(idle and self._ready)
            self._install_slovak_button.setEnabled(idle and self._ready)
            has_backup = backup and (Path(self._backup.text()).expanduser() / MANIFEST_FILENAME).is_file()
            self._open_backup.setEnabled(idle and has_backup)
            self._card_choice.setEnabled(idle)
            self._retry.setEnabled(idle)
            card_writable = self._card is None or not self._card.read_only
            for editor in self._editors:
                editor.setEnabled(idle)
            enabled = {
                "sdBackupCreate": target and backup,
                "sdWorkingCopy": target and has_backup,
                "sdValidate": target,
                "sdPreview": target and source,
                "sdWrite": card_writable and self._preview is not None and self._preview.can_write,
                "sdRestore": card_writable and target and has_backup,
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
            if self.sender() is self._target:
                self._ready = False
                self._retry.setVisible(False)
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
            self._choosing = True
            try:
                path = QFileDialog.getExistingDirectory(self, "Vyberte kartu alebo jej kópiu", self._target.text())
            finally:
                self._choosing = False
            if not path:
                return
            try:
                root = _directory(path)
                card = next((item for item in mounted_quincy_cards() if item.root == root), None)
                quincy = has_quincy_layout(root)
                self._forget_card()
                self._card_choice.setCurrentIndex(self._cards.index(card) + 1 if card in self._cards else 0)
                if card or (quincy and not (root / MANIFEST_FILENAME).exists()):
                    self._begin_prepare(card, root)
                    return
                self._target.setText(str(root))
                self._backup.setText(str(self._new_backup_path()))
            except _OPERATION_ERRORS as exc:
                self._show("Priečinok sa nepodarilo otvoriť.", str(exc))
                return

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
            self._card_choice.addItem("Pripojené karty a obrazy")
            for card in cards:
                label = f"Obraz karty · {card.root}" if card.is_disk_image else f"SD karta · {card.root}"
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
                self._show("Vyberte kartu alebo jej kópiu.")
            elif self._cards[index - 1] != self._card:
                self._forget_card()
                self._begin_prepare(self._cards[index - 1])

        def _retry_prepare(self):
            if self._target.text():
                self._begin_prepare(self._card, Path(self._target.text()))

        def _new_backup_path(self):
            location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
            if not location:
                raise ValueError("Počítač neposkytol priečinok na zálohu.")
            name = self._backup_name(self._target.text()) + "-" + uuid4().hex[:8]
            return Path(location) / "backups" / name

        def _begin_prepare(self, card, root=None):
            if root is None:
                root = card.root
            self._card = card
            self._ready = False
            self._target.setText(str(root))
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
                if on_report is not None:
                    on_report(root, report)
                self._ready = card is None or not card.read_only
                self._retry.setVisible(False)
                if not self._ready:
                    state = "Záloha je uložená. SD karta je chránená proti zápisu."
                elif not report.ok:
                    state = "Záloha je uložená. Kontrola našla chyby v pôvodnom obsahu karty."
                elif card is None:
                    state = "Kópia v počítači je pripravená. Vyberte lekciu alebo nainštalujte slovenčinu."
                else:
                    state = "SD karta je pripravená. Vyberte lekciu alebo nainštalujte slovenčinu."
                target_label = "Kontrolovaná karta"
                if card is None:
                    target_label = "Kontrolovaný priečinok"
                elif card.is_disk_image:
                    target_label = "Kontrolovaný obraz karty"
                details = [f"{target_label}: {root}", f"Overená záloha: {backup}", _validation_summary(report)]
                details.extend(_card_issues(report))
                self._show(state, "\n".join(details))

            self._start("Kontrola a zálohovanie SD karty", lambda: _prepare_card(root, backup, card), prepared)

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
            self.prepare_lesson(Path(filename))

        def prepare_lesson(self, package):
            """Preview an exported lesson with the same checks as a file selection."""
            if not self._choose_lesson_button.isEnabled():
                self._pending_package = package
                self._pending_lesson.setText(f"Po výbere karty pripraviť lekciu {package.parent.name}")
                self._pending_lesson.setToolTip(str(package))
                self._pending_lesson.show()
                return
            self._pending_lesson.hide()
            self._prepare_package(package, package.parent.name if package.name == "lekcia.quincy" else package.stem,
                                  slovak=False)

        def _prepare_package(self, package, name, *, slovak):
            card = self._card
            root = Path(self._target.text())
            ignored = _HOST_METADATA if card else frozenset()
            backup = Path(self._backup.text()) if self._backup.text() else None
            try:
                destination = self._new_package_stage()
                fallback = self._new_backup_path()
            except _OPERATION_ERRORS as exc:
                self._show("Príprava obsahu zlyhala.", str(exc))
                return

            def make_preview():
                _require_connected(card)
                selected = backup
                if selected is None or not (selected / MANIFEST_FILENAME).is_file() or (
                    manifest_digest(_tree_state(selected).files)
                    != manifest_digest(_tree_state(root, ignored_root_dirs=ignored).files)
                ):
                    _prepare_card(root, fallback, card)
                    selected = fallback
                if slovak:
                    validation = stage_slovak_update(package, selected, destination)
                else:
                    stage_sd_lesson(package, destination)
                    validation = None
                preview = _build_preview(
                    str(root), str(destination), str(selected), ignored_root_dirs=ignored,
                    resulting_card_validation=validation,
                )
                _require_connected(card)
                return preview

            self._start(
                "Kontrola kompatibility so slovenčinou" if slovak else "Príprava lekcie", make_preview,
                lambda preview: self._review_package_preview(preview, destination, name, slovak=slovak),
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
                self._refresh()
                self.run_write()

        def request_slovak(self):
            """Offer the local update and explain each unmet prerequisite."""
            if self._job is not None:
                self._status.setText("Po dokončení kontroly kliknite na Nainštalovať slovenčinu.")
                return
            if not local_slovak_package.is_file():
                self._show("V tejto inštalácii chýba slovenská sada.",
                           f"Otvorte úplné Quincy Studio SK so slovenskou sadou pre verziu 117.\n{local_slovak_package}")
                return
            if not self._ready:
                if self._card is not None and self._card.read_only:
                    self._show("Karta je chránená proti zápisu. Vytvorte pracovnú kópiu.")
                else:
                    self._show("Vyberte kartu alebo jej kópiu, potom kliknite na Nainštalovať slovenčinu.",
                               "Sada je určená pre anglický obsah Quincy 117. Pred zápisom skontrolujeme zálohu.")
                return
            self._prepare_package(local_slovak_package, "Slovenčina", slovak=True)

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

        def _open_backup_directory(self):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            folder = self._backup.text()
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(folder)):
                self._show("Priečinok sa nedá otvoriť.", folder)

        def _open_simulator(self):
            try:
                root = _directory(self._fields()[0])
            except _OPERATION_ERRORS as exc:
                self._show("SD kartu sa nepodarilo otvoriť.", str(exc))
            else:
                on_simulate(root)

        def _make_working_copy(self):
            self._choosing = True
            try:
                parent = QFileDialog.getExistingDirectory(self, "Kam uložiť pracovnú kópiu karty?")
            finally:
                self._choosing = False
            if not parent:
                return
            target, _, backup = self._fields()
            card = self._card
            dest = Path(parent).resolve() / (self._backup_name("Quincy") + "-" + uuid4().hex[:8])

            try:
                repairs = _copy_repairs(Path(backup))
            except OSError as exc:
                self._show("Zálohu sa nepodarilo prečítať.", str(exc))
                return
            if repairs:
                self._choosing = True
                try:
                    if not self._confirm(
                        "Opraviť pracovnú kópiu",
                        "Opraviť umiestnenie kartičiek alebo chýbajúcu zátvorku len v novej kópii?\n"
                        + "\n".join(repairs) + "\n\nOriginál a záloha zostanú bez zmeny. "
                        "Pri voľbe Nie sa vytvorí presná kópia.",
                    ):
                        repairs = ()
                finally:
                    self._choosing = False

            def activate(ready):
                self._forget_card()
                self._card_choice.setCurrentIndex(0)
                if repairs:
                    self._begin_prepare(None, dest)
                    return
                self._target.setText(str(dest))
                self._backup.setText(backup)
                self._ready = ready
                self._show("Pracujete na kópii v počítači.", f"Ďalšie zmeny sa uložia do priečinka\n{dest}")

            self._start("Vytvorenie pracovnej kópie", lambda: _working_copy(
                target, backup, dest, card, repairs=repairs,
            ), activate)

        def run_backup(self):
            if not self._buttons["sdBackupCreate"].isEnabled():
                return
            self._preview = None
            target, source, backup = self._fields()
            card = self._card
            ignored = _HOST_METADATA if card else frozenset()

            def create():
                _require_connected(card)
                path = Path(backup).expanduser()
                if path.is_dir():
                    parent = path.parent if (path / MANIFEST_FILENAME).exists() else path
                    path = parent / (self._backup_name(target) + "-" + uuid4().hex[:8])
                report = _create_backup(target, str(path), source, ignored_root_dirs=ignored)
                _require_connected(card)
                return report

            def created(report):
                self._backup.setText(str(report.backup_path))
                self._show("Záloha vytvorená a overená.", f"{report.backup_path}\n{len(report.copied)} súborov · SHA-256")

            self._start("Vytvorenie zálohy", create, created)

        def run_validation(self):
            if not self._buttons["sdValidate"].isEnabled():
                return
            target = self._fields()[0]

            def validated(result):
                path, report = result
                self._show(_validation_summary(report), "\n\n".join(_card_issues(report)))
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
            overwritten = sum(name in preview.target.files.entries for name in preview.writes.copied)
            target_kind = "Priečinok" if card is None else ("Obraz karty" if card.is_disk_image else "Fyzická SD karta")
            self._choosing = True
            try:
                approved = self._confirm(
                    "Zapísať na SD kartu",
                    f"{lesson}Potvrdiť zápis?\n{target_kind}\n{preview.target.root}\n\n"
                    f"Nové súbory · {len(preview.writes.copied) - overwritten}\nPrepísané súbory · {overwritten}"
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
                lambda result: self._written(result, guided=bool(lesson), slovak=slovak),
            )

        def run_restore(self):
            if not self._buttons["sdRestore"].isEnabled():
                return
            target, _, backup = self._fields()
            try:
                selected = _restore_paths(target, backup)
                snapshot = self._new_backup_path()
                card = self._card
            except _OPERATION_ERRORS as exc:
                self._show("Obnovenie sa nepodarilo.", str(exc))
                return
            self._choosing = True
            try:
                approved = self._confirm(
                    "Obnoviť zo zálohy", f"Obnoviť súbory zo zálohy?\n{selected[1]}\n\nCieľ\n{selected[0]}"
                    f"\n\nNovšie súbory, ktoré v zálohe nie sú, zostanú v cieli."
                    f"\nPred obnovou sa vytvorí záloha aktuálneho stavu.\n{snapshot}",
                )
            finally:
                self._choosing = False
            if not approved:
                return
            target, _, backup = self._fields()
            self._preview = None

            def restored(report):
                self._written(report)
                self._details.appendPlainText(f"Záloha pred obnovou\n{snapshot}")

            self._start("Obnovenie zo zálohy", lambda: _restore(target, backup, selected, snapshot, card), restored)

        def _written(self, report, *, guided=False, slovak=False):
            state = "Súbory zapísané a overené." if report.manifest_ok else "Overenie zapísaných súborov zlyhalo."
            if guided and report.manifest_ok:
                item = "Slovenčina" if slovak else "Lekcia"
                if self._card is None:
                    state = f"{item} je uložená a overená v pracovnej kópii."
                else:
                    state = f"{item} je na karte. Vysuňte ju cez operačný systém."
            details = [f"{len(report.copied)} zapísaných súborov · {len(report.skipped)} bez zmeny"]
            details.append(f"Cieľ\n{self._target.text()}")
            details.extend(_issue_text(issue) for issue in report.issues if issue.code != "MANIFEST_EXTRA")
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
            self._summary = QLabel("V časti Pamäťová karta vyberte priečinok a kliknite na Overiť kartu.")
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
                texts = (_SEVERITY[issue.severity], issue.code, _issue_path(issue), _issue_message(issue))
                item = QTreeWidgetItem(texts)
                for column, value in enumerate(texts):
                    item.setToolTip(column, value)
                self._tree.addTopLevelItem(item)
            for column in range(3):
                self._tree.resizeColumnToContents(column)

    return ValidationView()
