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

from dataclasses import dataclass
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory, mkdtemp

from quincy_formats.sdimage import backup_sd_image
from quincy_studio.authoring.nlp import CategoryMatch
from quincy_studio.authoring.projects import (
    NoDrawableVariantError,
    UnknownObjectError,
    build_card_project,
)
from quincy_studio.authoring.quincydraw import DrawingModel
from quincy_studio.authoring.voice import synthesize_and_approve
from quincy_studio.content.build import plan_audio_texts
from quincy_studio.packaging.builder import build_complete_sd_image

# Re-exported so callers keep one import path for the authoring exceptions.
__all__ = [
    "create_card",
    "export_card",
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
    word: str,
    *,
    model: DrawingModel,
    synth,
    base_card: Path,
    parent: Path,
    variants: int = 4,
    seed: int | None = None,
) -> ExportReport:
    """Export a new standalone card folder under a user-selected directory."""
    parent = Path(parent).resolve()
    if parent.is_relative_to(Path(base_card).resolve()):
        raise ValueError("Vyberte priečinok mimo pôvodnej SD karty.")

    with TemporaryDirectory(prefix="quincy-card-backup-") as scratch:
        dest = Path(mkdtemp(prefix="Quincy-card-", dir=parent))
        try:
            backup = Path(scratch) / "backup"
            backup_sd_image(dest, backup)
            return create_card(
                word, model=model, synth=synth, base_card=base_card, dest=dest,
                backup_path=backup, variants=variants, seed=seed,
            )
        except Exception:
            rmtree(dest)
            raise
