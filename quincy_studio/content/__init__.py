"""Offline SK content authoring: generators, script inventories and assembly.

Importing this package loads no heavy ML, GUI or numeric dependency.
HARDWARE_VALIDATION_PENDING: all generated robot-facing content is unverified.
"""

from .build import MissingApprovedClipError, build_content, required_clip_paths
from .localize import OriginalCardError, localize_original_card
from .generators import (
    generate_drawing,
    generate_english,
    generate_fairy_tales,
    generate_mathematics,
    generate_slovak_alphabet,
)
from .models import (
    AudioScript,
    ContentCategory,
    ContentProject,
    LessonSpec,
    QuizSpec,
    ReviewedClip,
    StepSpec,
    StoryBranch,
)
from .scripts import UnknownScriptError, load_scripts, script_path

__all__ = [
    "AudioScript",
    "ContentCategory",
    "ContentProject",
    "LessonSpec",
    "MissingApprovedClipError",
    "OriginalCardError",
    "QuizSpec",
    "ReviewedClip",
    "StepSpec",
    "StoryBranch",
    "UnknownScriptError",
    "build_content",
    "generate_drawing",
    "generate_english",
    "generate_fairy_tales",
    "generate_mathematics",
    "generate_slovak_alphabet",
    "load_scripts",
    "localize_original_card",
    "required_clip_paths",
    "script_path",
]
