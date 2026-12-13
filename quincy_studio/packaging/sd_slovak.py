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
from quincy_formats.snd import ensure_robot_snd

from quincy_studio.qr.payload import sk_answer_to_ascii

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


def localize_spelling(program: bytes, folder: str, word: str) -> bytes:
    """Replace the letter quiz locally, retaining the owner's drawing instructions."""
    lines = program.decode("ascii").splitlines()
    questions = [i for i, line in enumerate(lines) if re.search(r"\[C:[a-zA-Z]\]", line)]
    if not questions:
        raise ValueError(f"V programe {folder} chýba hláskovanie.")
    start, stop = questions[0], questions[-1] + 1
    prompt = re.compile(r"\{\[P:/[^/]+/L[0-9]+\.snd\](?:\[B:\])?\}")
    while start and not lines[start - 1].strip():
        start -= 1
    if start and prompt.fullmatch(lines[start - 1]):
        start -= 1
    while stop < len(lines) and not lines[stop].strip():
        stop += 1
    if stop < len(lines) and prompt.fullmatch(lines[stop]):
        stop += 1
    quiz = [f"{{[P:/{folder}/K00.snd]}}"]
    for index, letter in enumerate(word.upper(), 1):
        symbol = sk_answer_to_ascii(letter).lower()
        stem = f"/{folder}/K{index:02}"
        tip = f"Tip{letter}" if letter.isascii() else f"U{ord(letter):03X}"
        quiz.append(f"{{[C:{symbol}][a:{stem}.snd][b:/Effects/WS.snd][c:{stem}.pmd][e:/Effects/Tips/{tip}.snd]}}")
    return ("\n".join([*lines[:start], *quiz, *lines[stop:]]) + "\n").encode("ascii")


def _update_description(archive) -> tuple[str, dict, dict, dict]:
    try:
        data = json.loads(archive.read(_UPDATE))
        version, basis, changes = data["version"], data["basis"], data["changes"]
    except (KeyError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Slovenská sada má poškodený popis inštalácie.") from exc
    if (
        data.get("format") not in (1, 2)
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
    spelling = {}
    if data["format"] == 2:
        spelling = data.get("spelling")
        if (not isinstance(spelling, dict) or not spelling or any(
            name not in basis or not re.fullmatch(r"[a-zA-Z0-9]{7}/01\.ias", name)
            or not isinstance(item, list) or len(item) != 2
            or not isinstance(item[0], str) or not item[0].isalpha() or len(item[0]) > 32
            or not isinstance(item[1], str) or not _DIGEST.fullmatch(item[1])
            for name, item in spelling.items()
        ) or any(not (name.endswith(".snd") or re.fullmatch(r"[a-zA-Z0-9]{7}/K[0-9]{2}\.pmd", name))
                 for name in changes)):
            raise ValueError("Chybná sada slovenských nahrávok a písmen.")
    return version, basis, changes, spelling


def _stage_program(source, destination, projected, name, entry, spelling):
    word, digest = spelling[name]
    localized = localize_spelling(source.read_bytes(), name.split("/")[0], word)
    if hashlib.sha256(localized).hexdigest() != digest:
        raise ValueError(f"Nesúhlasí výsledok hláskovania pre {name}.")
    staged = destination / entry.path
    staged.parent.mkdir(parents=True, exist_ok=True)
    with staged.open("xb") as file:
        file.write(localized)
    projected.write_bytes(localized)


def stage_slovak_update(package_path: Path, backup: Path, destination: Path) -> ValidationReport:
    """Stage an overlay and validate the resulting robot files against the card backup."""
    entries = read_manifest(backup / MANIFEST_FILENAME).entries
    lookup = {name.casefold(): entry for name, entry in entries.items()}
    if len(lookup) != len(entries):
        raise ValueError("Na karte sú nejednoznačné názvy súborov.")
    with unpack(package_path).verified_archive() as archive:
        version, basis, changes, spelling = _update_description(archive)
        version_entry = lookup.get("version.txt")
        if version_entry is None or _version(backup / version_entry.path) != version:
            raise ValueError(f"Táto slovenská sada je určená pre anglický obsah Quincy vo verzii {version}.")

        with TemporaryDirectory(prefix="quincy-slovak-check-") as directory:
            projected = Path(directory)
            copyfile(backup / version_entry.path, projected / "Version.txt")
            for name, expected in basis.items():
                entry = lookup.get(name.casefold())
                path = projected / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if entry is not None and name in spelling and entry.sha256 == expected:
                    _stage_program(backup / entry.path, destination, path, name, entry, spelling)
                elif entry is not None and (entry.sha256 == expected or
                                            name in spelling and entry.sha256 == spelling[name][1]):
                    copyfile(backup / entry.path, path)
                else:
                    raise ValueError(f"Karta nezodpovedá sade Quincy {version}. Súbor: {name}. "
                                     "Skontrolujte kartu a skúste možnosť Pracovať na kópii.")
            for name, expected in changes.items():
                entry = lookup.get(name.casefold())
                current_hash = entry.sha256 if entry is not None else None
                # Also accept the exact signed recording from a pre-fix Studio bundle.
                raw = archive.read(name) if name.lower().endswith(".snd") else None
                sound = ensure_robot_snd(raw) if raw is not None else None
                if current_hash is not None and current_hash not in expected:
                    if sound is not None:
                        accepted = {hashlib.sha256(raw).hexdigest(), hashlib.sha256(sound).hexdigest()}
                    else:
                        with archive.open(name) as stream:
                            accepted = {hashlib.file_digest(stream, "sha256").hexdigest()}
                    if current_hash not in accepted:
                        raise ValueError(f"Súbor na karte má inú verziu. Inštalácia sa zastavila pri súbore {name}.")
                elif current_hash is None and None not in expected:
                    raise ValueError(f"Na karte chýba súbor {name}.")
                # FAT resolves existing names case-insensitively. Keep the card's spelling on disk.
                path = destination / (entry.path if entry is not None else name)
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as target:
                    if sound is not None:
                        target.write(sound)
                    else:
                        with archive.open(name) as stream:
                            copyfileobj(stream, target)
                preview_file = projected / name
                preview_file.parent.mkdir(parents=True, exist_ok=True)
                copyfile(path, preview_file)
            return validate_sd_image(projected)
