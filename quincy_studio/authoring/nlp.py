"""Map a free-text Slovak input to a drawable :class:`Category`.

Handles diacritic-free input, synonyms/diminutives, and simple phrases
("nakresli mi mačku", "chcem obrázok jablka") by stripping a small stopword
set and matching the remainder against a category's name and synonyms. An
unknown object returns ``None`` -- the caller must warn, never silently draw
a different object. This module is stdlib-only.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .knowledge import Category, quickdraw_categories

# Slovak diacritics -> base latin letter (single canonical map).
_DIACRITICA: dict[str, str] = {
    "á": "a", "ä": "a", "č": "c", "ď": "d", "é": "e", "ĺ": "l", "í": "i",
    "ľ": "l", "ň": "n", "ó": "o", "ô": "o", "ŕ": "r", "š": "s", "ť": "t",
    "ú": "u", "ý": "y", "ž": "z",
}

# Draw/petition particles and the word "picture/drawing"; matched after
# normalization, so store them without diacritics.
_STOPWORDS: frozenset[str] = frozenset({
    "nakresli", "nakreslite", "mi", "mne", "chcem", "chceme",
    "obrazok", "obrazy", "kresbu", "kresba", "to",
})


@dataclass(frozen=True, slots=True)
class CategoryMatch:
    """A matched category with a 0..1 confidence."""

    category: Category
    confidence: float


def normalize_input(text: str) -> str:
    """Lowercase, strip Slovak diacritics and surrounding whitespace."""
    return "".join(_DIACRITICA.get(ch, ch) for ch in text.strip().lower())


def match_category(
    text: str,
    *,
    categories: Sequence[Category] | None = None,
    threshold: float = 0.5,
) -> CategoryMatch | None:
    """Return the category a Slovak phrase names, or ``None`` if unknown."""
    remainder = " ".join(
        token for token in normalize_input(text).split() if token not in _STOPWORDS
    )
    if categories is None:
        categories = quickdraw_categories()
    for category in categories:
        english = category.name_en or category.key.replace("_", " ")
        forms = {
            normalize_input(form)
            for form in (category.name_sk, english, category.key, *category.synonyms_sk)
        }
        if remainder in forms:
            return CategoryMatch(category, 1.0)
    return None
