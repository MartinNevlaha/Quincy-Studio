"""Build and apply a Slovak SD update against a supported Quincy card layout."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import re
from shutil import copyfile, copyfileobj
from tempfile import TemporaryDirectory

from quincy_formats import ValidationReport, build_manifest, read_manifest, validate_sd_image
from quincy_formats.manifest import MANIFEST_FILENAME

from .quincy_pkg import pack, unpack


SLOVAK_SD_PACKAGE = Path("models/sd-localization/Quincy-Slovak.quincy")
_UPDATE = "slovak-update.json"
_PACKAGE_METADATA = frozenset({"manifest.json", "license.json", "integrity.sha256"})
_SD_EXTENSION = {".ias", ".pmd", ".snd"}
_DIGEST = re.compile(r"[0-9a-f]{64}")


def _supported_asset(name: str) -> bool:
    path = PurePosixPath(name)
    return (
        path.as_posix() == name
        and len(path.parts) >= 2
        and all(part not in (".", "..") and ":" not in part and "\\" not in part for part in path.parts)
        and (path.parts[0] == "Effects" or len(path.parts[0]) == 7 and path.parts[0].isascii()
             and path.parts[0].isalnum())
        and path.suffix.casefold() in _SD_EXTENSION
    )


def _version(path: Path) -> str:
    with path.open("rb") as stream:
        first_line = stream.readline(16).strip()
    if not re.fullmatch(rb"[0-9]{3}", first_line):
        raise ValueError("Karta neobsahuje rozpoznateľnú verziu obsahu Quincy.")
    return first_line.decode("ascii")


def build_slovak_update(
    original: Path, slovak: Path, output: Path, *, earlier: tuple[Path, ...] = (),
) -> Path:
    """Package changed and new robot files. Read unchanged files from the user's card."""
    version = _version(original / "Version.txt")
    if version != _version(slovak / "Version.txt"):
        raise ValueError("Slovenská sada musí zodpovedať verzii pôvodnej karty.")
    result = validate_sd_image(slovak)
    if not result.ok:
        issue = next(issue for issue in result.issues if issue.severity == "error")
        raise ValueError(f"{issue.path}: {issue.message}")
    stock = build_manifest(original).entries
    previous = [build_manifest(edition).entries for edition in earlier]
    basis = {}
    changes = {}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="quincy-slovak-", dir=output.parent) as directory:
        overlay = Path(directory) / "overlay"
        overlay.mkdir()
        for name, entry in build_manifest(slovak).entries.items():
            if name == "Version.txt":
                continue
            if not _supported_asset(name):
                raise ValueError(f"Neočakávaný súbor slovenskej sady: {name}")
            before = stock.get(name)
            if before is not None and before.sha256 == entry.sha256:
                basis[name] = entry.sha256
                continue
            earlier_hashes = {edition[name].sha256 for edition in previous if name in edition}
            if before is not None:
                earlier_hashes.add(before.sha256)
            changes[name] = sorted(earlier_hashes)
            if before is None:
                changes[name].append(None)
            path = overlay / name
            path.parent.mkdir(parents=True, exist_ok=True)
            copyfile(slovak / name, path)
        if not changes or not basis:
            raise ValueError("Slovenská sada musí obsahovať zmeny aj súbory spoločné s pôvodnou kartou.")
        (overlay / _UPDATE).write_text(json.dumps({
            "format": 1, "version": version, "basis": basis, "changes": changes,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        candidate = Path(directory) / output.name
        pack(overlay, candidate, title=f"Slovenčina pre Quincy {version}", license={
            "license": "See component notices",
            "provenance": "Local Slovak adaptation of Quincy card content",
            "distribution": "Redistribution rights for original-derived material remain unverified.",
        })
        return candidate.replace(output)


def _update_description(archive) -> tuple[str, dict, dict]:
    try:
        data = json.loads(archive.read(_UPDATE))
        version, basis, changes = data["version"], data["basis"], data["changes"]
    except (KeyError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Slovenská sada má poškodený popis inštalácie.") from exc
    if (
        data.get("format") != 1
        or not isinstance(version, str) or not re.fullmatch(r"[0-9]{3}", version)
        or not isinstance(basis, dict) or not basis
        or not isinstance(changes, dict) or not changes
        or len({name.casefold() for name in (*basis, *changes)}) != len(basis) + len(changes)
        or any(not _supported_asset(name) for name in (*basis, *changes))
        or any(not isinstance(value, str) or not _DIGEST.fullmatch(value) for value in basis.values())
        or any(not isinstance(values, list) or not values or any(
            value is not None and (not isinstance(value, str) or not _DIGEST.fullmatch(value))
            for value in values
        ) for values in changes.values())
        or set(archive.namelist()) - _PACKAGE_METADATA != set(changes) | {_UPDATE}
    ):
        raise ValueError("Slovenská sada má poškodený popis inštalácie.")
    return version, basis, changes


def stage_slovak_update(package_path: Path, backup: Path, destination: Path) -> ValidationReport:
    """Stage an overlay and validate the resulting robot files against the card backup."""
    entries = read_manifest(backup / MANIFEST_FILENAME).entries
    lookup = {name.casefold(): entry for name, entry in entries.items()}
    if len(lookup) != len(entries):
        raise ValueError("Na karte sú nejednoznačné názvy súborov.")
    with unpack(package_path).verified_archive() as archive:
        version, basis, changes = _update_description(archive)
        version_entry = lookup.get("version.txt")
        if version_entry is None or _version(backup / version_entry.path) != version:
            raise ValueError(f"Táto slovenská sada je určená pre anglický obsah Quincy vo verzii {version}.")

        with TemporaryDirectory(prefix="quincy-slovak-check-") as directory:
            projected = Path(directory)
            copyfile(backup / version_entry.path, projected / "Version.txt")
            for name, expected in basis.items():
                entry = lookup.get(name.casefold())
                if entry is None or entry.sha256 != expected:
                    raise ValueError(f"Táto karta nezodpovedá podporovanej sade Quincy {version}. Súbor: {name}")
                path = projected / name
                path.parent.mkdir(parents=True, exist_ok=True)
                copyfile(backup / entry.path, path)
            for name, expected in changes.items():
                entry = lookup.get(name.casefold())
                current_hash = entry.sha256 if entry is not None else None
                if current_hash is not None and current_hash not in expected:
                    with archive.open(name) as stream:
                        updated_hash = hashlib.file_digest(stream, "sha256").hexdigest()
                    if current_hash != updated_hash:
                        raise ValueError(f"Súbor na karte má inú verziu. Inštalácia sa zastavila pri súbore {name}.")
                elif current_hash is None and None not in expected:
                    raise ValueError(f"Na karte chýba súbor {name}.")
                # FAT resolves existing names case-insensitively. Keep the card's spelling on disk.
                path = destination / (entry.path if entry is not None else name)
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as stream, path.open("xb") as target:
                    copyfileobj(stream, target)
                preview_file = projected / name
                preview_file.parent.mkdir(parents=True, exist_ok=True)
                copyfile(path, preview_file)
            return validate_sd_image(projected)
