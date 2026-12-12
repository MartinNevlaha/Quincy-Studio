"""Build the 0.9.1 upgrade for Studio 0.9.0 using its installed runtime."""

import argparse
from pathlib import Path
from shutil import copy2
import subprocess
from tempfile import TemporaryDirectory
from textwrap import dedent

from package_quincy_offline import ROOT, VERSION, VISION_FILENAME
from quincy_studio.updates import STUDIO_VERSION_FILE

PACKAGE = "quincy-studio-vision-update"
BASE = "0.9.0"
LAUNCHER = "quincy-studio-sk-full"
INSTALL = Path("opt/quincy-studio")
INTERNAL = INSTALL / "_internal"
ATTRIBUTION = "quincyvision-training-data.txt"

FILES = (
    INSTALL / LAUNCHER,
    INTERNAL / "models/quincyvision" / VISION_FILENAME,
    INTERNAL / "licenses" / ATTRIBUTION,
    INTERNAL / STUDIO_VERSION_FILE,
)


def linux_package(work, output, launcher, model, notices):
    package = work / PACKAGE
    for target, source in zip(FILES[:3], (launcher, model, notices), strict=True):
        target = package / target
        target.parent.mkdir(parents=True, exist_ok=True)
        copy2(source, target)
    (package / FILES[3]).write_text(f"{VERSION}\n", encoding="ascii")
    info = package / "DEBIAN"
    info.mkdir()
    (info / "control").write_text(dedent(f"""\
        Package: {PACKAGE}
        Version: {VERSION}
        Architecture: amd64
        Section: education
        Priority: optional
        Maintainer: Quincy Studio contributors
        Pre-Depends: quincy-studio (= {BASE})
        Description: QuincyVision upgrade for Quincy Studio {BASE}
         Preserves the existing desktop runtime and updates the Studio launcher and recognition model.
        """), encoding="utf-8")
    files = "\n".join(f"        /{path}" for path in FILES)
    scripts = {
        "preinst": ('[ "$1" = install ] || [ "$1" = upgrade ] || exit 0',
                    f'dpkg-divert --root="${{DPKG_ROOT:-/}}" --package {PACKAGE} --rename --add "$file"'),
        "postrm": ('[ "$1" = remove ] || [ "$1" = abort-install ] || exit 0',
                   f'dpkg-divert --root="${{DPKG_ROOT:-/}}" --package {PACKAGE} --rename --remove "$file"'),
    }
    for name, (guard, action) in scripts.items():
        path = info / name
        path.write_text(f"#!/bin/sh\nset -eu\n{guard}\nfor file in \\\n{files.replace(chr(10), ' ')}\ndo\n    {action}\ndone\n",
                        encoding="ascii")
        path.chmod(0o755)
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zzstd", "--build", str(package), str(output)], check=True)


def windows_package(work, output, launcher, model, notices):
    copy2(launcher, work / f"{LAUNCHER}.exe")
    copy2(model, work / VISION_FILENAME)
    copy2(notices, work / ATTRIBUTION)
    (work / STUDIO_VERSION_FILE).write_bytes(f"{VERSION}\r\n".encode("ascii"))
    template = ROOT / "quincy_studio/packaging/quincy_studio_update.nsi"
    subprocess.run(["makensis", f"-DBUNDLE={work}", f"-DOUTPUT={output}", str(template)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=("linux", "windows"))
    parser.add_argument("launcher", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("notices", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    builder = linux_package if args.platform == "linux" else windows_package
    with TemporaryDirectory(prefix="quincy-upgrade-", dir=output.parent) as temp:
        workspace = Path(temp)
        artifact = workspace.with_name(workspace.name + output.suffix)
        try:
            builder(workspace, artifact, args.launcher, args.model, args.notices)
            artifact.replace(output)
        finally:
            artifact.unlink(missing_ok=True)
    print(output)


if __name__ == "__main__":
    main()
