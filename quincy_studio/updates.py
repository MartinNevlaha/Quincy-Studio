"""Version and public GitHub release selection for Quincy Studio."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import platform
import re
import sys
import tomllib


_GITHUB_REPO = "MartinNevlaha/Quincy-Studio"
RELEASES_URL = f"https://api.github.com/repos/{_GITHUB_REPO}/releases?per_page=30"
STUDIO_VERSION_FILE = "quincy-studio-version.txt"
ASSETS = {
    "win32": "Quincy-Studio-Offline-Setup-x64.exe",
    "linux": "Quincy-Studio-Offline-amd64.deb",
}
_FULL_ASSETS = {
    ASSETS["win32"]: "Quincy-Studio-{version}-Full-Setup-x64.exe",
    ASSETS["linux"]: "Quincy-Studio-{version}-Full-amd64.deb",
}
_VERSION = re.compile(
    r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})(?:\.(0|[1-9][0-9]{0,8}))?(?:-([1-9][0-9]{0,8}))?"
)


@dataclass(frozen=True)
class StudioUpdate:
    version: str
    url: str


def _version_key(value: str) -> tuple[int, ...] | None:
    match = _VERSION.fullmatch(value)
    return tuple(int(part or 0) for part in match.groups()) if match else None


def installed_version(root: Path | None = None) -> str | None:
    """Use the exact packaged version, or the project version in development."""
    root = root if root is not None else Path(__file__).resolve().parents[1]
    marker = root / STUDIO_VERSION_FILE
    try:
        if marker.is_file():
            value = marker.read_text(encoding="ascii").strip()
        elif getattr(sys, "frozen", False):
            return None
        elif (root / "pyproject.toml").is_file():
            with (root / "pyproject.toml").open("rb") as source:
                value = tomllib.load(source)["project"]["version"]
        else:
            value = version("quincy-studio-sk")
    except (OSError, ValueError, UnicodeError, KeyError, PackageNotFoundError):
        return None
    return value if isinstance(value, str) and _version_key(value) is not None else None


def update_asset() -> str | None:
    """Return the public installer name for the current desktop architecture."""
    if platform.machine().lower() not in {"x86_64", "amd64"}:
        return None
    return ASSETS.get(sys.platform)


def find_update(records: object, current_version: str, asset_name: str) -> StudioUpdate | None:
    """Select the newest stable release with an uploaded installer for this platform."""
    current_key = _version_key(current_version)
    if not isinstance(records, list) or current_key is None or asset_name not in ASSETS.values():
        raise ValueError("Invalid Studio version or release response")
    newest = None
    for release in records:
        if not isinstance(release, dict) or release.get("draft") is not False or release.get("prerelease") is not False:
            continue
        tag = release.get("tag_name")
        assets = release.get("assets")
        if not isinstance(tag, str) or not isinstance(assets, list):
            continue
        number = tag.removeprefix("v")
        candidate = _version_key(number)
        if candidate is None or candidate <= current_key:
            continue
        full = _FULL_ASSETS[asset_name].format(version=number)
        for name in (full, asset_name):
            url = f"https://github.com/{_GITHUB_REPO}/releases/download/{tag}/{name}"
            if any(isinstance(asset, dict) and asset.get("name") == name
                   and asset.get("state") == "uploaded"
                   and type(asset.get("size")) is int and asset["size"] > 0
                   and asset.get("browser_download_url") == url for asset in assets):
                newest = StudioUpdate(number, url)
                current_key = candidate
                break
    return newest
