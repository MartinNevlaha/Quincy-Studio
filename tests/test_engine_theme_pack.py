"""TDD test for the theme-pack generator: one drawing-card project per word,
each with a unique auto-folder; a single unknown word fails the whole pack
(never silently drops or substitutes that card)."""
import pytest

from quincy_studio.authoring.quincydraw import FakeModel
from quincy_studio.authoring.service import UnknownObjectError
from quincy_studio.content.models import ContentCategory
from quincy_studio.engine.theme_pack import build_theme_pack


def test_theme_pack_one_project_per_word_with_unique_folders():
    packs = build_theme_pack(["mačka", "jablko"], model=FakeModel())
    assert [p.card_folder for p in packs] == ["tp00000", "tp00001"]
    assert all(p.category is ContentCategory.DRAWING for p in packs)
    assert [p.title_sk for p in packs] == ["mačka", "jablko"]


def test_theme_pack_with_one_unknown_word_fails_whole_pack():
    with pytest.raises(UnknownObjectError):
        build_theme_pack(["mačka", "xyzzy"], model=FakeModel())
