"""TDD tests for the authoring category knowledge base + Slovak NLP matcher.

The matcher turns a free-text Slovak input (a word, a declined form, or a
simple phrase like "nakresli mi mačku") into a category, or None when the
object is unknown -- it must never silently pick a different object. These
tests use only pure Python; no GPU, Qt, or model.
"""
from __future__ import annotations

from quincy_studio.authoring.knowledge import CATEGORIES, Category, quickdraw_categories
from quincy_studio.authoring.nlp import match_category, normalize_input


def test_exact_headword_is_high_confidence():
    m = match_category("mačka")
    assert m is not None
    assert m.category.key == "cat"
    assert m.confidence == 1.0


def test_diacritic_free_input_matches():
    # A user who omits diacritics ("macka") still resolves.
    m = match_category("macka")
    assert m is not None and m.category.key == "cat"


def test_synonym_and_diminutive_match():
    m = match_category("mačička")
    assert m is not None and m.category.key == "cat"


def test_phrase_input_extracts_the_object():
    assert match_category("nakresli mi mačku").category.key == "cat"
    assert match_category("chcem obrázok jablka").category.key == "apple"


def test_unknown_word_returns_none():
    assert match_category("xyzzy") is None


def test_normalize_input_strips_diacritics_and_case():
    assert normalize_input("  MaČČka ") == "maccka"


def test_seed_categories_have_unique_seven_char_folders():
    keys = [c.key for c in CATEGORIES]
    assert len(keys) == len(set(keys))
    for c in CATEGORIES:
        assert len(c.folder_hint) == 7


def test_match_category_resolves_quickdraw_names_in_both_languages():
    assert match_category("nakresli bicykel").category.key == "bicycle"
    assert match_category("bicycle").category.name_sk == "bicykel"
    assert match_category("morska korytnacka").category.key == "sea_turtle"
    assert match_category("The Eiffel Tower").category.name_sk == "Eiffelova veža"
    assert match_category("mačička").category.folder_hint == "cat0000"


def test_quickdraw_categories_cover_the_inventory_and_unique_folders():
    categories = quickdraw_categories()
    assert len(categories) == len({category.key for category in categories}) == 345
    assert len({category.folder_hint for category in categories}) == 345
    assert all(len(category.folder_hint) == 7 for category in categories)
    for category in categories:
        assert match_category(category.name_sk).category == category


def test_match_category_keeps_explicit_inventory():
    assert match_category("bicykel", categories=CATEGORIES) is None
