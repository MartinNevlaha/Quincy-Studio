"""Template-based Slovak card text for a category.

Fills a fixed set of child-appropriate (ages 3-8) text slots from a
:class:`Category`'s name, description and riddle. Every field is a plain,
human-editable string -- the wizard lets the user change any of them before
synthesis. This module is stdlib-only.
"""
from __future__ import annotations

from dataclasses import dataclass

from .knowledge import Category


@dataclass(frozen=True, slots=True)
class CardText:
    """All spoken/label text for one card, in Slovak."""

    name_sk: str
    welcome_sk: str
    description_sk: str
    riddle_sk: str
    answer_sk: str
    step_sk: str
    praise_sk: str


def build_card_text(category: Category) -> CardText:
    """Fill the card-text templates from a category's fields."""
    name = category.name_sk
    if category.name_en is None:
        welcome = f"Ahoj! Dnes si spolu nakreslíme {name}."
        step = f"Nakreslíme {name}. Pozri sa na každý ťah."
        praise = f"Výborne! Spoločne sme nakreslili krásnu {name}."
    else:
        welcome = f"Ahoj! Dnes bude našou témou {name}."
        step = "Pozri sa na každý ťah a skús kresliť spolu so mnou."
        praise = "Výborne! Obrázok je hotový."
    return CardText(
        name_sk=name,
        welcome_sk=welcome,
        description_sk=category.description_sk,
        riddle_sk=category.riddle_sk,
        answer_sk=category.riddle_answer_sk,
        step_sk=step,
        praise_sk=praise,
    )
