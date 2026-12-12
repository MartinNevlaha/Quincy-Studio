"""TDD test for the TTS -> human-approval wrapper.

The wrapper synthesizes one clip, normalizes it to the robot's .snd PCM, and
drives the ClipReview state machine all the way to SCHVÁLENÉ so the clip may
enter a content set -- the offline listening gate must run before export.
"""
from __future__ import annotations

import numpy as np

from quincy_studio.audio.base import AudioBuffer
from quincy_studio.audio.review import ClipState
from quincy_studio.authoring.voice import synthesize_and_approve


class FakeSynth:
    name = "fake"

    def available(self):
        return True

    def synthesize(self, text, *, voice, language="sk"):
        return AudioBuffer(samples=np.zeros(2000, dtype=np.float32), sample_rate=16000)


def test_synthesize_and_approve_yields_approved_clip():
    clip = synthesize_and_approve(
        FakeSynth(), "Ahoj", clip_id="/cat0000/intro.snd", engine="piper", model="lili"
    )
    assert clip.review.state is ClipState.SCHVALENE
    assert clip.review.engine == "piper"
    assert clip.review.model == "lili"
    pcm = clip.audio.pcm
    assert isinstance(pcm, (bytes, bytearray))
    assert len(pcm) > 0 and len(pcm) % 2 == 0
