"""Package native PyInstaller GUI builds with the local CPU models for Studio."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from shutil import copy2, copytree

if __package__:
    from .prepare_piper import SHERPA_MODEL_SHA256, VOICE, verify
else:
    from prepare_piper import SHERPA_MODEL_SHA256, VOICE, verify

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from quincy_studio.packaging.quincy_pkg import unpack
from quincy_studio.packaging.sd_slovak import SLOVAK_SD_PACKAGE, _update_description
from quincy_studio.updates import STUDIO_VERSION_FILE

LAUNCHER = "quincy-studio-sk-full"
VISION_FILENAME = "quincyvision-345.onnx"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def stage_bundle(
    app_dir: Path, bundle: Path, *, launcher: str, drawing_model: Path,
    vision_model: Path | None = None, vision_notice: Path | None = None,
    voice_dir: Path | None = None, platform_notices: Path | None = None,
    slovak_sd_package: Path | None = None, version: str = VERSION,
) -> None:
    models = ROOT / "models"
    piper = voice_dir or models / "piper" / VOICE
    vision = vision_model or models / "quincyvision" / VISION_FILENAME
    required = [app_dir / launcher, drawing_model, vision, piper / f"{VOICE}.onnx", piper / "tokens.txt",
                piper / "espeak-ng-data" / "sk_dict", piper / "MODEL_CARD", piper / f"{VOICE}.onnx.json"]
    if vision_notice is not None:
        required.append(vision_notice)
    for path in required:
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Missing required offline file: {path}")
    verify(piper / f"{VOICE}.onnx", SHERPA_MODEL_SHA256)
    if slovak_sd_package is not None:
        with unpack(slovak_sd_package).verified_archive() as archive:
            _update_description(archive)
    internal = app_dir / "_internal"
    for runtime in ("sherpa_onnx", "onnxruntime"):
        if not (internal / runtime).is_dir():
            raise FileNotFoundError(f"Build the full PyInstaller variant with {runtime}: {internal}")

    bundle.mkdir(parents=True)
    copy2(app_dir / launcher, bundle / launcher)
    copy2(ROOT / "LICENSE", bundle / "LICENSE")
    bundled_internal = bundle / "_internal"
    bundled_internal.mkdir()
    for item in internal.iterdir():
        if item.name in {"models", STUDIO_VERSION_FILE}:
            continue
        destination = bundled_internal / item.name
        if item.is_dir():
            copytree(item, destination, symlinks=True)
        else:
            copy2(item, destination, follow_symlinks=False)

    (bundled_internal / STUDIO_VERSION_FILE).write_text(version + "\n", encoding="ascii")
    bundled_models = bundled_internal / "models"
    copytree(piper, bundled_models / "piper" / VOICE)
    (bundled_models / "quincydraw").mkdir()
    copy2(drawing_model, bundled_models / "quincydraw" / "quincy-draw.onnx")
    (bundled_models / "quincyvision").mkdir()
    copy2(vision, bundled_models / "quincyvision" / VISION_FILENAME)
    if slovak_sd_package is not None:
        destination = bundled_internal / SLOVAK_SD_PACKAGE
        destination.parent.mkdir(parents=True, exist_ok=True)
        copy2(slovak_sd_package, destination)
    licenses = bundled_internal / "licenses"
    licenses.mkdir(exist_ok=True)
    for source in (ROOT / "LICENSES").glob("*.txt"):
        copy2(source, licenses / source.name)
    copy2(ROOT / "THIRD_PARTY_NOTICES.md", licenses / "THIRD_PARTY_NOTICES.md")
    if vision_notice is not None:
        copy2(vision_notice, licenses / "quincyvision-training-data.txt")
    if platform_notices is not None:
        copytree(platform_notices, licenses / "desktop-runtime")



def build_deb(package: Path, output: Path, *, version: str = VERSION) -> None:
    desktop = package / "usr/share/applications"
    desktop.mkdir(parents=True)
    (desktop / "quincy-studio.desktop").write_text(
        "[Desktop Entry]\n"
        "Type=Application\nName=Quincy Studio\n"
        "Comment=Príprava lekcií a kartičiek pre robota Quincy\n"
        "Exec=/opt/quincy-studio/quincy-studio-sk-full\n"
        "Icon=quincy-studio\nTerminal=false\nCategories=Education;\n",
        encoding="utf-8",
    )
    icons = package / "usr/share/pixmaps"
    icons.mkdir(parents=True)
    copy2(ROOT / "mobile/quincy_mobile/assets/quincy_mascot.png", icons / "quincy-studio.png")
    metadata = package / "DEBIAN"
    metadata.mkdir()
    (metadata / "control").write_text(
        f"Package: quincy-studio\nVersion: {version}\nArchitecture: amd64\n"
        "Section: education\nPriority: optional\nMaintainer: Quincy Studio contributors\n"
        "Depends: libc6 (>= 2.39), libgl1, libegl1, libxcb1, libxcb-cursor0\n"
        "Description: Offline authoring and drawing for the Quincy robot\n"
        " Ships with Slovak speech and local drawing and recognition models.\n",
        encoding="utf-8",
    )
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zzstd", "--build", str(package), str(output)], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=("linux", "windows"))
    parser.add_argument("app_dir", type=Path, help="Native PyInstaller full build")
    parser.add_argument("drawing_model", type=Path, help="Validated QuincyDraw ONNX model")
    parser.add_argument("output", type=Path, help="Destination .deb or .exe")
    parser.add_argument("--voice-dir", type=Path, help="Prepared pinned Piper Lili voice directory")
    parser.add_argument("--slovak-sd-package", type=Path, help="Local Slovak SD update for a private build")
    parser.add_argument("--platform-notices", type=Path, help="License inventory for the frozen runtime")
    parser.add_argument("--vision-model", type=Path, help="Validated QuincyVision ONNX model to bundle")
    parser.add_argument("--vision-notice", type=Path, help="Attribution and provenance for the recognition model")
    parser.add_argument("--package-revision", type=int, help="Revision for an updated installer of this app version")
    args = parser.parse_args()
    output = args.output.resolve()
    expected_suffix = ".deb" if args.platform == "linux" else ".exe"
    if output.suffix.lower() != expected_suffix:
        parser.error(f"Expected a {expected_suffix} output")
    if args.package_revision is not None and args.package_revision < 1:
        parser.error("--package-revision must be positive")
    version = VERSION if args.package_revision is None else f"{VERSION}-{args.package_revision}"
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="quincy-installer-", dir=output.parent) as temp:
        workspace = Path(temp)
        payload = workspace / "payload"
        artifact = workspace / output.name
        linux = args.platform == "linux"
        stage_bundle(
            args.app_dir, payload / "opt/quincy-studio" if linux else payload,
            launcher=LAUNCHER if linux else f"{LAUNCHER}.exe", drawing_model=args.drawing_model,
            vision_model=args.vision_model, vision_notice=args.vision_notice,
            voice_dir=args.voice_dir, platform_notices=args.platform_notices,
            slovak_sd_package=args.slovak_sd_package, version=version,
        )
        if linux:
            build_deb(payload, artifact, version=version)
        else:
            script = ROOT / "quincy_studio/packaging/quincy_studio.nsi"
            subprocess.run([
                "makensis", f"-DBUNDLE={payload}", f"-DOUTPUT={artifact}", f"-DVERSION={version}", str(script),
            ], check=True)
        os.replace(artifact, output)
    print(output)


if __name__ == "__main__":
    main()
