from shutil import copytree
from zipfile import ZipFile

import pytest

from quincy_formats import backup_sd_image
from quincy_studio.packaging.sd_slovak import build_slovak_update, stage_slovak_update


@pytest.fixture
def editions(tmp_path):
    original = tmp_path / "english"
    (original / "Effects").mkdir(parents=True)
    (original / "base000").mkdir()
    (original / "Version.txt").write_bytes(b"117\nVersion notes\n")
    (original / "Effects/CardDetectSound.snd").write_bytes(b"\x00\x01")
    (original / "Effects/PowerOnSound.snd").write_bytes(b"\x01\x00")
    (original / "base000/01.ias").write_bytes(b"{[P:/Effects/PowerOnSound.snd][B:]}\n")
    current = copytree(original, tmp_path / "slovak-current")
    (current / "Effects/PowerOnSound.snd").write_bytes(b"\x02\x00")
    (current / "Effects/WS.snd").write_bytes(b"\x03\x00")
    earlier = copytree(current, tmp_path / "slovak-earlier")
    (earlier / "Effects/PowerOnSound.snd").write_bytes(b"\x04\x00")
    return original, current, earlier


@pytest.mark.parametrize("edition_index", [0, 1, 2])
def test_slovak_update_contains_only_changes_and_can_be_reapplied(tmp_path, editions, edition_index):
    original, current, earlier = editions
    package = build_slovak_update(original, current, tmp_path / "slovak.quincy", earlier=(earlier,))
    with ZipFile(package) as archive:
        assert {name for name in archive.namelist() if "/" in name} == {
            "Effects/PowerOnSound.snd", "Effects/WS.snd",
        }
    backup = tmp_path / "backup"
    backup_sd_image(editions[edition_index], backup)
    destination = tmp_path / "staging"
    assert stage_slovak_update(package, backup, destination).ok
    assert (destination / "Effects/PowerOnSound.snd").read_bytes() == b"\x02\x00"
    assert not (destination / "base000/01.ias").exists()
    assert not (destination / "Version.txt").exists()
    assert (original / "Effects/PowerOnSound.snd").read_bytes() == b"\x01\x00"


@pytest.mark.parametrize(
    ("relative", "replacement", "message"),
    [
        ("Version.txt", b"118\n", "verzii 117"),
        ("Effects/CardDetectSound.snd", b"\x08\x00", "nezodpovedá"),
        ("Effects/PowerOnSound.snd", b"\x09\x00", "má inú verziu"),
    ],
)
def test_slovak_update_rejects_an_incompatible_or_modified_edition(
    tmp_path, editions, relative, replacement, message,
):
    original, current, _ = editions
    package = build_slovak_update(original, current, tmp_path / "slovak.quincy")
    card = copytree(original, tmp_path / "modified")
    (card / relative).write_bytes(replacement)
    backup = tmp_path / "backup"
    backup_sd_image(card, backup)
    with pytest.raises(ValueError, match=message):
        stage_slovak_update(package, backup, tmp_path / "staging")
    assert (card / relative).read_bytes() == replacement
