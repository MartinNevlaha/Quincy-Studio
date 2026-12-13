"""Package the Studio application and models with first-install runtime provisioning."""

import argparse
from hashlib import file_digest, sha256
from pathlib import Path
from shutil import copy2
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from quincy_formats.snd import is_robot_snd
from quincy_studio.android_install import APK_RELATIVE_PATH, APK_SHA256
from quincy_studio.packaging.quincy_pkg import unpack
from quincy_studio.packaging.sd_slovak import SLOVAK_SD_PACKAGE, _update_description

FRESH = Path("quincy_studio/packaging/fresh")
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
VOICE = "sk_SK-lili-medium"
VISION_SHA256 = "717df91458e31776fae208faecbb9e09f5b4f401556632ad45974645b4cdd67b"
PHOTO_VISION_SHA256 = "9fed9963b604b7f76364218c330ed4cd320ea78dd94aa77227d878aa28822f78"
VOICE_SHA256 = "13870791c6c9ac89e9e0f1ac9925d85aca9d9452fb35d5aea6f21b98a5ca1dad"


def bundle_app(args, destination):
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT, text=True)
    for name in tracked.rstrip("\0").split("\0"):
        path = Path(name)
        is_photo_attribution = (args.photo_vision is not None and path.parent == Path("docs/validation")
                                and (path.name == "quincyvision-photos-manifest.json"
                                     or path.name.startswith("quincyvision-photo-train-")))
        if (path.parts[0] in {"quincy_studio", "quincy_formats", "LICENSES"}
                or name in {"LICENSE", "THIRD_PARTY_NOTICES.md"} or is_photo_attribution):
            target = destination / path
            target.parent.mkdir(parents=True, exist_ok=True)
            copy2(ROOT / path, target)
    files = [
        (args.vision, "quincyvision/quincyvision-345.onnx"),
        (args.drawing, "quincydraw/quincy-draw.onnx"),
        *((args.voice / filename, f"piper/{VOICE}/{filename}") for filename in
          (f"{VOICE}.onnx", f"{VOICE}.onnx.json", "MODEL_CARD", "tokens.txt")),
    ]
    if args.photo_vision is not None:
        with args.photo_vision.open("rb") as model:
            if file_digest(model, "sha256").hexdigest() != PHOTO_VISION_SHA256:
                raise ValueError(f"Unexpected photo model checksum: {args.photo_vision}")
        files.append((args.photo_vision, "quincyvision/quincyvision-photo.onnx"))
    for source, name in files:
        target = destination / "models" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        copy2(source, target)
    for target, digest in ((args.vision, VISION_SHA256), (args.voice / f"{VOICE}.onnx", VOICE_SHA256)):
        if sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected model checksum: {target}")
    if args.android_apk is not None:
        with args.android_apk.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != APK_SHA256:
                raise ValueError("Expected the signed Quincy Mobile 1.0.1 release")
        target = destination / APK_RELATIVE_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        copy2(args.android_apk, target)
    if args.slovak_sd_package is not None:
        with unpack(args.slovak_sd_package).verified_archive() as archive:
            version, _, changes, spelling = _update_description(archive)
            if version != "117" or len(spelling) != 26 or len(changes) != 748:
                raise ValueError("Expected generated voice and letter assets for the 117 layout")
            recordings = [name for name in changes if name.endswith(".snd")]
            if len(recordings) != 588 or not all(is_robot_snd(archive.read(name)) for name in recordings):
                raise ValueError("Expected 588 Quincy 117 recordings with unsigned 12-bit samples")
        target = destination / SLOVAK_SD_PACKAGE
        target.parent.mkdir(parents=True, exist_ok=True)
        copy2(args.slovak_sd_package, target)
    (destination / "quincy-studio-version.txt").write_text(f"{VERSION}\n", encoding="ascii")


def build_deb(args, workspace, artifact):
    package = workspace / "deb"
    bundle_app(args, package / "opt/quincy-studio/app")
    metadata = package / "DEBIAN"
    metadata.mkdir()
    (metadata / "control").write_text(dedent(f"""\
        Package: quincy-studio
        Version: {VERSION}
        Architecture: amd64
        Section: education
        Priority: optional
        Maintainer: Quincy Studio contributors
        Depends: python3 (>= 3.12), python3 (<< 3.13), python3-tk, libgl1, libegl1,
         libxcb1, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1,
         libxcb-render-util0, libxcb-xkb1, libxkbcommon-x11-0, libx11-xcb1,
         libpulse0, libglib2.0-0t64, libdbus-1-3, libfontconfig1, libgssapi-krb5-2,
         ca-certificates, libgomp1, libvulkan1
        Description: Quincy Studio with an included desktop recognition model
         Setup downloads FLUX.2 Klein from Hugging Face (5 GB).
        Breaks: quincy-studio-vision-update
        """), encoding="utf-8")
    postinst = metadata / "postinst"
    postinst.write_text(dedent(f"""\
        #!/bin/sh
        set -e
        if [ "$1" = configure ]; then
            echo "Quincy Studio · FLUX.2 Klein · Hugging Face (5 GB)"
            if ! /usr/bin/python3 -I /opt/quincy-studio/app/{FRESH}/bootstrap.py --prepare-flux; then
                echo "FLUX.2 Klein sa nepodarilo stiahnuť. Studio zopakuje inštaláciu pri spustení." >&2
            fi
        fi
        """), encoding="utf-8")
    postinst.chmod(0o755)
    applications = package / "usr/share/applications"
    applications.mkdir(parents=True)
    (applications / "quincy-studio.desktop").write_text(dedent(f"""\
        [Desktop Entry]
        Type=Application
        Name=Quincy Studio
        Exec=/usr/bin/python3 -I /opt/quincy-studio/app/{FRESH}/bootstrap.py
        Icon=quincy-studio
        Terminal=false
        Categories=Education;
        """), encoding="utf-8")
    icons = package / "usr/share/pixmaps"
    icons.mkdir(parents=True)
    copy2(ROOT / "mobile/quincy_mobile/assets/quincy_mascot.png", icons / "quincy-studio.png")
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zzstd", "--build", package, artifact], check=True)


def build_exe(args, workspace, artifact):
    package = workspace / "windows"
    bundle_app(args, package / "app")
    if args.python_setup is None:
        raise ValueError("A Windows CPython bootstrap executable is required")
    goroot = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip())
    license_path = goroot / "LICENSE"
    if not license_path.is_file():
        license_path = goroot.parent / "LICENSE"
    texts = [license_path, *sorted((goroot / "src/vendor").glob("golang.org/x/*/LICENSE"))]
    (package / "app/LICENSES/go-runtime.txt").write_text(
        "\n\n".join(path.read_text(encoding="utf-8") for path in texts), encoding="utf-8",
    )
    subprocess.run(
        ["makensis", f"-DBUNDLE={package}", f"-DOUTPUT={artifact}", f"-DVERSION={VERSION}",
         f"-DPYTHON_SETUP={args.python_setup.resolve()}", ROOT / FRESH / "setup.nsi"],
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=("linux", "windows"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--vision", type=Path, required=True)
    parser.add_argument("--photo-vision", type=Path, help="Include the photo-specific ONNX model")
    parser.add_argument("--drawing", type=Path, required=True)
    parser.add_argument("--voice", type=Path, required=True)
    parser.add_argument("--python-setup", type=Path)
    parser.add_argument("--android-apk", type=Path, help="Signed public Quincy Mobile 1.0.1 APK")
    parser.add_argument("--slovak-sd-package", type=Path, help="Public v2 voice and lettering resource")
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="quincy-fresh-", dir=output.parent) as temp:
        workspace = Path(temp)
        artifact = workspace / output.name
        build = build_deb if args.platform == "linux" else build_exe
        build(args, workspace, artifact)
        artifact.replace(output)
    print(output)


if __name__ == "__main__":
    main()
