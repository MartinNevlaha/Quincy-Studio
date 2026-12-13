"""Safe SD-image operations: scan, backup, restore and gated writes.

Writes are dry-run by default, never delete existing files, and refuse to
apply without a backup verified against the current destination state.
"""

from __future__ import annotations

import hashlib
import shutil
from dataclasses import replace
from pathlib import Path

from .errors import QuincyError
from .manifest import (
    MANIFEST_FILENAME,
    ManifestError,
    build_manifest,
    manifest_digest,
    read_manifest,
    verify_manifest,
    write_manifest,
)
from .models import ContentSet, Manifest, SdImage, ValidationIssue, ValidationReport, WriteReport


class SdImageError(QuincyError):
    """A safety gate failed or an SD operation could not be verified."""

    def __init__(self, path: str | Path | None, detail: str) -> None:
        self.path = str(path) if path is not None else None
        self.detail = detail
        super().__init__(f"{self.path or '<sd image>'}: {detail}")


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _summarize(report: ValidationReport) -> str:
    return "; ".join(
        f"{issue.code}@{issue.path}: {issue.message}" for issue in report.issues[:5]
    ) or "no details"


def scan_sd_image(root: Path) -> SdImage:
    """Inventory an SD root; language comes from an existing manifest or is None."""
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(f"SD image root is not a directory: {root}")
    manifest_path = root / MANIFEST_FILENAME
    language = read_manifest(manifest_path).language if manifest_path.is_file() else None
    return SdImage(root, language, build_manifest(root).entries)


def _clear_previous_backup(destination: Path) -> None:
    """Remove only files recorded by the old backup manifest.

    Files an operator placed in the destination that are not part of the old
    backup are left intact. Manifest paths are strictly validated on read, so
    ``destination / relative`` cannot escape the destination tree.
    """
    manifest_path = destination / MANIFEST_FILENAME
    if not manifest_path.is_file():
        return
    try:
        manifest = read_manifest(manifest_path)
    except ManifestError:
        return
    for relative in manifest.entries:
        target = destination / relative
        if target.is_file():
            target.unlink()
    for directory in sorted(
        (path for path in destination.rglob("*") if path.is_dir()), reverse=True
    ):
        try:
            directory.rmdir()
        except OSError:
            pass


def backup_sd_image(
    root: Path, destination: Path, *, overwrite: bool = False,
    ignored_root_dirs: frozenset[str] = frozenset(),
) -> WriteReport:
    """Copy every file byte-for-byte and write a verified SHA-256 manifest."""
    root, destination = Path(root), Path(destination)
    if not root.is_dir():
        raise NotADirectoryError(f"backup source is not a directory: {root}")
    if root.resolve().is_relative_to(destination.resolve()) or destination.resolve().is_relative_to(root.resolve()):
        raise SdImageError(destination, "backup and source directories must be separate")
    manifest = build_manifest(root, ignored_root_dirs=ignored_root_dirs)
    if destination.exists():
        if not overwrite:
            raise FileExistsError(f"backup destination already exists: {destination}")
        if not destination.is_dir():
            raise NotADirectoryError(f"backup destination is not a directory: {destination}")
        _clear_previous_backup(destination)
    else:
        destination.mkdir(parents=True)
    copied: list[str] = []
    for relative in manifest.entries:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / relative, target)
        copied.append(relative)
    report = verify_manifest(destination, manifest)
    if not report.ok:
        raise SdImageError(destination, f"backup verification failed: {_summarize(report)}")
    if build_manifest(root, ignored_root_dirs=ignored_root_dirs).entries != manifest.entries:
        raise SdImageError(root, "backup verification failed: source changed during copy")
    write_manifest(manifest, destination / MANIFEST_FILENAME)
    return WriteReport(tuple(sorted(copied)), (), destination, True, ())


def restore_sd_image(
    backup: Path, destination: Path, *, overwrite: bool = False,
    ignored_root_dirs: frozenset[str] = frozenset(),
) -> WriteReport:
    """Restore backed-up files; never delete files that are not in the backup."""
    backup, destination = Path(backup), Path(destination)
    manifest_path = backup / MANIFEST_FILENAME
    if not manifest_path.is_file():
        raise SdImageError(backup, "backup manifest is missing; refusing to restore")
    manifest = read_manifest(manifest_path)
    source_report = verify_manifest(backup, manifest)
    if not source_report.ok:
        raise SdImageError(backup, f"backup verification failed: {_summarize(source_report)}")
    if ignored_root_dirs:
        manifest = replace(manifest, entries={
            name: entry for name, entry in manifest.entries.items()
            if Path(name).parts[0].casefold() not in ignored_root_dirs
        })
    if destination.exists() and not destination.is_dir():
        raise NotADirectoryError(f"restore destination is not a directory: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    skipped: list[str] = []
    for relative, entry in sorted(manifest.entries.items()):
        target = destination / relative
        if target.exists() and not overwrite:
            raise FileExistsError(f"restore target already exists: {target} (use overwrite=True)")
        if target.is_file() and _sha256(target) == entry.sha256:
            skipped.append(relative)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup / relative, target)
        copied.append(relative)
    final = verify_manifest(destination, manifest)
    if not final.ok:
        raise SdImageError(destination, f"restore verification failed: {_summarize(final)}")
    return WriteReport(tuple(copied), tuple(skipped), backup, True, ())


def _verify_backup(
    backup_path: Path, destination: Path, ignored_root_dirs: frozenset[str],
) -> tuple[bool, str]:
    if (backup_path.resolve().is_relative_to(destination.resolve())
            or destination.resolve().is_relative_to(backup_path.resolve())):
        return False, "backup and destination directories must be separate"
    manifest_path = backup_path / MANIFEST_FILENAME
    if not manifest_path.is_file():
        return False, f"no verified backup at {backup_path}: manifest missing"
    try:
        manifest = read_manifest(manifest_path)
    except ManifestError as exc:
        return False, f"backup manifest unreadable: {exc}"
    report = verify_manifest(backup_path, manifest)
    if not report.ok:
        return False, f"backup contents differ from its manifest: {_summarize(report)}"
    if destination.is_dir():
        current = build_manifest(destination, ignored_root_dirs=ignored_root_dirs)
        if manifest_digest(current) != manifest_digest(manifest):
            return False, "destination changed since backup"
    elif manifest.entries:
        return False, f"destination {destination} is missing; cannot verify backup"
    return True, ""


def _resolve_source(source: ContentSet | Path) -> tuple[Path, Manifest]:
    if isinstance(source, ContentSet):
        return source.staging_root, source.manifest
    staging = Path(source)
    manifest_path = staging / MANIFEST_FILENAME
    if manifest_path.is_file():
        return staging, read_manifest(manifest_path)
    return staging, build_manifest(staging)


def _plan_writes(staging: Path, manifest: Manifest, destination: Path) -> tuple[list[str], list[str]]:
    to_copy: list[str] = []
    skipped: list[str] = []
    for relative in sorted(manifest.entries):
        target = destination / relative
        if target.is_file() and _sha256(target) == manifest.entries[relative].sha256:
            skipped.append(relative)
        else:
            to_copy.append(relative)
    return to_copy, skipped


def write_content_set(
    source: ContentSet | Path,
    destination: Path,
    *,
    dry_run: bool = True,
    backup_path: Path | None = None,
    allow_unverified: bool = False,
    ignored_root_dirs: frozenset[str] = frozenset(),
) -> WriteReport:
    """Copy staging content to a card; dry-run first, verify after, never delete.

    ``allow_unverified`` is an escape hatch for tests and trusted tooling;
    production callers must supply a backup verified against ``destination``.
    """
    staging, manifest = _resolve_source(source)
    destination = Path(destination)
    source_report = verify_manifest(staging, manifest)
    if not source_report.ok:
        raise SdImageError(staging, f"source manifest verification failed: {_summarize(source_report)}")
    issues: list[ValidationIssue] = []
    backup_ok = True
    if not allow_unverified:
        if backup_path is None:
            if dry_run:
                issues.append(ValidationIssue(
                    "warning", "WRITE_NO_BACKUP", str(destination),
                    "no backup supplied; an apply run will be refused",
                ))
            else:
                raise SdImageError(
                    destination,
                    "refusing to write: no verified backup supplied (run backup first)",
                )
        else:
            backup_ok, reason = _verify_backup(Path(backup_path), destination, ignored_root_dirs)
            if not backup_ok:
                if dry_run:
                    issues.append(ValidationIssue(
                        "warning", "BACKUP_UNVERIFIED", str(backup_path), reason
                    ))
                else:
                    raise SdImageError(destination, f"refusing to write: {reason}")
    to_copy, skipped = _plan_writes(staging, manifest, destination)
    if any(Path(name).parts[0].casefold() in ignored_root_dirs for name in to_copy):
        raise SdImageError(destination, "cannot modify excluded system folders")
    reported_backup = Path(backup_path) if backup_path is not None else None
    if dry_run:
        return WriteReport(tuple(to_copy), tuple(skipped), reported_backup, backup_ok, tuple(issues))
    for relative in to_copy:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(staging / relative, target)
    final = verify_manifest(destination, manifest)
    issues.extend(final.issues)
    return WriteReport(tuple(to_copy), tuple(skipped), reported_backup, final.ok, tuple(issues))
