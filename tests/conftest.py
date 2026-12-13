"""Shared fixtures: reference SD discovery and synthetic fixture location."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
REFERENCE_ROOTS_ENV = "QUINCY_REFERENCE_SD_ROOTS"


@pytest.fixture(scope="session", autouse=True)
def disable_host_sd_discovery():
    """Keep GUI tests on their synthetic cards as long as Qt timers are active."""
    from quincy_studio.gui import sd_dashboard

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sd_dashboard, "mounted_quincy_cards", lambda: ())
        yield


@pytest.fixture(scope="session")
def reference_roots() -> list[Path]:
    """Return configured reference SD roots, or skip when none are available.

    ``QUINCY_REFERENCE_SD_ROOTS`` is a colon-separated list of directories.
    When unset, the repository's ``original_sd_*`` directories are used.
    """
    configured = os.environ.get(REFERENCE_ROOTS_ENV, "")
    if configured.strip():
        roots = [
            Path(entry).expanduser()
            for entry in configured.split(os.pathsep)
            if entry.strip()
        ]
    else:
        roots = sorted(path for path in REPO_ROOT.glob("original_sd_*") if path.is_dir())

    missing = [str(path) for path in roots if not path.is_dir()]
    if missing:
        pytest.fail(
            f"{REFERENCE_ROOTS_ENV} contains non-directory paths: {', '.join(missing)}"
        )
    if not roots:
        pytest.skip(
            f"no reference SD roots found; set {REFERENCE_ROOTS_ENV} "
            f"or keep original_sd_* directories under {REPO_ROOT}"
        )
    return roots


@pytest.fixture(scope="session")
def synthetic_fixture_dir() -> Path:
    """Return the directory holding committed, synthetic format fixtures."""
    directory = Path(__file__).resolve().parent / "fixtures"
    if not directory.is_dir():
        pytest.fail(f"synthetic fixture directory is missing: {directory}")
    return directory


@pytest.fixture(autouse=True)
def isolate_studio_data(request, monkeypatch):
    """Keep recent files and SD backup paths private to each GUI test."""
    if request.path.name.startswith("test_gui_") or request.path.name in {"test_android_install.py", "test_updates.py"}:
        monkeypatch.setenv("XDG_DATA_HOME", str(request.getfixturevalue("tmp_path") / "studio-data"))
