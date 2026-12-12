"""TDD tests for the drawing-model interface and its fake/gallery backends."""
from __future__ import annotations

import json

from quincy_studio.authoring.knowledge import CATEGORIES, Category
from quincy_studio.authoring.quincydraw import FakeModel, GalleryModel


def _cat() -> Category:
    return next(c for c in CATEGORIES if c.key == "cat")


def test_fake_model_is_deterministic_and_seeded():
    a = FakeModel().generate(_cat(), seed=1, count=4)
    b = FakeModel().generate(_cat(), seed=1, count=4)
    c = FakeModel().generate(_cat(), seed=2, count=4)
    assert a == b
    assert a != c
    assert len(a) == 4
    assert all(len(stroke) >= 2 for stroke in a)


def test_gallery_model_returns_nothing_without_art(tmp_path):
    # Plan 1 ships no bundled art; absence is a clean empty result, not an error.
    model = GalleryModel(tmp_path)
    assert model.generate(_cat()) == []
    assert model.generate_drawings(_cat()) == []


def test_gallery_returns_every_stroke_as_one_drawing(tmp_path):
    gallery = tmp_path / "gallery"
    gallery.mkdir()
    drawing = [[(1, 13), (2, 13)], [(3, 14), (3, 15)]]
    (gallery / "cat.json").write_text(json.dumps(drawing))

    model = GalleryModel(tmp_path)
    assert model.generate(_cat(), count=1) == [tuple(drawing[0])]
    assert model.generate_drawings(_cat(), count=1) == [drawing]
