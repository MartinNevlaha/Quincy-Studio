"""TDD tests for SD-image scan, backup, restore and safe writes."""

from __future__ import annotations

import shutil
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from quincy_formats import (
    ContentSet,
    Manifest,
    SdImage,
    WriteReport,
    build_manifest,
    read_manifest,
    verify_manifest,
    write_manifest,
)
from quincy_formats.sdimage import (
    SdImageError,
    backup_sd_image,
    restore_sd_image,
    scan_sd_image,
    write_content_set,
)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    root = tmp_path / "card"
    root.mkdir()
    card = root / "mini000"
    card.mkdir()
    (card / "01.ias").write_bytes(b"{[B:]}\n")
    (card / "S1.pmd").write_bytes(b"\x01pmd-original")
    (card / "S2.PMD").write_bytes(b"\x01PMD-original")
    (root / "Version.txt").write_bytes(b"117\n")
    return root


@pytest.fixture
def staging(tmp_path: Path) -> Path:
    root = tmp_path / "staging"
    root.mkdir()
    card = root / "mini000"
    card.mkdir()
    (card / "01.ias").write_bytes(b"{[P:/mini000/S1.pmd][B:]}\n")
    (card / "S1.pmd").write_bytes(b"\x01pmd-new")
    (root / "Version.txt").write_bytes(b"118\n")
    write_manifest(build_manifest(root), root / "manifest.json")
    return root


def _content_set(root: Path) -> ContentSet:
    return ContentSet("sk", root, (), read_manifest(root / "manifest.json"))


def test_scan_sd_image_indexes_files_with_sha256(tree: Path):
    image = scan_sd_image(tree)
    assert isinstance(image, SdImage)
    assert image.root == tree
    assert image.language is None
    assert set(image.files) == {
        "Version.txt", "mini000/01.ias", "mini000/S1.pmd", "mini000/S2.PMD"
    }
    assert image.files["mini000/S1.pmd"].sha256 == build_manifest(tree).entries[
        "mini000/S1.pmd"
    ].sha256


def test_scan_sd_image_reads_language_from_manifest(tree: Path):
    write_manifest(build_manifest(tree, language="en"), tree / "manifest.json")
    assert scan_sd_image(tree).language == "en"


def test_scan_sd_image_non_directory_root_raises(tree: Path):
    with pytest.raises(NotADirectoryError, match="SD image root"):
        scan_sd_image(tree / "Version.txt")


def test_backup_sd_image_preserves_bytes_and_manifest(tmp_path: Path, tree: Path):
    backup = tmp_path / "backup"
    report = backup_sd_image(tree, backup)
    assert isinstance(report, WriteReport)
    assert report.manifest_ok
    assert report.backup_path == backup
    assert set(report.copied) == set(build_manifest(tree).entries)
    for relative, entry in build_manifest(tree).entries.items():
        assert (backup / relative).read_bytes() == (tree / relative).read_bytes()
    assert verify_manifest(backup, read_manifest(backup / "manifest.json")).ok


def test_backup_sd_image_refuses_existing_destination(tmp_path: Path, tree: Path):
    backup = tmp_path / "backup"
    backup.mkdir()
    with pytest.raises(FileExistsError, match="backup destination"):
        backup_sd_image(tree, backup)


def test_backup_sd_image_overwrite_replaces_destination(tmp_path: Path, tree: Path):
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "stale.txt").write_bytes(b"stale")
    write_manifest(build_manifest(backup), backup / "manifest.json")
    backup_sd_image(tree, backup, overwrite=True)
    assert not (backup / "stale.txt").exists()
    assert (backup / "mini000" / "01.ias").read_bytes() == b"{[B:]}\n"


def test_backup_sd_image_overwrite_preserves_unrelated_operator_file(tmp_path: Path, tree: Path):
    backup = tmp_path / "backup"
    backup.mkdir()
    write_manifest(build_manifest(backup), backup / "manifest.json")
    operator_file = backup / "operator-notes.txt"
    operator_file.write_bytes(b"keep me")

    backup_sd_image(tree, backup, overwrite=True)

    assert operator_file.read_bytes() == b"keep me"
    assert (backup / "mini000" / "01.ias").read_bytes() == b"{[B:]}\n"


def test_restore_sd_image_restores_original_bytes(tmp_path: Path, tree: Path):
    backup = tmp_path / "backup"
    backup_sd_image(tree, backup)
    for path in tree.rglob("*"):
        if path.is_file():
            path.unlink()
    report = restore_sd_image(backup, tree)
    assert report.manifest_ok
    for relative in read_manifest(backup / "manifest.json").entries:
        assert (tree / relative).read_bytes() == (backup / relative).read_bytes()


def test_restore_sd_image_refuses_overwrite(tmp_path: Path, tree: Path):
    backup = tmp_path / "backup"
    backup_sd_image(tree, backup)
    with pytest.raises(FileExistsError, match="restore target"):
        restore_sd_image(backup, tree)
    restore_sd_image(backup, tree, overwrite=True)


def test_restore_sd_image_never_deletes_extra_files(tmp_path: Path, tree: Path):
    backup = tmp_path / "backup"
    backup_sd_image(tree, backup)
    extra = tree / "extra.txt"
    extra.write_bytes(b"keep me")
    restore_sd_image(backup, tree, overwrite=True)
    assert extra.read_bytes() == b"keep me"


def test_restore_sd_image_missing_manifest_raises(tmp_path: Path, tree: Path):
    empty_backup = tmp_path / "empty"
    empty_backup.mkdir()
    with pytest.raises(SdImageError, match="backup manifest"):
        restore_sd_image(empty_backup, tree)


def test_restore_sd_image_corrupt_backup_raises(tmp_path: Path, tree: Path):
    backup = tmp_path / "backup"
    backup_sd_image(tree, backup)
    (backup / "mini000" / "01.ias").write_bytes(b"tampered")
    with pytest.raises(SdImageError, match="backup"):
        restore_sd_image(backup, tree, overwrite=True)


def test_write_content_set_dry_run_writes_nothing(tmp_path: Path, staging: Path, tree: Path):
    before = {p.relative_to(tree): p.read_bytes() for p in tree.rglob("*") if p.is_file()}
    report = write_content_set(_content_set(staging), tree)
    assert isinstance(report, WriteReport)
    after = {p.relative_to(tree): p.read_bytes() for p in tree.rglob("*") if p.is_file()}
    assert after == before
    assert "mini000/01.ias" in report.copied
    assert any(i.code == "WRITE_NO_BACKUP" for i in report.issues)


def test_write_content_set_defaults_to_dry_run(tmp_path: Path, staging: Path, tree: Path):
    original = (tree / "mini000" / "01.ias").read_bytes()
    write_content_set(_content_set(staging), tree, backup_path=tmp_path / "no-backup")
    assert (tree / "mini000" / "01.ias").read_bytes() == original


def test_write_content_set_apply_without_backup_refuses(tmp_path: Path, staging: Path, tree: Path):
    with pytest.raises(SdImageError, match="backup"):
        write_content_set(_content_set(staging), tree, dry_run=False)


def test_write_content_set_apply_with_verified_backup_copies_files(
    tmp_path: Path, staging: Path, tree: Path
):
    backup = tmp_path / "backup"
    backup_sd_image(tree, backup)
    report = write_content_set(
        _content_set(staging), tree, dry_run=False, backup_path=backup
    )
    assert report.manifest_ok
    assert (tree / "mini000" / "01.ias").read_bytes() == (staging / "mini000" / "01.ias").read_bytes()
    assert (tree / "Version.txt").read_bytes() == b"118\n"
    assert verify_manifest(tree, read_manifest(staging / "manifest.json")).ok


def test_write_content_set_apply_with_corrupt_backup_refuses(
    tmp_path: Path, staging: Path, tree: Path
):
    backup = tmp_path / "backup"
    backup_sd_image(tree, backup)
    (backup / "mini000" / "01.ias").write_bytes(b"damaged backup")
    with pytest.raises(SdImageError, match="backup"):
        write_content_set(_content_set(staging), tree, dry_run=False, backup_path=backup)


def test_write_content_set_allow_unverified_applies_without_backup(
    tmp_path: Path, staging: Path, tree: Path
):
    report = write_content_set(
        _content_set(staging), tree, dry_run=False, allow_unverified=True
    )
    assert report.manifest_ok
    assert report.backup_path is None


def test_write_content_set_never_deletes_existing_files(
    tmp_path: Path, staging: Path, tree: Path
):
    extra = tree / "extra.txt"
    extra.write_bytes(b"keep me")
    write_content_set(
        _content_set(staging), tree, dry_run=False, allow_unverified=True
    )
    assert extra.read_bytes() == b"keep me"


def test_write_content_set_detects_corrupt_target_after_write(
    tmp_path: Path, staging: Path, tree: Path, monkeypatch: pytest.MonkeyPatch
):
    def corrupt_copy(source: Path, target: Path) -> None:
        Path(target).write_bytes(b"corrupted during write")

    monkeypatch.setattr(shutil, "copy2", corrupt_copy)
    report = write_content_set(
        _content_set(staging), tree, dry_run=False, allow_unverified=True
    )
    assert not report.manifest_ok
    assert any(i.code == "MANIFEST_HASH_MISMATCH" for i in report.issues)


def test_write_content_set_rejects_invalid_source_manifest(tmp_path: Path, staging: Path, tree: Path):
    manifest = read_manifest(staging / "manifest.json")
    key = "mini000/01.ias"
    entry = manifest.entries[key]
    manifest.entries[key] = type(entry)(entry.path, entry.size, "0" * 64, entry.kind)
    broken = ContentSet("sk", staging, (), manifest)
    with pytest.raises(SdImageError, match="source manifest"):
        write_content_set(broken, tree, dry_run=False, allow_unverified=True)


def test_write_content_set_accepts_staging_path_source(tmp_path: Path, staging: Path, tree: Path):
    report = write_content_set(staging, tree, dry_run=True)
    assert "mini000/01.ias" in report.copied


def test_manifest_dataclass_is_immutable_contract(staging: Path):
    manifest: Manifest = read_manifest(staging / "manifest.json")
    with pytest.raises(FrozenInstanceError):
        manifest.language = "en"  # type: ignore[misc]


def test_backup_verifies_copy_against_source(tmp_path, tree, monkeypatch):
    def corrupt_copy(source, target):
        target.write_bytes(b"bad copy")

    monkeypatch.setattr(shutil, "copy2", corrupt_copy)
    backup = tmp_path / "backup"
    with pytest.raises(SdImageError, match="verification"):
        backup_sd_image(tree, backup)
    assert not (backup / "manifest.json").exists()


def test_backup_refuses_overlapping_trees(tree):
    with pytest.raises(SdImageError):
        backup_sd_image(tree, tree / "backup")
    assert not (tree / "backup").exists()


def test_write_content_set_refuses_unbacked_new_files(tmp_path, tree, staging):
    backup = tmp_path / "backup"
    backup_sd_image(tree, backup)
    (tree / "new.txt").write_bytes(b"important")
    with pytest.raises(SdImageError, match="changed since backup"):
        write_content_set(_content_set(staging), tree, dry_run=False, backup_path=backup)


def test_restore_full_backup_leaves_host_metadata_untouched(tree, tmp_path):
    system = tree / "System Volume Information"
    system.mkdir()
    (system / "host").write_bytes(b"before")
    backup = tmp_path / "backup"
    backup_sd_image(tree, backup)
    (system / "host").write_bytes(b"new")
    (tree / "Version.txt").write_bytes(b"new")
    result = restore_sd_image(
        backup, tree, overwrite=True, ignored_root_dirs=frozenset({"system volume information"}),
    )
    assert result.manifest_ok
    assert (system / "host").read_bytes() == b"new"
    assert (tree / "Version.txt").read_bytes() == (backup / "Version.txt").read_bytes()
