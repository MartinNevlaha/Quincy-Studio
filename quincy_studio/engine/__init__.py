"""Qt-free operation contract for Quincy Studio's offline Python engine."""

from __future__ import annotations

from quincy_studio.ai.vision import DrawingClassifier, OnnxDrawingClassifier, Recognition
from quincy_studio.audio.base import AudioBuffer, DEFAULT_LANGUAGE, Synthesizer
from quincy_studio.authoring.lesson import generate_lesson as plan_lesson
from quincy_studio.authoring.quincydraw import PathPoints
from quincy_studio.authoring.service import (
    ExportReport,
    NoDrawableVariantError,
    UnknownObjectError,
    create_card,
    export_card,
)
from quincy_studio.authoring.validation import validate_drawing
from quincy_studio.engine.theme_pack import build_theme_pack
from quincy_studio.packaging.quincy_pkg import pack, unpack

CONTRACT_VERSION = 1


def synthesize(
    synthesizer: Synthesizer, text: str, *, voice: str, language: str = DEFAULT_LANGUAGE,
) -> AudioBuffer:
    """Produce audio for preview or later approval with the supplied adapter."""
    return synthesizer.synthesize(text, voice=voice, language=language)


def recognize_drawing(
    classifier: OnnxDrawingClassifier | DrawingClassifier,
    strokes: list[PathPoints],
    *,
    max_uncertainty: float = 0.6,
) -> Recognition:
    """Return the classifier's prediction, including its uncertainty or abstention."""
    return classifier.recognize(strokes, max_uncertainty=max_uncertainty)


__all__ = [
    "CONTRACT_VERSION",
    "create_card",
    "export_card",
    "build_theme_pack",
    "ExportReport",
    "UnknownObjectError",
    "NoDrawableVariantError",
    "validate_drawing",
    "synthesize",
    "recognize_drawing",
    "plan_lesson",
    "pack",
    "unpack",
    "OnnxDrawingClassifier",
]
