"""TDD tests for the safety-first argparse CLI (subprocess level)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment, serialize_pmd

REPO_ROOT = Path(__file__).resolve().parent.parent
CLEAN_IAS = "{[P:/mini000/intro.snd][B:]}\n"


def run_cli(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "quincy_studio.cli", *(str(arg) for arg in args)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def clean_tree(tmp_path: Path) -> Path:
    root = tmp_path / "card"
    root.mkdir()
    card = root / "mini000"
    card.mkdir()
    (card / "01.ias").write_text(CLEAN_IAS, encoding="ascii")
    (card / "S1.pmd").write_bytes(serialize_pmd(
        PmdDrawing("/mini000/S1.pmd", (PmdSegment((PmdPoint(50.0, 120.0),)),))
    ))
    (card / "intro.snd").write_bytes(b"\x00\x01" * 8)
    (root / "Version.txt").write_bytes(b"117\n")
    return root


@pytest.fixture
def staging(tmp_path: Path) -> Path:
    root = tmp_path / "staging"
    root.mkdir()
    card = root / "mini000"
    card.mkdir()
    (card / "01.ias").write_text(CLEAN_IAS, encoding="ascii")
    (card / "intro.snd").write_bytes(b"\x01\x02" * 8)
    (root / "Version.txt").write_bytes(b"118\n")
    made = run_cli("manifest", root)
    assert made.returncode == 0, made.stderr
    return root


def test_cli_help_lists_all_safety_subcommands():
    result = run_cli("--help")
    assert result.returncode == 0
    for name in ("validate", "manifest", "backup", "restore", "diff", "write", "build"):
        assert name in result.stdout


def test_cli_validate_clean_tree_exits_zero_with_slovak_ok(clean_tree: Path):
    result = run_cli("validate", clean_tree)
    assert result.returncode == 0, result.stderr
    assert "Overenie" in result.stdout
    assert "OK" in result.stdout


def test_cli_validate_invalid_ias_exits_one_with_error_code(clean_tree: Path):
    (clean_tree / "mini000" / "01.ias").write_text("{[X:]}\n", encoding="ascii")
    result = run_cli("validate", clean_tree)
    assert result.returncode == 1
    assert "Chyby" in result.stdout
    assert "IAS_UNKNOWN_OP" in result.stdout


def test_cli_manifest_out_writes_valid_json(clean_tree: Path, tmp_path: Path):
    out = tmp_path / "nested" / "manifest.json"
    result = run_cli("manifest", clean_tree, "--out", out)
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert "mini000/01.ias" in payload["entries"]


def test_cli_manifest_default_out_writes_into_root(clean_tree: Path):
    result = run_cli("manifest", clean_tree)
    assert result.returncode == 0, result.stderr
    assert (clean_tree / "manifest.json").is_file()


def test_cli_backup_creates_verified_manifest(clean_tree: Path, tmp_path: Path):
    dest = tmp_path / "backup"
    result = run_cli("backup", clean_tree, "--dest", dest)
    assert result.returncode == 0, result.stderr
    assert "Záloha" in result.stdout
    assert (dest / "manifest.json").is_file()
    assert (dest / "mini000" / "01.ias").read_bytes() == (
        clean_tree / "mini000" / "01.ias"
    ).read_bytes()


def test_cli_backup_refuses_existing_destination_exits_one(clean_tree: Path, tmp_path: Path):
    dest = tmp_path / "backup"
    dest.mkdir()
    result = run_cli("backup", clean_tree, "--dest", dest)
    assert result.returncode == 1
    assert "Chyba" in result.stderr


def test_cli_restore_restores_backed_up_file(clean_tree: Path, tmp_path: Path):
    dest = tmp_path / "backup"
    assert run_cli("backup", clean_tree, "--dest", dest).returncode == 0
    (clean_tree / "mini000" / "01.ias").unlink()
    result = run_cli("restore", dest, "--dest", clean_tree, "--overwrite")
    assert result.returncode == 0, result.stderr
    assert "Obnovenie" in result.stdout
    assert (clean_tree / "mini000" / "01.ias").read_text(encoding="ascii") == CLEAN_IAS


def test_cli_diff_reports_added_removed_and_modified(tmp_path: Path):
    a, b = tmp_path / "a", tmp_path / "b"
    for root in (a, b):
        root.mkdir()
        (root / "Version.txt").write_bytes(b"117\n")
    (a / "only-a.txt").write_bytes(b"a")
    (b / "only-b.txt").write_bytes(b"b")
    (a / "shared.txt").write_bytes(b"old")
    (b / "shared.txt").write_bytes(b"new")
    result = run_cli("diff", a, b)
    assert result.returncode == 0, result.stderr
    for label in ("Pridané", "Odstránené", "Zmenené"):
        assert label in result.stdout


def test_cli_write_default_is_dry_run_and_writes_nothing(staging: Path, tmp_path: Path):
    target = tmp_path / "card"
    target.mkdir()
    result = run_cli("write", staging, "--dest", target)
    assert result.returncode == 0, result.stderr
    assert "Skúšobný zápis" in result.stdout
    assert not (target / "mini000").exists()


def test_cli_write_apply_without_backup_exits_one(staging: Path, tmp_path: Path):
    target = tmp_path / "card"
    target.mkdir()
    result = run_cli("write", staging, "--dest", target, "--apply")
    assert result.returncode == 1
    assert "Chyba" in result.stderr
    assert "backup" in result.stderr


def test_cli_write_apply_with_backup_copies_files(staging: Path, tmp_path: Path):
    target = tmp_path / "card"
    target.mkdir()
    (target / "Version.txt").write_bytes(b"117\n")
    backup = tmp_path / "backup"
    assert run_cli("backup", target, "--dest", backup).returncode == 0
    result = run_cli("write", staging, "--dest", target, "--apply", "--backup", backup)
    assert result.returncode == 0, result.stderr
    assert "Zápis" in result.stdout
    assert (target / "mini000" / "01.ias").read_text(encoding="ascii") == CLEAN_IAS


def _prepared_content_dir(tmp_path: Path) -> Path:
    prepared = tmp_path / "prepared"
    card = prepared / "mini000"
    card.mkdir(parents=True)
    (card / "01.ias").write_text(CLEAN_IAS, encoding="ascii")
    (card / "intro.snd").write_bytes(b"\x01\x02" * 8)
    (prepared / "Version.txt").write_bytes(b"sk\n")
    assert run_cli("manifest", prepared).returncode == 0
    return prepared


def _base_card_with_effects(tmp_path: Path) -> Path:
    base = tmp_path / "base"
    (base / "Effects").mkdir(parents=True)
    (base / "Effects" / "NL.snd").write_bytes(b"\x09\x08" * 8)
    (base / "Effects" / "WS.snd").write_bytes(b"\x09\x08" * 8)
    (base / "Version.txt").write_bytes(b"117\n")
    return base


def test_cli_build_overlays_base_card_and_preserves_version(tmp_path: Path):
    prepared = _prepared_content_dir(tmp_path)
    base = _base_card_with_effects(tmp_path)
    target = tmp_path / "target"
    target.mkdir()
    backup = tmp_path / "backup"
    assert run_cli("backup", target, "--dest", backup).returncode == 0

    result = run_cli(
        "build", prepared, "--base-card", base,
        "--dest", target, "--apply", "--backup", backup,
    )
    assert result.returncode == 0, result.stderr
    assert (target / "mini000" / "01.ias").is_file()            # SK content
    assert (target / "Effects" / "NL.snd").is_file()            # base infra
    assert (target / "Version.txt").read_bytes() == b"117\n"    # base version kept


def test_cli_build_missing_base_effects_exits_one(tmp_path: Path):
    prepared = _prepared_content_dir(tmp_path)
    base = tmp_path / "empty-base"
    base.mkdir()
    target = tmp_path / "target"
    target.mkdir()

    result = run_cli("build", prepared, "--base-card", base, "--dest", target)
    assert result.returncode == 1
    assert "Chyba" in result.stderr
    assert "Effects" in result.stderr


def test_cli_no_subcommand_exits_nonzero():
    result = run_cli()
    assert result.returncode != 0


def test_cli_main_in_process_maps_filesystem_error_to_slovak_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    from quincy_studio.cli import main

    code = main(["validate", str(tmp_path / "missing")])
    captured = capsys.readouterr()
    assert code == 1
    assert "Chyba:" in captured.err


def test_cli_main_help_exits_zero(capsys: pytest.CaptureFixture[str]):
    from quincy_studio.cli import main

    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    assert "validate" in capsys.readouterr().out
