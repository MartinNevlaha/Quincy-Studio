"""TDD tests for SD-image packaging and the Slovak manifest report.

HARDWARE_VALIDATION_PENDING: every robot-facing effect of a generated image
(folder acceptance, ``Version.txt`` semantics, quiz tokens, PMD geometry) must
be confirmed on the physical device before publication. These tests use only
synthetic projects and ``tmp_path``; no SD card and no hardware are touched.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from quincy_formats.snd import pcm16_to_snd
from quincy_formats import (
    Card,
    ContentSet,
    PmdDrawing,
    PmdPoint,
    PmdSegment,
    SdImageError,
    SndClip,
    ValidationIssue,
    ValidationReport,
    WriteReport,
    backup_sd_image,
    build_manifest,
    parse_ias,
    serialize_pmd,
    validate_content_set,
    validate_sd_image,
    verify_manifest,
)
from quincy_studio.audio import ClipReview
from quincy_studio.content import (
    build_content,
    generate_english,
    generate_slovak_alphabet,
    localize_original_card,
    required_clip_paths,
)
from quincy_studio.content.models import ReviewedClip
from quincy_studio.qr.payload import format_payload
from quincy_studio.packaging import (
    BilingualBuild,
    ContentValidationError,
    PackagingError,
    VersionFileNameError,
    build_bilingual_pair,
    build_complete_sd_image,
    build_sd_image,
    combine_content_sets,
    overlay_firmware_effects,
    render_sd_manifest_report,
    stage_content_set,
)

_PCM = b"\x00\x00" * 16


def _clips_for(project) -> dict[str, ReviewedClip]:
    """Give every audio path a human-approved clip with tiny synthetic PCM."""
    result: dict[str, ReviewedClip] = {}
    for path in required_clip_paths(project):
        review = ClipReview(path)
        review.start_synthesis()
        review.mark_generated(engine="fake", model="fake-model")
        review.mark_listened()
        review.approve(timestamp="2026-11-27T00:00:00+00:00")
        result[path] = ReviewedClip(review, SndClip(path, _PCM))
    return result


def _seed_and_backup(root: Path, tmp_path: Path, tag: str) -> Path:
    root.mkdir(parents=True)
    (root / "seed.txt").write_text(tag, encoding="utf-8")
    backup = tmp_path / f"backup_{tag}"
    backup_sd_image(root, backup)
    return backup


def test_stage_content_set_produces_exact_case_valid_tree(tmp_path):
    project = generate_slovak_alphabet()
    stage = tmp_path / "stage"

    content = stage_content_set(project, approved_clips=_clips_for(project), staging_root=stage)

    assert isinstance(content, ContentSet)
    assert (stage / "Version.txt").is_file()
    assert not (stage / "version.txt").exists()
    ias = stage / project.card_folder / "01.ias"
    assert ias.is_file()
    assert parse_ias(ias.read_text(encoding="utf-8")).lines
    on_disk = {p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()}
    assert set(content.manifest.entries) == on_disk
    assert verify_manifest(stage, content.manifest).ok
    assert any(name.endswith(".snd") for name in on_disk)
    assert any(name.endswith(".pmd") for name in on_disk)


def test_stage_content_set_delegates_to_build_content(tmp_path):
    """The staging helper must stay identical to the public build_content path."""
    project = generate_slovak_alphabet()
    clips = _clips_for(project)
    staged = tmp_path / "staged"
    direct = tmp_path / "direct"

    via_helper = stage_content_set(project, approved_clips=clips, staging_root=staged)
    via_builder = build_content(project, approved_clips=_clips_for(project), staging_root=direct)

    assert via_helper.cards == via_builder.cards
    assert set(via_helper.manifest.entries) == set(via_builder.manifest.entries)


def test_build_sd_image_dry_run_writes_nothing(tmp_path):
    project = generate_slovak_alphabet()
    dest = tmp_path / "SD"
    dest.mkdir()
    original = dest / "Version.txt"
    original.write_text("original", encoding="utf-8")

    report = build_sd_image(project, dest, approved_clips=_clips_for(project), dry_run=True)

    assert isinstance(report, WriteReport)
    assert original.read_text(encoding="utf-8") == "original"
    assert not (dest / project.card_folder).exists()
    assert report.copied
    assert any(issue.code == "WRITE_NO_BACKUP" for issue in report.issues)


def test_build_sd_image_rejects_invalid_content_before_writing(tmp_path):
    project = generate_slovak_alphabet()
    stage = tmp_path / "stage"
    content = stage_content_set(project, approved_clips=_clips_for(project), staging_root=stage)
    (stage / project.card_folder / "01.ias").write_text("{[X:bad]}\n", encoding="utf-8")
    dest = tmp_path / "SD"

    with pytest.raises(ContentValidationError) as exc:
        build_sd_image(content, dest, dry_run=True)

    assert exc.value.issues
    assert not dest.exists()


def test_build_sd_image_rejects_wrong_case_version_file(tmp_path):
    project = generate_slovak_alphabet()
    stage = tmp_path / "stage"
    content = stage_content_set(project, approved_clips=_clips_for(project), staging_root=stage)
    (stage / "Version.txt").rename(stage / "version.txt")

    with pytest.raises(VersionFileNameError):
        build_sd_image(content, tmp_path / "SD", dry_run=True)


def test_build_sd_image_rejects_language_mismatch(tmp_path):
    project = replace(generate_english(), language="en")

    with pytest.raises(PackagingError, match="language"):
        build_sd_image(
            project, tmp_path / "SD", approved_clips=_clips_for(project), language="sk"
        )


def test_build_sd_image_apply_refuses_without_backup(tmp_path):
    project = generate_slovak_alphabet()
    dest = tmp_path / "SD"
    dest.mkdir()
    (dest / "Version.txt").write_text("117\n", encoding="utf-8")

    with pytest.raises(SdImageError, match="backup"):
        build_sd_image(project, dest, approved_clips=_clips_for(project), dry_run=False)

    assert (dest / "Version.txt").read_text(encoding="utf-8") == "117\n"


def test_build_sd_image_apply_with_verified_backup_writes_and_verifies(tmp_path):
    project = generate_slovak_alphabet()
    dest = tmp_path / "SD"
    dest.mkdir()
    (dest / "Version.txt").write_text("117\n", encoding="utf-8")
    backup = tmp_path / "backup"
    backup_sd_image(dest, backup)

    report = build_sd_image(
        project, dest, approved_clips=_clips_for(project),
        dry_run=False, backup_path=backup,
    )

    assert report.manifest_ok
    assert (dest / project.card_folder / "01.ias").is_file()
    assert (dest / "Version.txt").read_text(encoding="utf-8") == "quincy-studio-sk 0.1\n"
    assert (backup / "Version.txt").read_text(encoding="utf-8") == "117\n"


def test_build_bilingual_pair_creates_two_independent_images(tmp_path):
    sk_project = generate_slovak_alphabet()
    en_project = replace(generate_english(), language="en")
    root = tmp_path / "out"
    backups = {
        "sk": _seed_and_backup(root / "SD_sk", tmp_path, "sk"),
        "en": _seed_and_backup(root / "SD_en", tmp_path, "en"),
    }

    result = build_bilingual_pair(
        {"sk": sk_project, "en": en_project},
        root,
        dry_run=False,
        backup_paths=backups,
        approved_clips={"sk": _clips_for(sk_project), "en": _clips_for(en_project)},
    )

    assert isinstance(result, BilingualBuild)
    assert result.sk.manifest_ok and result.en.manifest_ok
    assert result.sk_content.manifest.language == "sk"
    assert result.en_content.manifest.language == "en"
    sk_ias = (root / "SD_sk" / sk_project.card_folder / "01.ias").read_bytes()
    en_ias = (root / "SD_en" / en_project.card_folder / "01.ias").read_bytes()
    assert sk_ias != en_ias
    assert (root / "SD_sk" / "Version.txt").is_file()
    assert (root / "SD_en" / "Version.txt").is_file()


def test_build_bilingual_pair_rejects_incomplete_pair(tmp_path):
    with pytest.raises(PackagingError, match="sk"):
        build_bilingual_pair({"sk": generate_slovak_alphabet()}, tmp_path / "out")


def test_render_sd_manifest_report_write_report_is_slovak(tmp_path):
    report = WriteReport(
        ("skalph0/01.ias",), (), None, False,
        (ValidationIssue("warning", "WRITE_NO_BACKUP", "SD", "no backup supplied"),),
    )

    text = render_sd_manifest_report(report)

    assert "Správa" in text
    assert "Manifest: CHYBA" in text
    assert "Záloha: žiadna" in text
    assert "Skopíované súbory: 1" in text
    assert "VAROVANIE WRITE_NO_BACKUP" in text
    assert "HARDWARE_VALIDATION_PENDING" in text


def test_render_sd_manifest_report_clean_validation_report(tmp_path):
    text = render_sd_manifest_report(ValidationReport(()))

    assert "Výsledok validácie: OK" in text
    assert "Bez pripomienok." in text


def test_render_sd_manifest_report_rejects_unknown_report_type():
    with pytest.raises(TypeError, match="WriteReport"):
        render_sd_manifest_report("not a report")


def test_build_sd_image_project_without_approved_clips_raises(tmp_path):
    with pytest.raises(PackagingError, match="approved clips"):
        build_sd_image(generate_slovak_alphabet(), tmp_path / "SD", dry_run=True)


def test_build_bilingual_pair_project_without_approved_clips_raises(tmp_path):
    projects = {
        "sk": generate_slovak_alphabet(),
        "en": replace(generate_english(), language="en"),
    }

    with pytest.raises(PackagingError, match="approved clips"):
        build_bilingual_pair(projects, tmp_path / "out", dry_run=True)


def test_build_bilingual_pair_accepts_ordered_tuple(tmp_path):
    sk_project = generate_slovak_alphabet()
    en_project = replace(generate_english(), language="en")

    result = build_bilingual_pair(
        (sk_project, en_project),
        tmp_path / "out",
        dry_run=True,
        approved_clips={"sk": _clips_for(sk_project), "en": _clips_for(en_project)},
    )

    assert result.sk.copied and result.en.copied


def test_build_bilingual_pair_rejects_unsupported_input(tmp_path):
    with pytest.raises(PackagingError, match="sk"):
        build_bilingual_pair("not-a-pair", tmp_path / "out")


def test_build_bilingual_pair_accepts_prestaged_content_sets(tmp_path):
    sk_project = generate_slovak_alphabet()
    en_project = replace(generate_english(), language="en")
    sk_set = stage_content_set(
        sk_project, approved_clips=_clips_for(sk_project), staging_root=tmp_path / "sk_stage"
    )
    en_set = stage_content_set(
        en_project, approved_clips=_clips_for(en_project), staging_root=tmp_path / "en_stage"
    )

    result = build_bilingual_pair(
        {"sk": sk_set, "en": en_set}, tmp_path / "out", dry_run=True
    )

    assert result.sk_staging == tmp_path / "sk_stage"
    assert result.en_staging == tmp_path / "en_stage"
    assert result.sk.copied and result.en.copied


def _minimal_base_card(base: Path) -> None:
    """A minimal original card: firmware Effects infra + Version.txt, no SK content."""
    effects = base / "Effects" / "Tips"
    effects.mkdir(parents=True)
    for name in ("NL.snd", "WS.snd", "PowerOnSound.snd"):
        (base / "Effects" / name).write_bytes(b"\x11\x00" * 8)
    (effects / "TipA.snd").write_bytes(b"\x11\x00" * 8)
    (base / "Version.txt").write_text("117\n", encoding="utf-8")


def test_build_complete_sd_image_seeds_base_effects_and_preserves_version(tmp_path):
    project = generate_slovak_alphabet()
    base = tmp_path / "original"
    _minimal_base_card(base)
    dest = tmp_path / "SD_sk"
    dest.mkdir()
    (dest / "Version.txt").write_text("117\n", encoding="utf-8")
    backup = tmp_path / "backup"
    backup_sd_image(dest, backup)

    report = build_complete_sd_image(
        project, base, dest, approved_clips=_clips_for(project),
        dry_run=False, backup_path=backup,
    )

    assert report.manifest_ok
    assert (dest / project.card_folder / "01.ias").is_file()          # SK content overlaid
    assert (dest / "Effects" / "NL.snd").is_file()                    # base infra preserved
    assert (dest / "Effects" / "PowerOnSound.snd").is_file()
    assert (dest / "Version.txt").read_text(encoding="utf-8") == "117\n"  # base version kept
    assert validate_sd_image(dest).ok                                 # complete image is clean


def test_build_complete_sd_image_accepts_prepared_content_dir(tmp_path):
    project = generate_slovak_alphabet()
    prepared = stage_content_set(
        project, approved_clips=_clips_for(project), staging_root=tmp_path / "prepared"
    )
    base = tmp_path / "original"
    _minimal_base_card(base)
    (base / "Effects" / "WS.snd").write_bytes(b"BASE-WRONG" * 4)  # distinguishable
    dest = tmp_path / "SD_sk"
    dest.mkdir()
    backup = tmp_path / "backup"
    backup_sd_image(dest, backup)

    report = build_complete_sd_image(
        prepared.staging_root, base, dest, dry_run=False, backup_path=backup
    )

    assert report.manifest_ok
    assert (dest / project.card_folder / "01.ias").is_file()          # SK content
    assert (dest / "Effects" / "NL.snd").is_file()                    # base infra
    assert (dest / "Effects" / "WS.snd").read_bytes() != b"BASE-WRONG" * 4  # SK overlay wins
    assert validate_sd_image(dest).ok


def test_build_complete_sd_image_sk_content_overlays_base_not_the_other_way(tmp_path):
    """SK delta must win over the seeded base (wrong-answer sound + tips), while
    base-only infrastructure (NL.snd) is preserved."""
    project = generate_slovak_alphabet()
    base = tmp_path / "original"
    _minimal_base_card(base)
    (base / "Effects" / "WS.snd").write_bytes(b"BASE-WRONG" * 4)  # 40 B, distinguishable
    dest = tmp_path / "SD_sk"
    dest.mkdir()
    backup = tmp_path / "backup"
    backup_sd_image(dest, backup)

    report = build_complete_sd_image(
        project, base, dest, approved_clips=_clips_for(project),
        dry_run=False, backup_path=backup,
    )

    assert report.manifest_ok
    assert (dest / "Effects" / "WS.snd").read_bytes() == pcm16_to_snd(_PCM)  # SK overlay wins
    assert (dest / "Effects" / "WS.snd").read_bytes() != b"BASE-WRONG" * 4
    assert (dest / "Effects" / "NL.snd").read_bytes() == b"\x11\x00" * 8  # base infra kept


def test_overlay_firmware_effects_replaces_spoken_and_keeps_the_rest(tmp_path):
    """The SK firmware spoken effects overwrite the matching English ``.snd``
    (including ones in sub-dirs like ``VerNums/``) while every non-spoken base
    sound (beeps, power-on tones) is left byte-for-byte untouched."""
    base = tmp_path / "original"
    _minimal_base_card(base)
    # English firmware spoken effects present on the base card.
    (base / "Effects" / "SetupPenSound.snd").write_bytes(b"EN" * 8)
    (base / "Effects" / "BatLowSound.snd").write_bytes(b"EN" * 8)
    vernums = base / "Effects" / "VerNums"
    vernums.mkdir()
    (vernums / "Version.snd").write_bytes(b"ENVER" * 4)

    overlay_firmware_effects(
        {
            "SetupPenSound.snd": b"SK" * 8,
            "BatLowSound.snd": b"SKLOW" * 4,
            "VerNums/Version.snd": b"SKVER" * 4,
        },
        base,
    )

    assert (base / "Effects" / "SetupPenSound.snd").read_bytes() == pcm16_to_snd(b"SK" * 8)
    assert (base / "Effects" / "BatLowSound.snd").read_bytes() == pcm16_to_snd(b"SKLOW" * 4)
    assert (base / "Effects" / "VerNums" / "Version.snd").read_bytes() == pcm16_to_snd(b"SKVER" * 4)
    # Untouched firmware infrastructure keeps its original English bytes.
    assert (base / "Effects" / "PowerOnSound.snd").read_bytes() == b"\x11\x00" * 8
    assert (base / "Effects" / "NL.snd").read_bytes() == b"\x11\x00" * 8


def test_build_complete_sd_image_ships_slovak_firmware_spoken_effects(tmp_path):
    """A complete image seeded from the user's English card, with the SK
    firmware spoken effects overlaid onto the base, ships those SK effects in
    ``Effects/`` while the non-spoken base sounds stay English."""
    project = generate_slovak_alphabet()
    base = tmp_path / "original"
    _minimal_base_card(base)
    (base / "Effects" / "SetupPenSuccess.snd").write_bytes(b"ENGLISH" * 8)
    (base / "Effects" / "PowerOnSound.snd").write_bytes(b"\x34\x08" * 8)
    dest = tmp_path / "SD_sk"
    dest.mkdir()
    backup = tmp_path / "backup"
    backup_sd_image(dest, backup)

    overlay_firmware_effects(
        {"SetupPenSuccess.snd": b"SLOVAK" * 8},
        base,
    )

    report = build_complete_sd_image(
        project, base, dest, approved_clips=_clips_for(project),
        dry_run=False, backup_path=backup,
    )

    assert report.manifest_ok
    assert (dest / "Effects" / "SetupPenSuccess.snd").read_bytes() == pcm16_to_snd(b"SLOVAK" * 8)
    assert (dest / "Effects" / "PowerOnSound.snd").read_bytes() == b"\x34\x08" * 8
    assert validate_sd_image(dest).ok


# --- combined all-cards image (ADR-003: one self-contained image per language) ---

def _mini_pmd(path: Path) -> None:
    path.write_bytes(serialize_pmd(
        PmdDrawing(str(path), (PmdSegment((PmdPoint(50.0, 120.0), PmdPoint(60.0, 130.0))),))
    ))


def _mini_approved(path: str, pcm: bytes = b"\x22\x00" * 8) -> ReviewedClip:
    review = ClipReview(path)
    review.start_synthesis()
    review.mark_generated(engine="fake", model="fake")
    review.mark_listened()
    review.approve(timestamp="2026-12-09T00:00:00+00:00")
    return ReviewedClip(review, SndClip(path, pcm))


def _mini_card(base: Path, folder: str) -> Path:
    """A minimal original card: intro + one quiz referencing NL/WS/TipA."""
    card = base / folder
    card.mkdir(parents=True)
    (card / "01.ias").write_text(
        "{[P:/%s/S00.snd][B:]}\n"
        "{[P:/Effects/NL.snd][C:a][a:/%s/L01.snd]"
        "[b:/Effects/WS.snd][c:/%s/LA.pmd][e:/Effects/Tips/TipA.snd]}\n" % (folder, folder, folder),
        encoding="utf-8",
    )
    _mini_pmd(card / "LA.pmd")
    for name in ("S00.snd", "L01.snd"):
        (card / name).write_bytes(b"EN" * 8)
    return card


_MINI_SHARED = {
    "/Effects/NL.snd": "Aké je ďalšie písmeno?",
    "/Effects/WS.snd": "Prepáč, skús inú možnosť.",
    "/Effects/Tips/TipA.snd": "Nájdeš písmeno A?",
}


def _mini_set(tmp_path, base: Path, folder: str) -> ContentSet:
    _mini_card(base, folder)
    translations = {f"/{folder}/S00.snd": "Ahoj, ja som " + folder,
                    f"/{folder}/L01.snd": "Správne, to je " + folder}
    approved = {path: _mini_approved(path)
                for path in {**translations, **_MINI_SHARED}}
    return localize_original_card(base / folder, {**translations, **_MINI_SHARED},
                                  approved_clips=approved)


def test_combine_content_sets_merges_cards_and_rejects_shared_conflicts(tmp_path):
    """Two single-card sets merge into one multi-card set; a shared effect
    staged with different bytes by two cards is refused (one image, one copy)."""
    set_a = _mini_set(tmp_path, tmp_path / "orig", "apple00")
    set_b = _mini_set(tmp_path, tmp_path / "orig", "cat0000")

    combined = combine_content_sets([set_a, set_b])

    assert {c.folder for c in combined.cards} == {"apple00", "cat0000"}
    assert (combined.staging_root / "apple00" / "01.ias").is_file()
    assert (combined.staging_root / "cat0000" / "01.ias").is_file()
    assert (combined.staging_root / "Effects" / "NL.snd").read_bytes() == \
        set_a.staging_root.joinpath("Effects", "NL.snd").read_bytes()
    assert validate_content_set(combined).ok

    # A card staging a different byte for the shared NL.snd collides.
    conflicting = _mini_set(tmp_path, tmp_path / "orig", "dog0000")
    (conflicting.staging_root / "Effects" / "NL.snd").write_bytes(b"CONFLICT" * 8)
    with pytest.raises(PackagingError) as exc:
        combine_content_sets([set_a, conflicting])
    assert "conflict" in str(exc.value).lower()


def test_build_combined_sd_image_ships_all_cards_one_shared_effects_and_firmware(tmp_path):
    """One complete image from many cards: both card folders, a single shared
    SK Effects/ overlay, the SK firmware spoken effects seeded from the base,
    untouched non-spoken base sounds, and the base Version.txt -- all validated."""
    base = tmp_path / "original"
    _minimal_base_card(base)                                  # English Effects + Version.txt
    (base / "Effects" / "SetupPenSuccess.snd").write_bytes(b"ENGLISH" * 8)
    overlay_firmware_effects({"SetupPenSuccess.snd": b"SLOVAK" * 8}, base)

    set_a = _mini_set(tmp_path, tmp_path / "orig", "apple00")
    set_c = _mini_set(tmp_path, tmp_path / "orig", "cat0000")
    combined = combine_content_sets([set_a, set_c])

    dest = tmp_path / "SD_sk"
    dest.mkdir()
    backup = tmp_path / "backup"
    backup_sd_image(dest, backup)

    report = build_complete_sd_image(
        combined, base, dest, dry_run=False, backup_path=backup,
    )

    assert report.manifest_ok
    assert (dest / "apple00" / "01.ias").is_file()            # card 1
    assert (dest / "cat0000" / "01.ias").is_file()            # card 2
    assert (dest / "Effects" / "NL.snd").read_bytes() == set_a.staging_root.joinpath(
        "Effects", "NL.snd").read_bytes()                     # single shared SK overlay
    assert (dest / "Effects" / "SetupPenSuccess.snd").read_bytes() == pcm16_to_snd(b"SLOVAK" * 8)  # firmware SK
    assert (dest / "Effects" / "PowerOnSound.snd").read_bytes() == b"\x11\x00" * 8  # base kept
    assert (dest / "Version.txt").read_text(encoding="utf-8") == "117\n"
    assert validate_sd_image(dest).ok


def test_build_complete_sd_image_dry_run_writes_nothing(tmp_path, monkeypatch):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    project = generate_slovak_alphabet()
    base = tmp_path / "original"
    _minimal_base_card(base)
    dest = tmp_path / "SD_sk"
    dest.mkdir()

    report = build_complete_sd_image(
        project, base, dest, approved_clips=_clips_for(project), dry_run=True
    )

    assert not (dest / project.card_folder).exists()
    assert not (dest / "Effects" / "NL.snd").exists()
    assert report.copied
    assert not list(tmp_path.glob("quincy-complete-*"))
