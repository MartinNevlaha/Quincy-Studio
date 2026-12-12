"""TDD test for the reusable build_card_project: word -> ContentProject, without
audio or export. This is the shared core the engine service and theme-pack
generator both use, so there is one drawing-selection path, never two."""
import pytest

from quincy_studio.authoring.projects import build_card_project
from quincy_studio.authoring.quincydraw import FakeModel
from quincy_studio.authoring.service import UnknownObjectError, NoDrawableVariantError
from quincy_studio.content.models import ContentCategory


class OutOfWorkspaceModel:
    """Only variant is at the unreachable origin -- exercises the gate."""

    def generate(self, category, *, seed=None, count=4):
        return [[(0.0, 0.0), (0.1, 0.0)] for _ in range(count)]


def test_build_card_project_from_word_uses_category_folder():
    proj = build_card_project("mačka", model=FakeModel())
    assert proj.category is ContentCategory.DRAWING
    assert proj.card_folder == "cat0000"      # Category.folder_hint
    assert proj.title_sk == "mačka"
    assert len(proj.lesson_specs) == 1


def test_build_card_project_honours_caller_folder_and_title():
    proj = build_card_project("mačka", model=FakeModel(),
                              folder="custom0", title_sk="Moja mačka")
    assert proj.card_folder == "custom0"
    assert proj.title_sk == "Moja mačka"


def test_build_card_project_unknown_word_raises():
    with pytest.raises(UnknownObjectError):
        build_card_project("xyzzy", model=FakeModel())


def test_build_card_project_no_drawable_variant_raises():
    with pytest.raises(NoDrawableVariantError):
        build_card_project("mačka", model=OutOfWorkspaceModel())
