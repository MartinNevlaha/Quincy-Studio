"""Stage the robot assets of a verified .quincy lesson for an SD overlay."""

from pathlib import Path, PurePosixPath
from shutil import copyfileobj

from quincy_formats.snd import ensure_robot_snd

from .quincy_pkg import unpack


def stage_sd_lesson(package_path: Path, destination: Path) -> None:
    with unpack(package_path).verified_archive() as archive:
        members = [PurePosixPath(name) for name in archive.namelist()]
        cards = {
            member.parts[0] for member in members
            if len(member.parts) == 2 and member.name.casefold() == "01.ias"
            and len(member.parts[0]) == 7 and member.parts[0].casefold() != "effects"
        }
        if not cards:
            raise ValueError("Vybraný súbor neobsahuje lekciu pre robota Quincy.")
        for member in members:
            if member.parts[0] in cards and member.suffix.casefold() in {".ias", ".snd", ".pmd"}:
                path = destination.joinpath(*member.parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member.as_posix()) as source, path.open("xb") as target:
                    if member.suffix.casefold() == ".snd":
                        target.write(ensure_robot_snd(source.read()))
                    else:
                        copyfileobj(source, target)
