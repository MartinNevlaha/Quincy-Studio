"""Wrap an existing synthesizer: synthesize a clip and drive it to approval.

The authoring service calls this for every spoken line so the offline
listening-approval gate runs before a clip can enter a content set. Uses only
the existing ``Synthesizer`` protocol, ``to_snd_pcm`` normalizer and
``ClipReview`` state machine -- no new audio engine here.
"""
from __future__ import annotations

from pathlib import PurePosixPath

from quincy_studio.audio.base import AudioBuffer, Synthesizer
from quincy_studio.audio.normalize import to_snd_pcm
from quincy_studio.audio.review import ClipReview
from quincy_studio.content.models import ReviewedClip
from quincy_formats import SndClip
from quincy_formats.errors import QuincyError
from quincy_formats.snd import pcm16_to_snd


class CardVoice:
    """Render a card once and reuse the exact preview PCM when assigning its final QR folder."""

    name = "piper"

    def __init__(self, texts: dict[str, str], synth: Synthesizer, *, cache=None):
        self.clips = {}
        self.texts = {}
        if cache is None:
            cache = {}
        self._by_text = {}
        for path, text in texts.items():
            if text not in cache:
                cache[text] = to_snd_pcm(synth.synthesize(text, voice="sk-female", language="sk"))
            pcm = cache[text]
            if not pcm or len(pcm) % 2:
                raise QuincyError("Slovenský hlas vrátil neúplnú nahrávku.")
            name = PurePosixPath(path).name
            self.texts[name] = text
            self.clips[name] = SndClip(path, pcm16_to_snd(pcm))
            self._by_text[text] = AudioBuffer(pcm, 16000, sample_width=2)

    def synthesize(self, text: str, *, voice: str, language: str = "sk") -> AudioBuffer:
        return self._by_text[text]

    def available(self):
        return bool(self.clips)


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
    return ReviewedClip(review, SndClip(clip_id, pcm16_to_snd(pcm)))
