"""TDD tests for deterministic SHA-256 SD-image manifests."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from quincy_formats import (
    ValidationReport,
    build_manifest,
    manifest_digest,
    read_manifest,
    verify_manifest,
    write_manifest,
)
from quincy_formats.manifest import ManifestError

KNOWN_BYTES = b"QUINCY\n"
KNOWN_SHA = "e62046c46150e7f77883bdeadc1cdc8ef63ac46e1188d0007629d03fc8c5b421"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """Small synthetic SD tree; manifest only hashes bytes, no format parsing."""
    (tmp_path / "Version.txt").write_bytes(b"117\n")
    card = tmp_path / "mini000"
    card.mkdir()
    (card / "01.ias").write_bytes(b"{[B:]}\n")
    (card / "S1.pmd").write_bytes(b"\x01" + b"\x00" * 8)
    (card / "S2.PMD").write_bytes(b"\x01" + b"\x11" * 8)
    (tmp_path / "prompt.snd").write_bytes(KNOWN_BYTES)
    return tmp_path


def test_build_manifest_known_file_has_expected_sha256(tree: Path):
    manifest = build_manifest(tree)
    entry = manifest.entries["prompt.snd"]
    assert entry.sha256 == KNOWN_SHA
    assert entry.size == len(KNOWN_BYTES)
    assert entry.kind == "snd"


def test_build_manifest_uses_posix_paths_and_preserves_case(tree: Path):
    entries = build_manifest(tree).entries
    assert set(entries) == {
        "Version.txt", "mini000/01.ias", "mini000/S1.pmd",
        "mini000/S2.PMD", "prompt.snd",
    }
    assert entries["mini000/S1.pmd"].kind == "pmd"
    assert entries["mini000/S2.PMD"].kind == "pmd"
    assert all("\\" not in p and not p.startswith("/") for p in entries)


def test_build_manifest_repeated_build_is_deterministic(tree: Path):
    first = build_manifest(tree)
    second = build_manifest(tree)
    assert json.dumps(asdict(first), sort_keys=True) == json.dumps(asdict(second), sort_keys=True)


def test_write_manifest_json_is_sorted_indented_and_ends_with_lf(tree: Path):
    path = tree / "out.json"
    write_manifest(build_manifest(tree), path)
    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert '\n  "entries"' in text
    assert text.index('"entries"') < text.index('"generated_by"')
    assert json.loads(text)["schema_version"] == 1


def test_write_manifest_accepts_root_first_form(tree: Path):
    manifest = build_manifest(tree)
    write_manifest(tree, manifest)
    assert (tree / "manifest.json").is_file()
    assert read_manifest(tree / "manifest.json").entries == manifest.entries


def test_read_manifest_roundtrip_preserves_entries(tree: Path):
    manifest = build_manifest(tree)
    path = tree / "roundtrip.json"
    write_manifest(manifest, path)
    restored = read_manifest(path)
    assert restored.schema_version == manifest.schema_version
    assert restored.language == manifest.language
    assert restored.entries == manifest.entries


def test_manifest_digest_ignores_metadata_but_tracks_content(tree: Path):
    manifest = build_manifest(tree)
    relabeled = build_manifest(tree, language="en", generated_by="other-tool")
    assert manifest_digest(manifest) == manifest_digest(relabeled)

    entry = manifest.entries["prompt.snd"]

    # A metadata-only change must leave the digest untouched.
    metadata_only = build_manifest(tree)
    metadata_only.entries["prompt.snd"] = type(entry)(
        entry.path, entry.size, entry.sha256, entry.kind, {"text": "changed"}
    )
    assert manifest_digest(metadata_only) == manifest_digest(manifest)

    # A content change (the hash) must alter the digest.
    changed = build_manifest(tree)
    changed.entries["prompt.snd"] = type(entry)(
        entry.path, entry.size, "0" * 64, entry.kind, {}
    )
    assert manifest_digest(changed) != manifest_digest(manifest)


def test_verify_manifest_clean_tree_reports_no_issues(tree: Path):
    report = verify_manifest(tree, build_manifest(tree))
    assert isinstance(report, ValidationReport)
    assert report.ok
    assert report.issues == ()


def test_verify_manifest_detects_single_flipped_byte(tree: Path):
    manifest = build_manifest(tree)
    target = tree / "prompt.snd"
    target.write_bytes(b"QUINCY\r")
    report = verify_manifest(tree, manifest)
    assert not report.ok
    mismatch = [i for i in report.issues if i.code == "MANIFEST_HASH_MISMATCH"]
    assert [i.path for i in mismatch] == ["prompt.snd"]


def test_verify_manifest_detects_added_file(tree: Path):
    manifest = build_manifest(tree)
    (tree / "novy.txt").write_bytes(b"extra\n")
    report = verify_manifest(tree, manifest)
    assert [i.path for i in report.issues if i.code == "MANIFEST_EXTRA"] == ["novy.txt"]
    assert report.ok  # extras are warnings, not errors


def test_verify_manifest_detects_removed_file(tree: Path):
    manifest = build_manifest(tree)
    (tree / "prompt.snd").unlink()
    report = verify_manifest(tree, manifest)
    assert not report.ok
    assert [i.path for i in report.issues if i.code == "MANIFEST_MISSING"] == ["prompt.snd"]


def test_verify_manifest_ignores_its_own_manifest_file(tree: Path):
    manifest = build_manifest(tree)
    write_manifest(manifest, tree / "manifest.json")
    assert verify_manifest(tree, manifest).issues == ()


def test_read_manifest_malformed_json_raises_manifest_error(tree: Path):
    path = tree / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ManifestError, match="malformed JSON"):
        read_manifest(path)


def test_read_manifest_unknown_schema_version_raises_manifest_error(tree: Path):
    payload = {"schema_version": 99, "language": "sk", "generated_by": "x", "entries": {}}
    path = tree / "schema.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ManifestError, match="schema version"):
        read_manifest(path)


def test_read_manifest_invalid_sha256_raises_manifest_error(tree: Path):
    payload = {
        "schema_version": 1, "language": "sk", "generated_by": "x",
        "entries": {"a.snd": {"path": "a.snd", "size": 1, "sha256": "xyz",
                              "kind": "snd", "metadata": {}}},
    }
    path = tree / "hash.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ManifestError, match="sha256"):
        read_manifest(path)


def test_read_manifest_traversal_path_raises_manifest_error(tree: Path):
    payload = {
        "schema_version": 1, "language": "sk", "generated_by": "x",
        "entries": {"../evil": {"path": "../evil", "size": 1, "sha256": "0" * 64,
                                "kind": "other", "metadata": {}}},
    }
    path = tree / "traversal.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ManifestError, match="path"):
        read_manifest(path)


@pytest.mark.parametrize(
    "unsafe", ["C:evil", "D:foo/bar", r"C:\\evil", "//server/share/evil"]
)
def test_read_manifest_rejects_windows_qualified_paths(tree: Path, unsafe: str):
    """Drive-qualified/UNC paths must not escape the destination on Windows."""
    payload = {
        "schema_version": 1, "language": "sk", "generated_by": "x",
        "entries": {unsafe: {"path": unsafe, "size": 1, "sha256": "0" * 64,
                             "kind": "other", "metadata": {}}},
    }
    path = tree / "winpath.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ManifestError, match="path"):
        read_manifest(path)


def test_read_manifest_accepts_safe_relative_path(tree: Path):
    safe = "cards/lesson-01/S1.pmd"
    payload = {
        "schema_version": 1, "language": "sk", "generated_by": "x",
        "entries": {safe: {"path": safe, "size": 1, "sha256": "0" * 64,
                           "kind": "pmd", "metadata": {}}},
    }
    path = tree / "safe.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert safe in read_manifest(path).entries


def test_build_manifest_non_directory_root_raises_not_adirectory_error(tree: Path):
    with pytest.raises(NotADirectoryError, match="manifest root"):
        build_manifest(tree / "prompt.snd")
