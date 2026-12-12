"""Experimental, opt-in assistant built from deterministic local templates.

This is NOT an LLM and makes NO network calls: it only routes a short Slovak
prompt to reviewed, offline content generators. Experimental; there is no
guarantee of quality and a human must review every generated project before
use. HARDWARE_VALIDATION_PENDING: folders, quiz answers and voice remain
unverified on the physical robot. Heavy dependencies are imported lazily.

``generate()`` returns only an authoring declaration; ``assemble()`` is the
single path to a staged content set and always runs ``build_content``, the
human listening-approval gate and ``validate_content_set``.
"""

from __future__ import annotations

import unicodedata
from typing import Protocol, runtime_checkable

_ROUTES = (
    (("vianoc", "stromcek", "snehul", "pozdrav", "christmas", "snowman"), "christmas"),
    (("abeceda", "alfabet", "pismen", "alphabet"), "alphabet"),
    (("matemat", "scit", "cislo", "math"), "math"),
    (("anglick", "english", "slovk"), "english"),
)


class ContentValidationError(ValueError):
    """A generated content set failed the offline validator; do not publish it."""


@runtime_checkable
class AIAssistant(Protocol):
    """Experimental opt-in assistant protocol, local templates by default.

    No network access, no quality guarantee; the user must review all output.
    HARDWARE_VALIDATION_PENDING applies to every robot-facing result.
    """

    def generate(self, prompt: str, *, language: str = "sk") -> ContentProject:
        """Return a new, human-reviewable project for a short prompt."""
        ...

    def assemble(
        self, project: ContentProject,
        approved_clips: dict[str, ClipReview | ReviewedClip], *,
        staging_root: Path | None = None,
    ) -> ContentSet:
        """Build through the approval gate and validator; return a staged set."""
        ...


def _fold(text: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", text.casefold())
        if char.isascii() and not unicodedata.combining(char)
    )


def _route(prompt: str) -> str:
    folded = _fold(prompt)
    for keywords, name in _ROUTES:
        if any(keyword in folded for keyword in keywords):
            return name
    return "generic"


def _generic_project(prompt: str) -> ContentProject:
    from quincy_studio.content.models import (
        ContentCategory, ContentProject, LessonSpec, QuizSpec, StepSpec,
    )

    return ContentProject(
        language="sk",
        category=ContentCategory.DRAWING,
        card_folder="gen0000",
        title_sk=f"Vlastná lekcia: {prompt.strip()[:120]}",
        title_en="Custom lesson",
        lesson_specs=(LessonSpec(
            prompt="Dnes nakreslíme jednoduchý obrázok.",
            steps=(StepSpec("Nakreslíme kruh a farebné detaily."),),
            quizzes=(QuizSpec(
                answer="a",
                prompt_sk="Bola to zábava?",
                correct_sk="Správne, bolo to zábavné.",
                tip_sk="Skús nakresliť niečo jednoduché.",
            ),),
        ),),
    )


def _validate_request(prompt: str, language: str) -> None:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("assistant.generate(): prompt must be a non-empty string")
    if language not in ("sk", "en"):
        raise ValueError(
            f"assistant.generate(): unsupported language {language!r}; expected 'sk' or 'en'"
        )


class LocalTemplateAssistant:
    """Experimental offline assistant using only deterministic local templates.

    No LLM, no network and no unverified capability claims. There is no
    guarantee of quality: a human must review every generated project and
    approve its speech before use. HARDWARE_VALIDATION_PENDING covers all
    robot-facing content produced from these templates.
    """

    def generate(self, prompt: str, *, language: str = "sk") -> ContentProject:
        from quincy_studio.content.extras import generate_christmas_pack
        from quincy_studio.content.generators import (
            generate_english, generate_mathematics, generate_slovak_alphabet,
        )

        _validate_request(prompt, language)
        route = _route(prompt)
        if route == "christmas":
            return generate_christmas_pack()
        if route == "alphabet":
            return generate_slovak_alphabet()
        if route == "math":
            return generate_mathematics()
        if route == "english":
            return generate_english()
        return _generic_project(prompt)

    def assemble(
        self, project: ContentProject,
        approved_clips: dict[str, ClipReview | ReviewedClip], *,
        staging_root: Path | None = None,
    ) -> ContentSet:
        from quincy_formats import validate_content_set
        from quincy_studio.content import build_content

        content = build_content(
            project, approved_clips=approved_clips, staging_root=staging_root
        )
        report = validate_content_set(content)
        if not report.ok:
            details = "; ".join(
                f"{issue.code}: {issue.message}"
                for issue in report.issues if issue.severity == "error"
            )
            raise ContentValidationError(
                f"generated content failed validation; do not publish: {details}"
            )
        return content


class NetworkAssistant:
    """Experimental OPT-IN stub; disabled by default, never used automatically.

    No network backend is implemented and no unverified capability is claimed.
    Instantiation requires an explicit endpoint plus ``allow_network=True``;
    generation still raises because there is no quality-guaranteed client.
    A human must review any output. HARDWARE_VALIDATION_PENDING applies.
    """

    def __init__(self, *, endpoint: str | None = None, allow_network: bool = False) -> None:
        if not (allow_network and endpoint):
            raise NotImplementedError(
                "NetworkAssistant is an experimental opt-in stub and is disabled by "
                "default: no network backend is implemented; use LocalTemplateAssistant "
                "or explicitly pass endpoint=... with allow_network=True after reviewing "
                "the unverified network path"
            )
        self.endpoint = endpoint
        self.allow_network = allow_network

    def generate(self, prompt: str, *, language: str = "sk") -> ContentProject:
        raise NotImplementedError(
            f"NetworkAssistant endpoint {self.endpoint!r}: no network backend is "
            "implemented; use LocalTemplateAssistant (offline deterministic templates)"
        )


def default_assistant() -> AIAssistant:
    """Return the offline local assistant; the network stub is never the default."""
    return LocalTemplateAssistant()
