"""End-to-end authoring service: a Slovak word -> a validated, exported SD card.

This is the single orchestration entry point the GUI wizard and the CLI call.
It composes the already-tested authoring pieces -- NLP matching, the drawing
model, the validation gate, the card-text templates, the plan's authoritative
clip list, the TTS-to-approval wrapper and the packaging builder -- into one
word->card flow. It adds no new model, no new audio engine and no new format.

The project-building half lives in :func:`build_card_project` (shared with the
theme-pack generator); this module owns audio approval and the SD export.

Export safety (invariants, all tested):
- An unknown word raises :class:`UnknownObjectError` and writes nothing -- the
  tool never silently substitutes a different object.
- A drawing is exported only if at least one generated variant passes the
  validation gate (reachable workspace + canvas bounds + size); if none do,
  :class:`NoDrawableVariantError` is raised and nothing is written.
- The whole image is validated before any write; applying requires the user's
  own original ``base_card`` (the firmware ``Effects/`` it seeds from) and a
  verified ``backup_path`` of the destination, so an export never damages an
  existing card.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from quincy_formats import backup_sd_image, validate_content_set

from quincy_studio.authoring.drawing_steps import drawing_steps
from quincy_studio.authoring.lettering import LETTER_NAMES, draw_letter
from quincy_studio.authoring.nlp import CategoryMatch
from quincy_studio.authoring.projects import (
    NoDrawableVariantError,
    UnknownObjectError,
    build_card_project,
)
from quincy_studio.authoring.quincydraw import DrawingModel
from quincy_studio.authoring.voice import synthesize_and_approve
from quincy_studio.content.build import build_content, plan_audio_texts
from quincy_studio.content.models import ContentProject
from quincy_studio.packaging.builder import ContentValidationError, build_complete_sd_image
from quincy_studio.packaging.quincy_pkg import pack
from quincy_studio.qr.payload import format_payload, sk_answer_to_ascii
from quincy_studio.qr.render import render_card_sheet

# Re-exported so callers keep one import path for the authoring exceptions.
__all__ = [
    "create_card",
    "export_card",
    "export_card_project",
    "ExportReport",
    "UnknownObjectError",
    "NoDrawableVariantError",
]


@dataclass(frozen=True, slots=True)
class ExportReport:
    """Outcome of a successful :func:`create_card` export."""

    ok: bool
    folder: str
    dest: Path
    ias_path: str
    pmd_path: str
    clip_count: int


def approve_project_audio(
    project, synth, *, voice: str = "sk-female", engine: str = "piper", model_name: str = "lili",
):
    """Prepare and validate the audio clips required by the existing build plan."""
    return {
        path: synthesize_and_approve(
            synth, spoken, clip_id=path, engine=engine, model=model_name, voice=voice
        )
        for path, spoken in plan_audio_texts(project).items()
    }


def create_card(
    word: str,
    *,
    model: DrawingModel,
    synth,
    base_card: Path,
    dest: Path,
    folder: str | None = None,
    title_sk: str | None = None,
    voice: str = "sk-female",
    engine: str = "piper",
    model_name: str = "lili",
    backup_path: Path | None = None,
    variants: int = 4,
    seed: int | None = None,
    match: CategoryMatch | None = None,
) -> ExportReport:
    """Turn a Slovak ``word`` into a validated, exported drawing card.

    Steps, each guarded so a failure raises and writes nothing:

    1. Build the card :class:`ContentProject` via :func:`build_card_project`
       (NLP match, gate-valid variant, PMD, text). Unknown -> ``UnknownObjectError``;
       no drawable variant -> ``NoDrawableVariantError``.
    2. Synthesize + drive to approval exactly the clips the plan references.
    3. Build and apply the complete SD image over ``base_card`` into ``dest``.

    ``synth`` is any object honouring the ``Synthesizer`` protocol. ``backup_path``
    must be a backup of the (empty or previous) ``dest``; the apply run is
    refused otherwise, so an export never clobbers a card without a restore.
    """
    base_card, dest = Path(base_card), Path(dest)
    project = build_card_project(
        word, model=model, folder=folder, title_sk=title_sk,
        variants=variants, seed=seed, match=match,
    )

    project = standalone_card(project)
    approvals = approve_project_audio(project, synth, voice=voice, engine=engine, model_name=model_name)

    build_complete_sd_image(
        project,
        base_card,
        dest,
        dry_run=False,
        backup_path=backup_path,
        approved_clips=approvals,
        synthesizer=synth,
    )

    return ExportReport(
        ok=True,
        folder=project.card_folder,
        dest=dest,
        ias_path=f"/{project.card_folder}/01.ias",
        pmd_path=f"/{project.card_folder}/L0D0.pmd",
        clip_count=len(approvals),
    )


def export_card(
    word: str, *, model: DrawingModel, synth, base_card: Path | None, parent: Path,
    variants: int = 4, seed: int | None = None,
) -> ExportReport:
    """Create an independent editable card and QR sheet in a fresh directory."""
    project = build_card_project(word, model=model, variants=variants, seed=seed)
    return export_card_project(project, synth=synth, base_card=base_card, parent=parent)


def standalone_card(project: ContentProject) -> ContentProject:
    """Self-contained drawing card. Answer with the initial and write it below the picture."""
    lesson, = project.lesson_specs
    quiz, = lesson.quizzes
    step, = lesson.steps
    initial = project.title_sk[0].upper()
    token = sk_answer_to_ascii(initial).lower()
    spoken = LETTER_NAMES[initial]
    clue = quiz.prompt_sk
    if clue == "Ako sa volá obrázok, ktorý sme nakreslili?":
        clue = "Čo sme nakreslili?"
    prompt = f"{clue} Prilož kartičku s prvým písmenom."
    tip = f"Nájdi písmeno {spoken}, ako {project.title_sk}."
    if not initial.isascii():
        tip += f" Použi kartičku s písmenom {LETTER_NAMES[token.upper()]}."
    if project.title_en == "saint_nicholas":
        tip = "Em, ako mama, med a Mikuláš."
    elif project.title_en == "snake":
        tip = "Há, ako had, hora a hruška."
    # FLUX drawings occupy y=11..17 cm. Even the tallest accent stays below them.
    answer_drawing = draw_letter(initial, right=3.4, top=17.85, width=0.8, height=1.05, refine=True)
    lesson = replace(
        lesson, prompt=None, drawing=answer_drawing,
        steps=drawing_steps(step.drawing, project.title_sk, project.title_en),
        quizzes=(replace(quiz, answer=token, prompt_sk=prompt, tip_sk=tip,
                         wrong_sk="To nebolo ono. Skús to ešte raz."),),
    )
    return replace(project, lesson_specs=(lesson,))


def export_card_project(
    project: ContentProject, *, synth, base_card: Path | None, parent: Path,
) -> ExportReport:
    """Add voice and QR codes to the selected project without running the model again."""
    parent = Path(parent).resolve()
    if base_card is not None and parent.is_relative_to(Path(base_card).resolve()):
        raise ValueError("Vyberte priečinok mimo pôvodnej SD karty.")
    folder = "q" + uuid4().hex[:6]
    project = replace(project, card_folder=folder)
    project = standalone_card(project)
    quiz, = project.lesson_specs[0].quizzes
    destination = parent / f"Quincy-{folder}"
    with TemporaryDirectory(prefix=".quincy-card-", dir=parent) as temp:
        stage = Path(temp)
        bundle = stage / "bundle"
        bundle.mkdir()
        approvals = approve_project_audio(project, synth)
        content = build_content(project, approved_clips=approvals, staging_root=stage / "assets")
        validation = validate_content_set(content)
        if not validation.ok:
            raise ContentValidationError(validation.issues)
        pack(content.staging_root, bundle / "karticka.quincy", title=project.title_sk, projects=(project,))
        render_card_sheet(
            [format_payload("A", folder), format_payload("B", quiz.answer)],
            labels=[project.title_sk.capitalize(), f"Odpoveď · {project.title_sk[0].upper()}"], out_path=bundle / "qr.svg",
        )
        if base_card is not None:
            sd, backup = bundle / "sd", stage / "backup"
            sd.mkdir()
            backup_sd_image(sd, backup)
            report = build_complete_sd_image(content, base_card, sd, dry_run=False, backup_path=backup)
            if not report.manifest_ok:
                raise ContentValidationError(report.issues)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        bundle.rename(destination)
    return ExportReport(True, folder, destination, f"/{folder}/01.ias", f"/{folder}/L0D0.pmd", len(approvals))
