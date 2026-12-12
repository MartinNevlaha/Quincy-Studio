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
