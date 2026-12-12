"""Checks for the distribution configuration (spec file and project metadata).

The spec is only compiled, never executed: PyInstaller injects ``Analysis``,
``PYZ``, ``EXE`` and ``COLLECT`` when it runs, and it is not installed in the
development environment. These tests protect the config, not the format library.
"""

from __future__ import annotations

import tomllib
from hashlib import sha256
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "quincy_studio" / "packaging" / "quincy_studio.spec"


def _metadata() -> dict:
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)


def test_pyproject_declares_content_script_package_data():
    package_data = _metadata()["tool"]["setuptools"]["package-data"]

    assert "quincy_studio" in package_data
    assert any(
        "content/scripts/*.json" in pattern for pattern in package_data["quincy_studio"]
    ), "content/scripts/*.json must ship with the wheel"


def test_pyproject_declares_console_script_entry_point():
    scripts = _metadata()["project"]["scripts"]

    assert scripts.get("quincy-studio-sk") == "quincy_studio.cli:main"


def test_pyinstaller_spec_exists_and_is_valid_python():
    assert SPEC_PATH.is_file(), f"missing PyInstaller spec: {SPEC_PATH}"

    source = SPEC_PATH.read_text(encoding="utf-8")

    compile(source, str(SPEC_PATH), "exec")


def test_pyinstaller_spec_collects_content_scripts():
    source = SPEC_PATH.read_text(encoding="utf-8")

    assert "content/scripts" in source
    assert "*.json" in source


def test_pyinstaller_spec_excludes_heavy_deps_from_core_bundle():
    source = SPEC_PATH.read_text(encoding="utf-8")

    for module in ("torch", "transformers", "sherpa_onnx", "PySide6", "cv2", "PIL"):
        assert module in source, f"core bundle must exclude {module}"


@pytest.mark.parametrize("launcher", ["quincy-studio-sk-full", "quincy-studio-sk-full.exe"])
def test_offline_installer_stages_selected_vision_under_runtime_name(tmp_path, monkeypatch, launcher):
    from scripts import package_quincy_offline

    source = tmp_path / "project"
    monkeypatch.setattr(package_quincy_offline, "ROOT", source)
    piper = source / "models/piper" / package_quincy_offline.VOICE
    assets = source / "LICENSES"
    voice = piper / f"{package_quincy_offline.VOICE}.onnx"
    monkeypatch.setattr(package_quincy_offline, "SHERPA_MODEL_SHA256", sha256(b"new voice").hexdigest())
    app = tmp_path / "app"
    for runtime in ("sherpa_onnx", "onnxruntime"):
        (app / "_internal" / runtime).mkdir(parents=True)
    current = source / "models/quincyvision/quincyvision-345.onnx"
    for path in (
        source / "LICENSE", source / "THIRD_PARTY_NOTICES.md", app / launcher, voice,
        piper / f"{package_quincy_offline.VOICE}.onnx.json",
        piper / "tokens.txt", piper / "espeak-ng-data/sk_dict", piper / "MODEL_CARD",
        assets / "sherpa-onnx-Apache-2.0.txt", assets / "espeak-ng-GPL-3.0.txt",
        assets / "piper-voice.txt", assets / "onnxruntime-MIT.txt", assets / "onnxruntime-third-party.txt",
        current,
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"default")
    candidate = tmp_path / "resnet18-64.onnx"
    candidate.write_bytes(b"chosen vision weights")
    notice = tmp_path / "training-data.txt"
    notice.write_text("Model provenance", encoding="utf-8")
    drawing = tmp_path / "draw.onnx"
    drawing.write_bytes(b"drawing weights")

    bundle = tmp_path / "staged"
    with pytest.raises(ValueError, match="expected SHA-256"):
        package_quincy_offline.stage_bundle(
            app, bundle, launcher=launcher, drawing_model=drawing, vision_model=candidate,
        )
    assert not bundle.exists()
    voice.write_bytes(b"new voice")
    package_quincy_offline.stage_bundle(
        app, bundle, launcher=launcher, drawing_model=drawing, vision_model=candidate,
        vision_notice=notice, version="0.9.0-3",
    )

    installed = bundle / "_internal/models/quincyvision"
    assert [path.name for path in installed.iterdir()] == ["quincyvision-345.onnx"]
    assert (installed / "quincyvision-345.onnx").read_bytes() == candidate.read_bytes()
    assert (bundle / "_internal/licenses/quincyvision-training-data.txt").read_bytes() == notice.read_bytes()
    assert current.read_bytes() == b"default"
    assert (bundle / "_internal/models/piper" / package_quincy_offline.VOICE / voice.name).read_bytes() == b"new voice"
    assert (bundle / "_internal/licenses/THIRD_PARTY_NOTICES.md").is_file()
    assert (bundle / "_internal/quincy-studio-version.txt").read_text() == "0.9.0-3\n"
