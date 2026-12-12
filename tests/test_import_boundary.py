"""The stdlib-only format library must stay free of ML/GUI dependencies."""

from __future__ import annotations

import sys

HEAVY_MODULES = ("torch", "sherpa_onnx", "numpy", "PySide6", "qrcode")


def test_import_quincy_formats_loads_no_heavy_modules():
    before = set(sys.modules)

    import quincy_formats

    newly_loaded = sorted(
        name for name in HEAVY_MODULES if name in sys.modules and name not in before
    )
    assert newly_loaded == [], (
        "importing quincy_formats loaded forbidden dependencies: "
        + ", ".join(newly_loaded)
    )
    assert quincy_formats.__doc__, "quincy_formats must expose a module docstring"
