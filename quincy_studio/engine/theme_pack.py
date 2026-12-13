"""Theme-pack generator: a list of words -> one drawing card each.

Builds on the shared :func:`build_card_project`, so a theme pack never has a
second drawing-selection path. A single unknown word fails the whole pack -- it
is never silently dropped or replaced -- and every card gets a unique folder so
the pack's cards never collide when staged into one image.
"""
from __future__ import annotations

from quincy_studio.authoring.projects import UnknownObjectError, build_card_project
from quincy_studio.authoring.quincydraw import DrawingModel
from quincy_studio.authoring.service import standalone_card
from quincy_studio.content.models import ContentProject


def build_theme_pack(
    words: list[str],
    *,
    model: DrawingModel,
    folder_prefix: str = "tp",
) -> list[ContentProject]:
    """Return one drawing-card :class:`ContentProject` per word.

    Card ``i`` gets the folder ``f"{folder_prefix}{i:05d}"`` (7 chars, the QR
    ``!A`` payload length) so folders stay unique even when two words resolve
    to the same category. Any unknown word raises :class:`UnknownObjectError`
    from ``build_card_project`` and fails the whole pack -- no card is skipped
    or substituted.
    """
    if not isinstance(words, (list, tuple)):
        raise TypeError(f"build_theme_pack: words must be a list, got {type(words).__name__}")
    return [
        standalone_card(build_card_project(
            word, model=model, folder=f"{folder_prefix}{index:05d}"
        ))
        for index, word in enumerate(words)
    ]
