"""TDD test for plan_audio_texts: the authoritative path->text map of every
.snd a project's .ias will reference, so the authoring service can approve and
synthesize exactly the clips the builder needs (no more, no less)."""
from __future__ import annotations

from quincy_studio.authoring.knowledge import CATEGORIES
from quincy_studio.authoring.text_gen import build_card_text
from quincy_studio.content.build import plan_audio_texts
from quincy_studio.content.generators import generate_drawing_card

from quincy_formats import PmdPoint, PmdSegment


def _cat():
    return next(c for c in CATEGORIES if c.key == "cat")


def test_plan_audio_texts_lists_every_needed_clip():
    seg = PmdSegment((PmdPoint(50.0, 120.0), PmdPoint(60.0, 130.0)))
    project = generate_drawing_card(
        _cat(), [seg], folder="cat0000", title_sk="Mačka", text=build_card_text(_cat())
    )
    audio = plan_audio_texts(project)
    # intro, the drawing step, the quiz intro/prompt/answer, the shared
    # wrong-answer sound, and the token tip -- all must be present.
    assert "/cat0000/S00.snd" in audio
    assert "/cat0000/L0S0.snd" in audio
    assert "/cat0000/L0I.snd" in audio
    assert "/cat0000/L0Q0P.snd" in audio
    assert "/cat0000/L0Q0A.snd" in audio
    assert "/Effects/WS.snd" in audio
    assert "/Effects/Tips/TipA.snd" in audio
    assert audio["/cat0000/S00.snd"] == "Mačka"
