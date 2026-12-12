"""The ``.quincy`` portable package format: a versioned, integrity-checked ZIP
transport over staged content, shareable between Quincy Studio and Mobile.

A package holds every staged file at its SD-root-relative posix path, plus:

- ``manifest.json``   -- format version, id, title, language, file count, time
- ``license.json``    -- provenance/terms sidecar (ADR-007/010/011)
- ``integrity.sha256``-- ``{relpath: sha256hex}`` of every content file
- ``source/projects.v1.json`` -- optional editable projects, covered by integrity

``.quincy`` is a transport/distribution layer over the existing build outputs;
it does not replace ``ContentProject``/``build_content`` -- it packages their
results plus the editable source so a package is not a one-way export.
"""
from __future__ import annotations

import hashlib
import json
import stat
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from quincy_studio.content.models import ContentProject

from .quincy_source import SOURCE_MEMBER, decode_projects, encode_projects, validate_staged_projects

_FORMAT_VERSION = "1.0"
_METADATA = frozenset({"manifest.json", "license.json", "integrity.sha256"})
_DEFAULT_LICENSE = {"license": "see assets", "provenance": "user-authored"}
_ZIP_ERRORS = (OSError, RuntimeError, ValueError, EOFError, zlib.error, zipfile.BadZipFile)
_DEVICE_NAMES = frozenset({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}) | frozenset(
    f"{prefix}{number}" for prefix in ("COM", "LPT") for number in "123456789¹²³"
)


class PackageIntegrityError(ValueError):
    """A ``.quincy`` file's metadata is missing or corrupt; do not trust it."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _check_member_paths(archive: zipfile.ZipFile) -> None:
    paths: dict[str, str] = {}
    files = {info.filename.casefold() for info in archive.infolist()}
    for info in archive.infolist():
        name = info.filename
        parts = name.split("/")
        kind = stat.S_IFMT(info.external_attr >> 16)
        if (
            name != info.orig_filename or info.is_dir() or info.external_attr & 0x10
            or kind not in (0, stat.S_IFREG)
            or any(c in '\\:*?"<>|' or ord(c) < 32 or ord(c) == 127 for c in name)
            or any(
                not part or part[-1] in " ." or part.partition(".")[0].rstrip(" ").upper() in _DEVICE_NAMES
                for part in parts
            )
        ):
            raise PackageIntegrityError(f"unsafe archive member {name!r}")
        for index in range(1, len(parts) + 1):
            path = "/".join(parts[:index])
            key = path.casefold()
            if paths.setdefault(key, path) != path or (index < len(parts) and key in files):
                raise PackageIntegrityError(f"colliding archive member {name!r}")


@dataclass(frozen=True, slots=True)
class QuincyPackage:
    """An unpacked ``.quincy`` record (reads its zip lazily for verification)."""

    path: Path
    manifest: dict
    license: dict
    _integrity: dict

    def names(self) -> list[str]:
        """Content file paths (SD-root-relative), excluding package metadata."""
        with zipfile.ZipFile(self.path) as z:
            return sorted(n for n in z.namelist() if n not in _METADATA)

    def verify_integrity(self) -> bool:
        """True iff every recorded content file matches its recorded sha256.

        Returns False (never raises) when the integrity record is missing,
        a recorded file is absent, or any byte differs -- a corrupt or
        tampered package must never be trusted silently.
        """
        try:
            with self.verified_archive():
                return True
        except PackageIntegrityError:
            return False

    @contextmanager
    def verified_archive(self) -> Iterator[zipfile.ZipFile]:
        """Keep the verified ZIP handle open for reads of portable regular files."""
        try:
            archive = zipfile.ZipFile(self.path)
        except _ZIP_ERRORS as exc:
            raise PackageIntegrityError(f"{self.path}: {exc}") from exc
        with archive:
            try:
                _check_member_paths(archive)
                if not self._verified(archive):
                    raise ValueError("package integrity verification failed")
            except _ZIP_ERRORS as exc:
                raise PackageIntegrityError(f"{self.path}: {exc}") from exc
            yield archive

    def _verified(self, archive: zipfile.ZipFile) -> bool:
        names = archive.namelist()
        content_present = set(names) - _METADATA
        if not self._integrity or len(names) != len(set(names)) or content_present != set(self._integrity):
            return False
        for rel, expected in self._integrity.items():
            with archive.open(rel) as content:
                if hashlib.file_digest(content, "sha256").hexdigest() != expected:
                    return False
        return True

    def _read_editable(self) -> tuple[bytes | None, tuple[ContentProject, ...]]:
        try:
            with self.verified_archive() as archive:
                if SOURCE_MEMBER not in archive.namelist():
                    return None, ()
                source = archive.read(SOURCE_MEMBER)
                projects = decode_projects(source)
                validate_staged_projects(projects, archive.read, language=self.manifest.get("language"))
                return source, projects
        except PackageIntegrityError:
            raise
        except _ZIP_ERRORS as exc:
            raise PackageIntegrityError(f"{self.path}: {exc}") from exc

    def editable_source(self) -> bytes | None:
        """Return verified source JSON, or None for a source-less package."""
        return self._read_editable()[0]

    def projects(self) -> tuple[ContentProject, ...]:
        """Rehydrate the checked editable projects from the package."""
        return self._read_editable()[1]


def pack(
    source_dir: Path,
    dest: Path,
    *,
    title: str,
    language: str = "sk",
    license: dict | None = None,
    version: str = _FORMAT_VERSION,
    projects: Iterable[ContentProject] = (),
) -> Path:
    """Package a staged content directory into a ``.quincy`` ZIP at ``dest``."""
    source_dir, dest = Path(source_dir), Path(dest)
    if not source_dir.is_dir():
        raise NotADirectoryError(f".quincy pack source is not a directory: {source_dir}")

    content: dict[str, bytes] = {}
    for path in sorted(source_dir.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"staged package contains a symbolic link: {path}")
        if path.is_file():
            content[path.relative_to(source_dir).as_posix()] = path.read_bytes()
    if _METADATA.intersection(content) or SOURCE_MEMBER in content:
        raise ValueError("staged package uses reserved package metadata names")
    projects = tuple(projects)
    if projects:
        source = encode_projects(projects)
        validate_staged_projects(decode_projects(source), content.__getitem__, language=language)
        content[SOURCE_MEMBER] = source
    integrity = {rel: _sha256(data) for rel, data in content.items()}

    created = datetime.now(timezone.utc).isoformat()
    manifest = {
        "format_version": version,
        "id": _sha256(f"{title}{language}{created}".encode())[:12],
        "title": title,
        "language": language,
        "file_count": len(content),
        "created_utc": created,
    }
    lic = dict(license) if license is not None else dict(_DEFAULT_LICENSE)

    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in sorted(content):
            z.writestr(rel, content[rel])
        z.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        z.writestr("license.json", json.dumps(lic, indent=2, ensure_ascii=False))
        z.writestr(
            "integrity.sha256",
            json.dumps(integrity, indent=2, ensure_ascii=False, sort_keys=True),
        )
    return dest


def unpack(path: Path) -> QuincyPackage:
    """Read a ``.quincy`` file into a :class:`QuincyPackage` record."""
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            manifest_raw = z.read("manifest.json") if "manifest.json" in names else b"{}"
            license_raw = z.read("license.json") if "license.json" in names else b"{}"
            integrity_raw = z.read("integrity.sha256") if "integrity.sha256" in names else None
        manifest = json.loads(manifest_raw)
        lic = json.loads(license_raw)
        integrity = json.loads(integrity_raw) if integrity_raw is not None else {}
        if not all(isinstance(item, dict) for item in (manifest, lic, integrity)):
            raise ValueError("expected metadata JSON objects")
    except _ZIP_ERRORS as exc:
        raise PackageIntegrityError(f"{path}: corrupt .quincy metadata: {exc}") from exc
    return QuincyPackage(
        path=path,
        manifest=manifest,
        license=lic,
        _integrity=integrity,
    )


__all__ = ["QuincyPackage", "PackageIntegrityError", "pack", "unpack", "_FORMAT_VERSION"]
