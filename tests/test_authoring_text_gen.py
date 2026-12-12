"""TDD tests for the template-based Slovak card-text generator."""
from __future__ import annotations

from dataclasses import astuple, fields

from quincy_studio.authoring.knowledge import CATEGORIES, Category
from quincy_studio.authoring.text_gen import CardText, build_card_text


def _cat() -> Category:
    return next(c for c in CATEGORIES if c.key == "cat")


def test_all_fields_present_and_nonempty():
    t = build_card_text(_cat())
    assert isinstance(t, CardText)
    for value in astuple(t):
        assert isinstance(value, str)
        assert value.strip()


def test_welcome_and_praise_name_the_object():
    t = build_card_text(_cat())
    assert "mačka" in t.welcome_sk.lower() or "mačk" in t.welcome_sk.lower()
    assert "mačka" in t.praise_sk.lower() or "mačk" in t.praise_sk.lower()


def test_fields_are_plain_editable_strings():
    t = build_card_text(_cat())
    for f in fields(t):
        assert isinstance(getattr(t, f.name), str)  # no markup, user-editable
