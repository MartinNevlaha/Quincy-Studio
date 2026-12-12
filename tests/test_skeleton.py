"""Smoke checks for the additive project skeleton."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGES = (
    "quincy_formats",
    "quincy_studio",
    "quincy_studio/audio",
    "quincy_studio/importers",
    "quincy_studio/qr",
    "quincy_studio/gui",
    "quincy_studio/packaging",
    "tests",
)
EXPECTED_EXTRAS = ("audio-gpu", "audio-cpu", "gui", "dev")


def test_pyproject_toml_present_declares_expected_extras():
    path = REPO_ROOT / "pyproject.toml"
    assert path.is_file(), f"missing project metadata: {path}"

    with path.open("rb") as handle:
        metadata = tomllib.load(handle)

    project = metadata["project"]
    assert project["name"] == "quincy-studio-sk"
    assert project["requires-python"] == ">=3.11"
    assert project["dependencies"] == []
    extras = project["optional-dependencies"]
    for name in EXPECTED_EXTRAS:
        assert name in extras, f"missing optional extra [{name}]"


def test_package_dirs_present_contain_init():
    for package in PACKAGES:
        directory = REPO_ROOT / package
        assert directory.is_dir(), f"missing package directory: {directory}"
        init_file = directory / "__init__.py"
        assert init_file.is_file(), f"missing package initializer: {init_file}"


def test_pytest_module_invocation_returns_zero():
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--version"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"pytest is not runnable: {result.stderr.strip()}"
    assert "pytest" in result.stdout
