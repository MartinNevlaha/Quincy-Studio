"""SD-image assembly and distribution packaging.

Stdlib-only at import time (no ML/GUI/network), like the rest of the offline
core. Every export path validates, defaults to dry-run and requires a verified
backup for an apply run.
"""

from .builder import (
    VERSION_FILENAME,
    BilingualBuild,
    ContentLanguageMismatchError,
    ContentValidationError,
    PackagingError,
    VersionFileNameError,
    build_bilingual_pair,
    build_complete_sd_image,
    build_sd_image,
    combine_content_sets,
    overlay_firmware_effects,
    stage_content_set,
)
from .doc import render_sd_manifest_report

__all__ = [
    "VERSION_FILENAME",
    "BilingualBuild",
    "ContentLanguageMismatchError",
    "ContentValidationError",
    "PackagingError",
    "VersionFileNameError",
    "build_bilingual_pair",
    "build_complete_sd_image",
    "build_sd_image",
    "combine_content_sets",
    "overlay_firmware_effects",
    "render_sd_manifest_report",
    "stage_content_set",
]
