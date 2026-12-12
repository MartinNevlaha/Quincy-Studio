"""Load human-editable, UTF-8 Slovak text inventories for the generators.

The files in ``scripts/`` are original short sentences written for this
project; no shipped SD-card voice text is redistributed. Editors may change
them without touching Python code.
"""

from __future__ import annotations

import json
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent / "scripts"


class UnknownScriptError(LookupError):
    """A requested text inventory does not exist."""

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(f"unknown content script {name!r}")


def script_path(name: str) -> Path:
    """Return the UTF-8 JSON file for ``name`` without reading it."""
    path = _SCRIPTS_DIR / f"{name}.json"
    if not path.is_file():
        raise UnknownScriptError(name)
    return path


def load_scripts(name: str, *, scripts_dir: Path | None = None) -> list[dict]:
    """Read a text inventory as a fresh list of row dictionaries."""
    path = (Path(scripts_dir) if scripts_dir else _SCRIPTS_DIR) / f"{name}.json"
    if not path.is_file():
        raise UnknownScriptError(name)
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"content script {path.name} must be a non-empty list of objects")
    return rows
