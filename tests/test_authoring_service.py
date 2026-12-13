"""TDD tests for the end-to-end authoring service: word -> validated SD card.

Uses a fake drawing model and a fake synthesizer, so no GPU, torch, or real
TTS is involved. The base card is the user's own original (Effects/ +
Version.txt), as the real export requires.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from quincy_formats import backup_sd_image, validate_sd_image
from quincy_studio.audio.base import AudioBuffer
from quincy_studio.authoring.quincydraw import FakeModel
from quincy_studio.authoring.service import (
    ExportReport,
    NoDrawableVariantError,
    UnknownObjectError,
    create_card,
    export_card,
)


class FakeSynth:
    name = "fake"

    def available(self):
        return True

    def synthesize(self, text, *, voice, language="sk"):
        return AudioBuffer(samples=np.zeros(1000, dtype=np.float32), sample_rate=16000)


class OutOfWorkspaceModel:
    """Only variant is at the unreachable origin -- exercises the gate."""

    def generate(self, category, *, seed=None, count=4):
        return [[(0.0, 0.0), (0.1, 0.0)] for _ in range(count)]


def _minimal_base_card(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    effects = root / "Effects"
    effects.mkdir(exist_ok=True)
    (effects / "NL.snd").write_bytes(b"\x11\x00" * 8)
    (effects / "WS.snd").write_bytes(b"\x11\x00" * 8)
    tips = effects / "Tips"
    tips.mkdir(exist_ok=True)
    (tips / "TipA.snd").write_bytes(b"\x11\x00" * 8)
    (root / "Version.txt").write_text("117\n", encoding="utf-8")


def test_unknown_word_raises_and_writes_nothing(tmp_path):
    _minimal_base_card(tmp_path / "base")
    dest = tmp_path / "out"
    dest.mkdir()
    with pytest.raises(UnknownObjectError):
        create_card(
            "xyzzy", model=FakeModel(), synth=FakeSynth(),
            base_card=tmp_path / "base", dest=dest, backup_path=tmp_path / "backup",
        )
    assert list(dest.iterdir()) == []


def test_end_to_end_exports_validated_card(tmp_path):
    _minimal_base_card(tmp_path / "base")
    dest = tmp_path / "out"
    dest.mkdir()
    backup_sd_image(dest, tmp_path / "backup")

    report = create_card(
        "mačka", model=FakeModel(), synth=FakeSynth(),
        base_card=tmp_path / "base", dest=dest, backup_path=tmp_path / "backup",
    )

    assert isinstance(report, ExportReport)
    assert report.ok
    assert report.folder == "cat0000"
    assert (dest / "cat0000" / "01.ias").is_file()
    assert (dest / "cat0000" / "S00.snd").is_file()
    assert validate_sd_image(dest).ok


def test_no_drawable_variant_raises_and_writes_nothing(tmp_path):
    _minimal_base_card(tmp_path / "base")
    dest = tmp_path / "out"
    dest.mkdir()
    with pytest.raises(NoDrawableVariantError):
        create_card(
            "mačka", model=OutOfWorkspaceModel(), synth=FakeSynth(),
            base_card=tmp_path / "base", dest=dest, backup_path=tmp_path / "backup",
        )
    assert list(dest.iterdir()) == []


def test_apple_word_exports_a_card(tmp_path):
    _minimal_base_card(tmp_path / "base")
    dest = tmp_path / "out"
    dest.mkdir()
    backup_sd_image(dest, tmp_path / "backup")
    assert create_card(
        "nakresli mi jablko", model=FakeModel(), synth=FakeSynth(),
        base_card=tmp_path / "base", dest=dest, backup_path=tmp_path / "backup",
    ).ok


def test_export_creates_separate_card_folders_without_a_user_backup(tmp_path):
    base = tmp_path / "base"
    _minimal_base_card(base)
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    existing = downloads / "Version.txt"
    existing.write_text("unrelated", encoding="utf-8")

    def export(word):
        return export_card(word, model=FakeModel(), synth=FakeSynth(), base_card=base, parent=downloads)

    first = export("mačka")
    second = export("jablko")
    with pytest.raises(UnknownObjectError):
        export("xyzzy")

    assert first.dest != second.dest
    for report in (first, second):
        assert report.dest.parent == downloads
        assert (report.dest / "sd" / report.ias_path.lstrip("/")).is_file()
        assert validate_sd_image(report.dest / "sd").ok
    assert set(downloads.iterdir()) == {existing, first.dest, second.dest}
    assert existing.read_text(encoding="utf-8") == "unrelated"
    assert {path.name for path in base.iterdir()} == {"Effects", "Version.txt"}


def test_export_refuses_an_output_folder_inside_the_original_card(tmp_path):
    base = tmp_path / "base"
    _minimal_base_card(base)
    parent = base / "Effects"
    contents = sorted(parent.iterdir())
    with pytest.raises(ValueError, match="mimo pôvodnej SD karty"):
        export_card("mačka", model=FakeModel(), synth=FakeSynth(), base_card=base, parent=parent)
    assert sorted(parent.iterdir()) == contents


@pytest.mark.parametrize("with_base", [False, True])
def test_export_card_creates_editable_project_and_qr_without_changing_original(tmp_path, with_base):
    pytest.importorskip("qrcode")
    from quincy_studio.authoring import service
    from quincy_studio.packaging.quincy_pkg import unpack
    from quincy_studio.packaging.sd_lesson import stage_sd_lesson

    base = tmp_path / "original"
    _minimal_base_card(base)
    before = sorted(base.rglob("*"))
    result = service.export_card("mačka", model=FakeModel(), synth=FakeSynth(),
                                 base_card=base if with_base else None, parent=tmp_path)
    assert sorted(base.rglob("*")) == before
    assert result.dest.parent == tmp_path
    assert result.folder != "cat0000"
    package = result.dest / "karticka.quincy"
    assert unpack(package).projects()[0].title_sk == "mačka"
    assert f"!A{result.folder}" in (result.dest / "qr.svg").read_text()
    stage_sd_lesson(package, tmp_path / "staged")
    assert validate_sd_image(tmp_path / "staged").ok
    assert (result.dest / "sd/Effects").is_dir() == with_base
    if with_base:
        assert (result.dest / "sd/Version.txt").read_bytes() == (base / "Version.txt").read_bytes()
    with pytest.raises(ValueError, match="mimo"):
        service.export_card("mačka", model=FakeModel(), synth=FakeSynth(), base_card=base, parent=base)
