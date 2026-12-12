"""GUI-free authoring engine: word + drawing -> validated, exported card."""
from __future__ import annotations

from .knowledge import CATEGORIES, Category
from .nlp import CategoryMatch, match_category, normalize_input

__all__ = [
    "CATEGORIES",
    "Category",
    "CategoryMatch",
    "match_category",
    "normalize_input",
]
