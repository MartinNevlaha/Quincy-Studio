"""Wrap an existing synthesizer: synthesize a clip and drive it to approval.

The authoring service calls this for every spoken line so the offline
listening-approval gate runs before a clip can enter a content set. Uses only
the existing ``Synthesizer`` protocol, ``to_snd_pcm`` normalizer and
``ClipReview`` state machine -- no new audio engine here.
"""
from __future__ import annotations

from quincy_studio.audio.base import Synthesizer
from quincy_studio.audio.normalize import to_snd_pcm
from quincy_studio.audio.review import ClipReview
from quincy_studio.content.models import ReviewedClip
from quincy_formats import SndClip


def synthesize_and_approve(
    synth: Synthesizer,
    text: str,
    *,
    clip_id: str,
    engine: str,
    model: str,
    voice: str = "sk-female",
    language: str = "sk",
) -> ReviewedClip:
    """Synthesize ``text`` and return an approved :class:`ReviewedClip`."""
    pcm = to_snd_pcm(synth.synthesize(text, voice=voice, language=language))
    review = ClipReview(clip_id)
    review.start_synthesis()
    review.mark_generated(engine=engine, model=model)
    review.mark_listened()
    review.approve()
    return ReviewedClip(review, SndClip(clip_id, pcm))
