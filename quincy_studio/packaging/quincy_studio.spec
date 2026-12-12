"""PyInstaller spec for Quincy Studio SK.

Build from the repository root (the spec resolves every path relative to
itself, so the current directory does not matter):

    pyinstaller --noconfirm quincy_studio/packaging/quincy_studio.spec

The default ``core`` build is a console CLI with NO ML/GUI dependencies: the
format library stays stdlib-only and the bundle contains only the CLI, the
format/studio packages and the small UTF-8 JSON inventories under
``quincy_studio/content/scripts`` (loaded from ``Path(__file__)`` at runtime).

Variants are selected with an environment variable, e.g.::

    QUINCY_BUILD_VARIANT=gui pyinstaller ...       # GUI entry, Qt/QR/image deps kept
    QUINCY_BUILD_VARIANT=audio pyinstaller ...     # CLI entry, TTS deps kept
    QUINCY_BUILD_VARIANT=full pyinstaller ...      # GUI + audio

The GUI/full variants need the ``[gui]`` extra installed in the build venv and
the Qt platform plugins collected; on a headless Linux machine smoke-test with
``QT_QPA_PLATFORM=offscreen``. The audio/full variants need ``[audio-cpu]`` or
``[audio-gpu]`` installed. Model WEIGHTS ARE NEVER BUNDLED: see
``docs/distribution.md`` for the explicit, one-time offline provisioning steps
and the CC-BY-NC restriction on OmniVoice.

Cross-platform notes:
- Windows: run ``py -3 -m PyInstaller ...``; PyInstaller appends ``.exe`` to the
  executable name. Sign the resulting executable before public distribution.
- Linux: run ``python3 -m PyInstaller ...``; the result is an ELF binary in
  ``dist/<name>/`` with the executable bit set. Use a one-dir build (below) so
  model files and Qt plugins can be added next to the binary later.
- ``datas`` destinations use forward slashes; PyInstaller normalizes them.

See ``docs/distribution.md`` for build and runtime verification commands.
"""

from __future__ import annotations

import os
from pathlib import Path

# PyInstaller injects SPECPATH (directory containing this spec file).
_SPEC_DIR = Path(SPECPATH).resolve()  # noqa: F821
_REPO_ROOT = _SPEC_DIR.parents[1]
_CLI_ENTRY = _SPEC_DIR / "launch_cli.py"
_GUI_ENTRY = _SPEC_DIR / "launch_gui.py"
_SCRIPTS_DIR = _REPO_ROOT / "quincy_studio" / "content" / "scripts"

_VARIANT = os.environ.get("QUINCY_BUILD_VARIANT", "core").strip().lower()
_ALLOWED_VARIANTS = {"core", "gui", "audio", "full"}
if _VARIANT not in _ALLOWED_VARIANTS:
    raise ValueError(
        f"QUINCY_BUILD_VARIANT must be one of {sorted(_ALLOWED_VARIANTS)}, got {_VARIANT!r}"
    )

_WITH_GUI = _VARIANT in {"gui", "full"}
_WITH_AUDIO = _VARIANT in {"audio", "full"}

# Heavy dependencies excluded from the core bundle. GUI and audio modules are
# only removed from the exclusion list when their variant is explicitly built.
_GUI_MODULES = {"PySide6", "cv2", "PIL", "qrcode", "reportlab", "onnxruntime"}
_AUDIO_MODULES = {
    "torch",
    "transformers",
    "omnivoice",
    "sherpa_onnx",
    "piper",
    "scipy",
    "soundfile",
}
_EXCLUDES = sorted(
    (_GUI_MODULES | _AUDIO_MODULES)
    - (_GUI_MODULES if _WITH_GUI else set())
    - (_AUDIO_MODULES if _WITH_AUDIO else set())
    | ({"numpy"} if not (_WITH_GUI or _WITH_AUDIO) else set())
)

# Package data read at runtime by quincy_studio.content.scripts. Enumerating the
# JSON files here avoids relying on wildcard support in Analysis(datas=...).
_SCRIPT_DATAS = [
    (str(path), "quincy_studio/content/scripts")
    for path in sorted(_SCRIPTS_DIR.glob("*.json"))
]
if not _SCRIPT_DATAS:
    raise FileNotFoundError(f"no content scripts found in {_SCRIPTS_DIR}")

_ENTRY = _GUI_ENTRY if _WITH_GUI else _CLI_ENTRY
_NAME = "quincy-studio-sk" if _VARIANT == "core" else f"quincy-studio-sk-{_VARIANT}"

analysis = Analysis(
    [str(_ENTRY)],
    pathex=[str(_REPO_ROOT)],
    binaries=[],
    datas=_SCRIPT_DATAS + [
        (str(_REPO_ROOT / "quincy_studio" / "authoring" / "quickdraw_categories.tsv"), "quincy_studio/authoring"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=_EXCLUDES,
    noarchive=False,
)

pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name=_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=not _WITH_GUI,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=_NAME,
)
