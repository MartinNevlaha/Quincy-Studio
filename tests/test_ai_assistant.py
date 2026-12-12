"""Opt-in AI assistant: deterministic local templates, never network (TDD).

The assistant is experimental. Every generated project is
HARDWARE_VALIDATION_PENDING, carries no quality guarantee and must be reviewed
by a human before any SD write.
"""
from __future__ import annotations

import socket
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from quincy_formats import ContentSet, SndClip, validate_content_set
from quincy_studio.audio import ClipReview, UnapprovedClipError
from quincy_studio.content import ContentProject, required_clip_paths
from quincy_studio.content.models import ReviewedClip
from quincy_studio.qr.payload import format_payload

HEAVY_MODULES = ("torch", "sherpa_onnx", "numpy", "PySide6", "qrcode")
_PCM = b"\x00\x00" * 16


def _approved(paths) -> dict[str, ReviewedClip]:
    approvals: dict[str, ReviewedClip] = {}
    for path in paths:
        review = ClipReview(path)
        review.start_synthesis()
        review.mark_generated(engine="fake", model="fake-model")
        review.mark_listened()
        review.approve(timestamp="2026-11-27T00:00:00+00:00")
        approvals[path] = ReviewedClip(review, SndClip(path, _PCM))
    return approvals


def test_local_template_assistant_is_deterministic_and_makes_no_network_calls():
    from quincy_studio.ai.assistant import LocalTemplateAssistant

    assistant = LocalTemplateAssistant()
    with patch.object(socket, "create_connection", side_effect=AssertionError("network")) as create, \
         patch.object(socket.socket, "connect", side_effect=AssertionError("network")) as connect:
        first = assistant.generate("Vianočný stromček pre Anku")
        second = assistant.generate("Vianočný stromček pre Anku")

    assert first == second
    assert create.call_count == 0 and connect.call_count == 0
    assert isinstance(first, ContentProject)
    assert len(first.card_folder) == 7
    assert format_payload("A", first.card_folder).value == first.card_folder
    assert all(
        quiz.answer.isascii()
        for lesson in first.lesson_specs
        for quiz in lesson.quizzes
    )


def test_local_template_assistant_routes_slovak_prompts_to_builtin_templates():
    from quincy_studio.ai.assistant import LocalTemplateAssistant

    assistant = LocalTemplateAssistant()
    christmas = assistant.generate("vianočný stromček")
    alphabet = assistant.generate("slovenská abeceda")
    maths = assistant.generate("matematika")
    generic = assistant.generate("niečo nové")

    assert christmas.title_sk != alphabet.title_sk != maths.title_sk
    assert christmas.title_sk != generic.title_sk
    assert len({p.card_folder for p in (christmas, alphabet, maths, generic)}) == 4
    assert all(p.lesson_specs for p in (christmas, alphabet, maths, generic))


def test_local_template_assistant_outputs_pass_build_approval_and_validator(tmp_path: Path):
    from quincy_studio.ai.assistant import LocalTemplateAssistant

    assistant = LocalTemplateAssistant()
    project = assistant.generate("snehulák")
    content = assistant.assemble(
        project, _approved(required_clip_paths(project)), staging_root=tmp_path
    )

    assert isinstance(content, ContentSet)
    report = validate_content_set(content)
    assert report.ok, report.issues


def test_local_template_assistant_assemble_rejects_unapproved_clip(tmp_path: Path):
    from quincy_studio.ai.assistant import LocalTemplateAssistant

    assistant = LocalTemplateAssistant()
    project = assistant.generate("vianočný pozdrav")
    paths = required_clip_paths(project)
    path = paths[0]
    review = ClipReview(path)
    review.start_synthesis()
    review.mark_generated(engine="fake", model="fake-model")
    approvals = _approved(paths)
    approvals[path] = ReviewedClip(review, SndClip(path, _PCM))

    with pytest.raises(UnapprovedClipError):
        assistant.assemble(project, approvals, staging_root=tmp_path)


def test_network_assistant_is_opt_in_and_disabled_without_configuration():
    from quincy_studio.ai.assistant import NetworkAssistant

    with pytest.raises(NotImplementedError, match="opt-in"):
        NetworkAssistant()
    with pytest.raises(NotImplementedError, match="opt-in"):
        NetworkAssistant(endpoint="https://example.invalid")


def test_network_assistant_has_no_backend_even_when_explicitly_configured():
    from quincy_studio.ai.assistant import NetworkAssistant

    assistant = NetworkAssistant(endpoint="https://example.invalid", allow_network=True)
    with pytest.raises(NotImplementedError, match="no network backend"):
        assistant.generate("vianočný stromček")


def test_default_assistant_is_local_and_import_loads_no_heavy_dependencies():
    before = set(sys.modules)
    from quincy_studio import ai
    from quincy_studio.ai.assistant import AIAssistant, LocalTemplateAssistant, default_assistant

    newly_loaded = sorted(
        name for name in HEAVY_MODULES if name in sys.modules and name not in before
    )
    assert newly_loaded == [], newly_loaded
    assert ai.__doc__
    assert isinstance(default_assistant(), LocalTemplateAssistant)
    assert isinstance(default_assistant(), AIAssistant)


@pytest.mark.parametrize("name", ["AIAssistant", "LocalTemplateAssistant", "NetworkAssistant"])
def test_assistant_docstrings_disclose_experimental_status(name: str):
    from quincy_studio.ai import assistant as module

    doc = getattr(module, name).__doc__ or ""
    assert "experimental" in doc.casefold()
    assert "HARDWARE_VALIDATION_PENDING" in doc
    assert "review" in doc.casefold()
