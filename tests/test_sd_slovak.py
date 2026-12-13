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


def test_studio_pack_rebuilds_quiz_locally_and_never_distributes_stock_programs(tmp_path, editions):
    import json
    from hashlib import sha256
    from quincy_studio.packaging.quincy_pkg import pack
    from quincy_studio.packaging.sd_slovak import localize_spelling

    original = editions[0]
    program = original / "base000/01.ias"
    drawing = b"{[P:/Effects/PowerOnSound.snd][B:]}\r\n"
    program.write_bytes(drawing + b"{[P:/base000/L00.snd]}\r\n{[C:a][a:/base000/L01.snd]}\r\n")
    output = localize_spelling(program.read_bytes(), "base000", "Č")
    assert output.startswith(drawing.replace(b"\r\n", b"\n") + b"{[P:/base000/K00.snd]}\n")
    assert b"[C:c]" in output and b"/Effects/Tips/U10C.snd" in output and b"L00" not in output
    source = tmp_path / "overlay"
    (source / "base000").mkdir(parents=True)
    (source / "Effects/Tips").mkdir(parents=True)
    files = ("base000/K00.snd", "base000/K01.snd", "Effects/WS.snd", "Effects/Tips/U10C.snd")
    for filename in files:
        (source / filename).write_bytes(bytes((3, 0)))
    from quincy_formats import PmdDrawing, PmdSegment, PmdPoint
    from quincy_formats.pmd import write_pmd
    write_pmd(source / "base000/K01.pmd", PmdDrawing(None, (PmdSegment((PmdPoint(60, 110),)),)))
    description = {
        "format": 2, "version": "117",
        "basis": {k: sha256((original / k).read_bytes()).hexdigest()
                  for k in ("base000/01.ias", "Effects/PowerOnSound.snd")},
        "spelling": {"base000/01.ias": ["Č", sha256(output).hexdigest()]},
        "changes": {k: [None] for k in (*files, "base000/K01.pmd")},
    }
    (source / "slovak-update.json").write_text(json.dumps(description))
    package = pack(source, tmp_path / "studio.quincy", title="Hláskovanie")
    with ZipFile(package) as archive:
        assert all(not name.endswith(".ias") for name in archive.namelist())
    backup_sd_image(original, tmp_path / "backup")
    stage = tmp_path / "stage"
    assert stage_slovak_update(package, tmp_path / "backup", stage).ok
    assert (stage / "base000/01.ias").read_bytes() == output
    assert (tmp_path / "backup/base000/01.ias").read_bytes() == program.read_bytes()
    copytree(stage, original, dirs_exist_ok=True)
    backup_sd_image(original, tmp_path / "after")
    assert stage_slovak_update(package, tmp_path / "after", tmp_path / "repeat").ok
    assert not (tmp_path / "repeat/base000/01.ias").exists()
    program.write_bytes(b"custom program")
    backup_sd_image(original, tmp_path / "custom")
    with pytest.raises(ValueError, match="nezodpovedá"):
        stage_slovak_update(package, tmp_path / "custom", tmp_path / "invalid")


def test_slovak_audio_fix_is_reversible_and_idempotent(tmp_path, editions):
    from quincy_formats import validate_sd_image, write_content_set

    original, corrected, previous = editions
    sound = "Effects/PowerOnSound.snd"
    (previous / sound).write_bytes(b"\xf0\xff\x00\x00\x10\x00")
    (corrected / sound).write_bytes(b"\xff\x07\x00\x08\x01\x08")
    package = build_slovak_update(original, corrected, tmp_path / "sk.quincy", earlier=(previous,))
    assert [i.code for i in validate_sd_image(previous).issues] == ["SND_SAMPLE_RANGE"]
    backup = tmp_path / "backup"
    backup_sd_image(previous, backup)
    fix = tmp_path / "staging"
    assert stage_slovak_update(package, backup, fix).ok
    run = write_content_set(fix, previous, dry_run=False, backup_path=backup)
    assert run.manifest_ok and run.copied == (sound,)
    assert validate_sd_image(previous).ok
    assert (backup / sound).read_bytes() == b"\xf0\xff\x00\x00\x10\x00"
    after = tmp_path / "after"
    backup_sd_image(previous, after)
    repeat = tmp_path / "repeat"
    assert stage_slovak_update(package, after, repeat).ok
    assert not write_content_set(repeat, previous, backup_path=after).copied
