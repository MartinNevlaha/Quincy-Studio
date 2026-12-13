"""Find mounted FAT volumes containing a Quincy robot card."""

from __future__ import annotations

from dataclasses import dataclass
from os import scandir
from pathlib import Path
import re


_FAT_TYPES = {b"fat", b"fat12", b"fat16", b"fat32", b"vfat", b"msdos", b"exfat"}
_LOOP_DEVICE = re.compile(rb"/dev/loop[0-9]+(?:p[0-9]+)?")


@dataclass(frozen=True)
class MountedQuincyCard:
    root: Path
    device: bytes
    read_only: bool
    filesystem_identity: tuple[int, int]

    @property
    def is_disk_image(self) -> bool:
        return _LOOP_DEVICE.fullmatch(self.device) is not None


def has_quincy_layout(root: Path) -> bool:
    with scandir(root) as children:
        entries = {entry.name.casefold(): entry for entry in children}
    effects = entries.get("effects")
    if effects is None or not effects.is_dir(follow_symlinks=False):
        return False
    with scandir(effects.path) as files:
        has_effect = any(
            entry.name.casefold() in {"carddetectsound.snd", "poweronsound.snd"}
            and entry.is_file(follow_symlinks=False) for entry in files
        )
    if not has_effect:
        return False
    version = entries.get("version.txt")
    if version is not None and version.is_file(follow_symlinks=False):
        return True
    for entry in entries.values():
        if len(entry.name) == 7 and entry.is_dir(follow_symlinks=False):
            with scandir(entry.path) as files:
                if any(file.name.casefold() == "01.ias" and file.is_file(follow_symlinks=False)
                       for file in files):
                    return True
    return False


def mounted_quincy_cards() -> tuple[MountedQuincyCard, ...]:
    from PySide6.QtCore import QStorageInfo

    cards = {}
    for volume in QStorageInfo.mountedVolumes():
        if not volume.isValid() or not volume.isReady() or bytes(volume.fileSystemType()).lower() not in _FAT_TYPES:
            continue
        try:
            root = Path(volume.rootPath()).resolve(strict=True)
            if has_quincy_layout(root):
                info = root.stat()
                cards[root] = MountedQuincyCard(
                    root, bytes(volume.device()), volume.isReadOnly(), (info.st_dev, info.st_ino),
                )
        except OSError:
            # Mounted volumes can disappear while polling.
            continue
    return tuple(cards.values())


def require_local_export(path: Path, *, base_card: Path | None = None) -> None:
    """Keep authoring exports outside card trees, including paths through links."""
    output = Path(path).expanduser().resolve()
    if base_card is not None and output.is_relative_to(base_card.resolve()):
        raise ValueError("Vyberte miesto v počítači mimo pôvodnej SD karty.")
    for parent in (output, *output.parents):
        if (parent / "Effects").is_dir() and has_quincy_layout(parent):
            raise ValueError("Vyberte miesto mimo karty a jej záloh. Na prenos použite časť Pamäťová karta.")
