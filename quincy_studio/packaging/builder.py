"""Assemble, validate and safely write complete SD content images.

A :class:`~quincy_formats.ContentSet` is built through
:func:`quincy_studio.content.build_content`, validated with
:func:`quincy_formats.validate_content_set` and written with
:func:`quincy_formats.write_content_set` (dry-run by default, a verified backup
required for an apply run, no deletes, SHA-256 verified afterwards).

HARDWARE_VALIDATION_PENDING: ``Version.txt`` version semantics for custom
content are unverified — the shipped card states "the program will check the
content version" (ADR-006). The exact-case spelling ``Version.txt`` is kept
verbatim because VFAT names are case-sensitive to the firmware's lookups.
New 7-character folders, ``B:`` semantics, quiz tokens and PMD geometry also
remain unverified until the physical test procedure in
``docs/hardware-validation.md`` is completed. No cloud/network is used.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from quincy_formats import (
    Card,
    ContentSet,
    ValidationIssue,
    WriteReport,
    build_manifest,
    read_manifest,
    validate_content_set,
    validate_sd_image,
    write_content_set,
    write_manifest,
)
from quincy_formats.errors import QuincyError
from quincy_formats.snd import pcm16_to_snd
from quincy_studio.audio import Synthesizer
from quincy_studio.content import ContentProject, build_content

VERSION_FILENAME = "Version.txt"


class PackagingError(QuincyError):
    """Base class for SD-image packaging failures."""


class ContentValidationError(PackagingError):
    """A staged content set failed validation; nothing was written."""

    def __init__(self, issues: tuple[ValidationIssue, ...]) -> None:
        self.issues = issues
        details = "; ".join(
            f"{issue.code}@{issue.path}: {issue.message}" for issue in issues[:5]
        ) or "no details"
        super().__init__(f"content set failed validation: {details}")


class VersionFileNameError(PackagingError):
    """A wrong-case version file was found instead of the exact ``Version.txt``."""

    def __init__(self, root: Path) -> None:
        self.root = root
        super().__init__(
            f"{root}: use the exact-case name {VERSION_FILENAME!r}; "
            "case variants are HARDWARE_VALIDATION_PENDING"
        )


class ContentLanguageMismatchError(PackagingError):
    """The requested image language differs from the staged content language."""

    def __init__(self, expected: str, actual: str) -> None:
        self.expected = expected
        self.actual = actual
        super().__init__(
            f"language mismatch: requested {expected!r} image but content is {actual!r}"
        )


@dataclass(frozen=True, slots=True)
class BilingualBuild:
    """Result of one bilingual export: two independent, separately validated images."""

    sk: WriteReport
    en: WriteReport
    sk_staging: Path
    en_staging: Path
    sk_root: Path
    en_root: Path
    sk_content: ContentSet
    en_content: ContentSet


def stage_content_set(
    project: ContentProject,
    *,
    approved_clips: dict,
    synthesizer: Synthesizer | None = None,
    staging_root: Path | None = None,
) -> ContentSet:
    """Stage a project through :func:`build_content` without touching an SD card."""
    return build_content(
        project, synthesizer, approved_clips=approved_clips, staging_root=staging_root
    )


def _check_version_case(root: Path) -> None:
    """Refuse a case variant such as ``version.txt`` in place of ``Version.txt``."""
    if (root / VERSION_FILENAME).is_file():
        return
    if any(path.is_file() and path.name.lower() == VERSION_FILENAME.lower()
           for path in root.iterdir()):
        raise VersionFileNameError(root)


def _as_content_set(
    source: ContentProject | ContentSet,
    *,
    language: str,
    approved_clips: dict | None,
    synthesizer: Synthesizer | None,
) -> ContentSet:
    if isinstance(source, ContentSet):
        content = source
    else:
        if approved_clips is None:
            raise PackagingError(
                "a ContentProject needs human-approved clips before it can be staged"
            )
        content = stage_content_set(
            source, approved_clips=approved_clips, synthesizer=synthesizer
        )
    if content.language != language:
        raise ContentLanguageMismatchError(language, content.language)
    return content


def build_sd_image(
    project_or_set: ContentProject | ContentSet,
    dest: Path,
    *,
    dry_run: bool = True,
    backup_path: Path | None = None,
    language: str = "sk",
    approved_clips: dict | None = None,
    synthesizer: Synthesizer | None = None,
) -> WriteReport:
    """Build, validate and (optionally) write one complete SD image.

    ``dry_run`` defaults to ``True``. An apply run without ``backup_path`` is
    refused by :func:`write_content_set`; no ``allow_unverified`` escape hatch
    is exposed here. ``language`` names the image being produced (ADR-003: one
    self-contained image per language, never a runtime toggle) and must match
    the staged content language.
    """
    content = _as_content_set(
        project_or_set,
        language=language,
        approved_clips=approved_clips,
        synthesizer=synthesizer,
    )
    _check_version_case(content.staging_root)
    report = validate_content_set(content)
    if not report.ok:
        raise ContentValidationError(report.issues)
    return write_content_set(
        content, dest, dry_run=dry_run, backup_path=backup_path
    )


def _seed_base_effects(base_card: Path, staging: Path) -> None:
    """Copy the firmware ``Effects/`` infrastructure from a base card into staging.

    A generated language set only carries its own delta (card folders, the
    wrong-answer sound and per-token tips). The robot also reads system sounds
    from the card (power on/off, card detection, pen setup, ``NL.snd``, the
    ``Tips`` and ``VerNums`` sets). Seeding them from the user's own original
    card makes the image self-contained without redistributing any bundled
    audio (ADR-007). This runs BEFORE the SK content is staged so the language
    delta overlays (overwrites) the matching base files instead of the reverse.
    """
    effects = base_card / "Effects"
    if not effects.is_dir():
        raise PackagingError(
            f"base card {base_card}: missing 'Effects/' firmware infrastructure"
        )
    target = staging / "Effects"
    for path in effects.rglob("*"):
        if path.is_file():
            destination = target / path.relative_to(effects)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)


def overlay_firmware_effects(firmware_effects: Mapping[str, bytes], base_card: Path) -> None:
    """Overlay SK firmware *spoken* effects onto a base card's ``Effects/``.

    The seeded firmware ``Effects/`` infrastructure comes from the user's own
    original card and is English. Most of it is non-speech (beeps, key/click
    tones, power on/off chimes, motor/self-test sounds) and stays as-is, but a
    handful are spoken sentences the firmware reads from the card -- pen setup
    (``SetupPenSound``/``SetupPenSound2``/``SetupPenSuccess``), card errors
    (``CardCotentNFSound``/``CardNotSupportSound``/``CardUnrecogSound``/
    ``CardFinishSound``), battery status (``BatEmptySound``/``BatFullSound``/
    ``BatLowSound``) and the version announcement (``VerNums/Version.snd``).
    For a fully Slovak image those must be Slovak too. ``firmware_effects`` maps
    card-relative ``Effects/`` paths (``"SetupPenSound.snd"``,
    ``"VerNums/Version.snd"``) to synthesized 16 kHz mono int16 LE PCM. Each is
    written under ``base_card/Effects`` (parent dirs created), overwriting the
    English bytes; every other base file is left untouched. This must run
    before the base is seeded, so the SK spoken effects survive as the shipped
    firmware sounds (the per-card language delta only overlays NL/WS/Tips).
    """
    effects = base_card / "Effects"
    for rel, data in firmware_effects.items():
        target = effects / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(pcm16_to_snd(bytes(data)))


def combine_content_sets(
    sets: Sequence[ContentSet], *, language: str = "sk", staging_root: Path | None = None,
) -> ContentSet:
    """Merge several single-card :class:`ContentSet` objects into one image.

    A complete SD image (ADR-003) carries every card folder plus a single
    shared ``Effects/`` overlay. This copies each set's staged files into one
    common staging root and unions their :class:`Card` metadata, then rebuilds
    the manifest. A byte-level conflict -- the same relative path staged by two
    cards with different bytes -- raises :class:`PackagingError`, because one
    image can ship only one copy of a shared file. That is the guard that
    forces a shared effect (``NL``/``WS``/``Tips``) to a single translation for
    the whole set instead of per-card variants. Sets staged in ``language`` are
    combined; a mismatched-language set is rejected.
    """
    combined = Path(tempfile.mkdtemp(prefix="quincy-combined-")) if staging_root is None else Path(staging_root)
    if staging_root is not None:
        combined.mkdir()
    cards: list[Card] = []
    for content in sets:
        if content.language != language:
            raise ContentLanguageMismatchError(language, content.language)
        for path in content.staging_root.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(content.staging_root)
            target = combined / relative
            if target.is_file() and target.read_bytes() != path.read_bytes():
                raise PackagingError(
                    f"conflicting content for {relative.as_posix()}: two cards "
                    "staged the same file with different bytes; a shared effect "
                    "(NL/WS/Tips) needs one translation for the whole set"
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        cards.extend(content.cards)
    return ContentSet(
        language, combined, tuple(cards), build_manifest(combined, language=language)
    )


def _stage_sk_content(
    project_or_set: ContentProject | ContentSet,
    staging: Path,
    *,
    language: str,
    approved_clips: dict | None,
    synthesizer: Synthesizer | None,
) -> ContentSet:
    """Stage the SK language content into ``staging`` (over the seeded base)."""
    if isinstance(project_or_set, ContentSet):
        if project_or_set.language != language:
            raise ContentLanguageMismatchError(language, project_or_set.language)
        for path in project_or_set.staging_root.rglob("*"):
            if path.is_file() and path.name != "manifest.json":
                target = staging / path.relative_to(project_or_set.staging_root)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
        return project_or_set
    if approved_clips is None:
        raise PackagingError(
            "a ContentProject needs human-approved clips before it can be staged"
        )
    if project_or_set.language != language:
        raise ContentLanguageMismatchError(language, project_or_set.language)
    return build_content(
        project_or_set, synthesizer, approved_clips=approved_clips, staging_root=staging
    )


def _stage_prepared_dir(source_dir: Path, staging: Path, *, language: str) -> str:
    """Overlay a prepared, already-staged content-set directory onto the base.

    Accepts a directory (as the CLI passes it) that already carries the SK
    delta and, optionally, a ``manifest.json`` whose language is reused. No
    approval or synthesis happens here; the content was validated when staged.
    Returns the resolved content language.
    """
    source_dir = Path(source_dir)
    if not source_dir.is_dir():
        raise PackagingError(f"content set {source_dir}: not a directory")
    manifest_path = source_dir / "manifest.json"
    content_language = (
        read_manifest(manifest_path).language or language
        if manifest_path.is_file()
        else language
    )
    for path in source_dir.rglob("*"):
        if path.is_file() and path.name != "manifest.json":
            target = staging / path.relative_to(source_dir)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    return content_language


def build_complete_sd_image(
    project_or_set: ContentProject | ContentSet | Path,
    base_card: Path,
    dest: Path,
    *,
    dry_run: bool = True,
    backup_path: Path | None = None,
    language: str = "sk",
    approved_clips: dict | None = None,
    synthesizer: Synthesizer | None = None,
) -> WriteReport:
    """Build a complete, self-contained SD image from a base card + SK content.

    Per ADR-003 each language is one complete image. This seeds the firmware
    ``Effects/`` infrastructure from ``base_card`` (the user's own original
    card, never a bundled asset) and overlays the staged language content on
    top, so the result runs on a blank card, not only layered over the original.
    The first argument is a ``ContentProject`` (authored here), a pre-staged
    ``ContentSet``, or a prepared content-set directory (as the CLI passes it).
    The original ``Version.txt`` is preserved as firmware version metadata
    rather than overwritten with the authoring version. The whole image (base +
    content) is validated before any write; dry-run defaults to ``True`` and an
    apply run requires a verified ``backup_path``.
    """
    base_card = Path(base_card)
    with tempfile.TemporaryDirectory(prefix="quincy-complete-") as temporary:
        staging = Path(temporary)
        _seed_base_effects(base_card, staging)
        if isinstance(project_or_set, Path):
            content_language = _stage_prepared_dir(project_or_set, staging, language=language)
            cards = None
        else:
            content = _stage_sk_content(
                project_or_set, staging,
                language=language, approved_clips=approved_clips, synthesizer=synthesizer,
            )
            content_language = content.language
            cards = content.cards
        base_version = base_card / VERSION_FILENAME
        if base_version.is_file():
            shutil.copy2(base_version, staging / VERSION_FILENAME)
        complete_manifest = build_manifest(staging, language=content_language)
        _check_version_case(staging)
        if cards is not None:
            prepared = ContentSet(content_language, staging, cards, complete_manifest)
            report = validate_content_set(prepared)
            source = prepared
        else:
            report = validate_sd_image(staging, manifest=complete_manifest)
            write_manifest(complete_manifest, staging / "manifest.json")
            source = staging
        if not report.ok:
            raise ContentValidationError(report.issues)
        return write_content_set(source, dest, dry_run=dry_run, backup_path=backup_path)


def _normalize_pair(projects) -> dict[str, ContentProject | ContentSet]:
    if isinstance(projects, Mapping):
        pair = (projects.get("sk"), projects.get("en"))
    elif isinstance(projects, Sequence) and not isinstance(projects, (str, bytes)):
        values = tuple(projects)
        pair = (values[0], values[1]) if len(values) == 2 else (None, None)
    else:
        pair = (None, None)
    missing = [
        name for name, value in zip(("sk", "en"), pair) if value is None
    ]
    if missing:
        raise PackagingError(
            "bilingual export needs both 'sk' and 'en' projects; missing: "
            + ", ".join(missing)
        )
    return {"sk": pair[0], "en": pair[1]}


def _prepare_source(
    language: str,
    source: ContentProject | ContentSet,
    clips: Mapping[str, dict],
    synthesizer: Synthesizer | None,
) -> ContentSet:
    """Return a validated-language content set for one side of the pair."""
    if isinstance(source, ContentSet):
        return source
    if language not in clips:
        raise PackagingError(
            f"{language}: approved clips are required for a ContentProject"
        )
    return stage_content_set(
        source,
        approved_clips=clips[language],
        synthesizer=synthesizer,
        staging_root=Path(tempfile.mkdtemp(prefix=f"quincy-{language}-")),
    )


def build_bilingual_pair(
    projects: Mapping[str, ContentProject | ContentSet] | Sequence,
    dest_root: Path,
    *,
    dry_run: bool = True,
    backup_paths: Mapping[str, Path] | None = None,
    approved_clips: Mapping[str, dict] | None = None,
    synthesizer: Synthesizer | None = None,
) -> BilingualBuild:
    """Build two independent images at ``SD_sk`` and ``SD_en`` under ``dest_root``.

    Per ADR-003 there is no runtime language toggle: the SK and EN images have
    separate roots, separate voice assets and separate manifests, each passing
    its own validation and write gate.
    """
    sources = _normalize_pair(projects)
    clips = approved_clips or {}
    backups = backup_paths or {}
    reports: dict[str, WriteReport] = {}
    stagings: dict[str, Path] = {}
    contents: dict[str, ContentSet] = {}
    for language in ("sk", "en"):
        content = _prepare_source(language, sources[language], clips, synthesizer)
        stagings[language] = content.staging_root
        contents[language] = content
        reports[language] = build_sd_image(
            content,
            dest_root / f"SD_{language}",
            dry_run=dry_run,
            backup_path=backups.get(language),
            language=language,
        )
    dest_root = Path(dest_root)
    return BilingualBuild(
        sk=reports["sk"],
        en=reports["en"],
        sk_staging=stagings["sk"],
        en_staging=stagings["en"],
        sk_root=dest_root / "SD_sk",
        en_root=dest_root / "SD_en",
        sk_content=contents["sk"],
        en_content=contents["en"],
    )
