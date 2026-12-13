"""Deterministic SHA-256 manifests for SD-card content trees.

Paths are POSIX and root-relative, case is preserved verbatim (``.pmd`` and
``.PMD`` are distinct entries), and no timestamps enter the digest.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath

from .errors import QuincyError
from .models import Manifest, ManifestEntry, ValidationIssue, ValidationReport

MANIFEST_FILENAME = "manifest.json"
SD_HOST_METADATA_DIRS = frozenset({
    "system volume information", "$recycle.bin", ".spotlight-v100", ".fseventsd", ".trashes",
})
_SCHEMA_VERSION = 1
_KINDS = {".ias": "ias", ".pmd": "pmd", ".snd": "snd", ".txt": "txt", ".json": "json"}
_HEX = frozenset("0123456789abcdefABCDEF")
_KIND_VALUES = frozenset({"ias", "pmd", "snd", "txt", "json", "other"})


class ManifestError(QuincyError):
    """A manifest file is missing, malformed or internally inconsistent."""

    def __init__(self, path: str | Path, detail: str) -> None:
        self.path = str(path)
        self.detail = detail
        super().__init__(f"{self.path}: {detail}")


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _kind(path: Path) -> str:
    return _KINDS.get(path.suffix.lower(), "other")


def _payload(manifest: Manifest) -> dict:
    return {
        "schema_version": manifest.schema_version,
        "language": manifest.language,
        "generated_by": manifest.generated_by,
        "entries": {
            relative: {
                "path": entry.path,
                "size": entry.size,
                "sha256": entry.sha256,
                "kind": entry.kind,
                "metadata": dict(entry.metadata),
            }
            for relative, entry in sorted(manifest.entries.items())
        },
    }


def _walk_files(root: Path, ignored_root_dirs: frozenset[str] = frozenset()):
    if not ignored_root_dirs:
        yield from (path for path in root.rglob("*") if path.is_file())
        return
    for entry in root.iterdir():
        if entry.is_file():
            yield entry
        elif entry.name.casefold() not in ignored_root_dirs and entry.is_dir():
            yield from (path for path in entry.rglob("*") if path.is_file())


def build_manifest(
    root: Path, *, language: str = "sk", generated_by: str = "quincy-studio",
    ignored_root_dirs: frozenset[str] = frozenset(),
) -> Manifest:
    """Hash the files under ``root``, excluding its manifest and any selected OS folders."""
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(f"manifest root is not a directory: {root}")
    entries: dict[str, ManifestEntry] = {}
    for path in sorted(_walk_files(root, ignored_root_dirs)):
        relative = path.relative_to(root).as_posix()
        if relative == MANIFEST_FILENAME:
            continue
        entries[relative] = ManifestEntry(
            relative, path.stat().st_size, _sha256(path), _kind(path)
        )
    return Manifest(_SCHEMA_VERSION, language, generated_by, entries)


def manifest_digest(manifest: Manifest) -> str:
    """SHA-256 of canonical entry path/size/hash/kind; metadata/labels are ignored."""
    content = {
        relative: {
            "path": entry.path,
            "size": entry.size,
            "sha256": entry.sha256,
            "kind": entry.kind,
        }
        for relative, entry in sorted(manifest.entries.items())
    }
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def write_manifest(manifest_or_root: Manifest | Path, path_or_manifest: Path | Manifest) -> None:
    """Write deterministic JSON (sorted keys, indent 2, trailing LF).

    Accepts ``write_manifest(manifest, path)`` and the root-first form
    ``write_manifest(root, manifest)`` which writes ``root/manifest.json``.
    """
    if isinstance(manifest_or_root, Manifest):
        if not isinstance(path_or_manifest, (str, Path)):
            raise TypeError("write_manifest(manifest, path): path must be a filesystem path")
        manifest, path = manifest_or_root, Path(path_or_manifest)
    else:
        if not isinstance(path_or_manifest, Manifest):
            raise TypeError("write_manifest(root, manifest): second argument must be a Manifest")
        manifest, path = path_or_manifest, Path(manifest_or_root) / MANIFEST_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_payload(manifest), sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")


def _read_entry(path: Path, relative: str, raw: object) -> ManifestEntry:
    where = f"entry {relative!r}"
    if not isinstance(raw, dict):
        raise ManifestError(path, f"malformed manifest: {where} must be an object")
    if raw.get("path") != relative or not isinstance(relative, str) or not relative:
        raise ManifestError(path, f"malformed manifest: {where} has inconsistent path")
    if (
        relative.startswith("/")
        or "\\" in relative
        or ".." in relative.split("/")
        or os.path.isabs(relative)
        or PurePosixPath(relative).anchor
        or PureWindowsPath(relative).drive
        or PureWindowsPath(relative).anchor
    ):
        raise ManifestError(path, f"malformed manifest: unsafe relative path {relative!r}")
    size = raw.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise ManifestError(path, f"malformed manifest: {where} has invalid size")
    digest = raw.get("sha256")
    if not isinstance(digest, str) or len(digest) != 64 or any(char not in _HEX for char in digest):
        raise ManifestError(path, f"malformed manifest: {where} has invalid sha256")
    kind = raw.get("kind")
    if kind not in _KIND_VALUES:
        raise ManifestError(path, f"malformed manifest: {where} has invalid kind")
    metadata = raw.get("metadata", {})
    if not isinstance(metadata, dict) or any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in metadata.items()
    ):
        raise ManifestError(path, f"malformed manifest: {where} has invalid metadata")
    return ManifestEntry(relative, size, digest, kind, dict(metadata))


def read_manifest(path: Path) -> Manifest:
    """Parse and strictly validate a manifest file, with contextual errors."""
    path = Path(path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ManifestError(path, "manifest file does not exist") from None
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestError(path, f"malformed JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ManifestError(path, "malformed manifest: top level must be an object")
    version = payload.get("schema_version")
    if version != _SCHEMA_VERSION or isinstance(version, bool):
        raise ManifestError(path, f"unsupported manifest schema version: {version!r}")
    raw_entries = payload.get("entries")
    if not isinstance(raw_entries, dict):
        raise ManifestError(path, "malformed manifest: 'entries' must be an object")
    entries = {
        relative: _read_entry(path, relative, raw)
        for relative, raw in raw_entries.items()
    }
    language = payload.get("language", "sk")
    generated_by = payload.get("generated_by", "quincy-studio")
    if not isinstance(language, str) or not isinstance(generated_by, str):
        raise ManifestError(path, "malformed manifest: language/generated_by must be strings")
    return Manifest(_SCHEMA_VERSION, language, generated_by, entries)


def verify_manifest(root: Path, manifest: Manifest) -> ValidationReport:
    """Compare disk against the manifest: missing/corrupt errors, extras warnings."""
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(f"manifest root is not a directory: {root}")
    issues: list[ValidationIssue] = []
    listed: set[str] = set()
    for relative, entry in sorted(manifest.entries.items()):
        listed.add(relative)
        path = root / relative
        if not path.is_file():
            issues.append(ValidationIssue("error", "MANIFEST_MISSING", relative, "manifest entry not on disk"))
            continue
        size = path.stat().st_size
        if size != entry.size:
            issues.append(ValidationIssue(
                "error", "MANIFEST_SIZE_MISMATCH", relative,
                f"size {size} differs from manifest size {entry.size}",
            ))
        if _sha256(path) != entry.sha256:
            issues.append(ValidationIssue(
                "error", "MANIFEST_HASH_MISMATCH", relative, "SHA-256 differs from manifest"
            ))
    for path in sorted(candidate for candidate in root.rglob("*") if candidate.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative != MANIFEST_FILENAME and relative not in listed:
            issues.append(ValidationIssue(
                "warning", "MANIFEST_EXTRA", relative, "file is not listed in the manifest"
            ))
    return ValidationReport(tuple(issues))
