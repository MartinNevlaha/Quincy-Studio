"""TDD tests for SD-image/content validation and its rule codes."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

import pytest

from quincy_formats import (
    Card,
    ContentSet,
    IasInstruction,
    IasLine,
    IasProgram,
    Lesson,
    Manifest,
    ManifestEntry,
    PmdDrawing,
    PmdPoint,
    PmdSegment,
    QrPayload,
    QuizItem,
    SndClip,
    ValidationReport,
    serialize_pmd,
    validate_content_set,
    validate_ias,
    validate_pmd,
    validate_sd_image,
    validate_snd,
)

PCM = b"\x00\x01" * 4
PROGRAM = (
    "{[P:/mini000/intro.snd][B:]}\n"
    "{[P:/mini000/intro.snd][D:/mini000/S1.pmd][B:]}\n"
    "\n"
    "{[C:s][a:/mini000/yes.snd][b:/Effects/no.snd]"
    "[c:/mini000/S1.pmd][e:/Effects/Tips/tip.snd]}\n"
)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """Build a small, synthetic, fully valid SD tree (no verbatim SD content)."""
    card = tmp_path / "mini000"
    card.mkdir()
    effects = tmp_path / "Effects"
    effects.mkdir()
    tips = effects / "Tips"
    tips.mkdir()

    (card / "01.ias").write_text(PROGRAM, encoding="ascii")
    for relative in ("mini000/intro.snd", "mini000/yes.snd", "Effects/no.snd", "Effects/Tips/tip.snd"):
        (tmp_path / relative).write_bytes(PCM)
    drawing = PmdDrawing("/mini000/S1.pmd", (PmdSegment((PmdPoint(50.0, 120.0),)),))
    (card / "S1.pmd").write_bytes(serialize_pmd(drawing))
    (tmp_path / "Version.txt").write_bytes(b"117\nplain ascii note\n")
    return tmp_path


def _set_program(root: Path, text: str) -> None:
    (root / "mini000" / "01.ias").write_text(text, encoding="utf-8")


def _codes(report: ValidationReport) -> set[str]:
    return {issue.code for issue in report.issues}


def _with_code(report: ValidationReport, code: str) -> tuple:
    return tuple(issue for issue in report.issues if issue.code == code)


def test_validate_sd_image_clean_synthetic_tree_reports_no_issues(tree: Path):
    report = validate_sd_image(tree)

    assert isinstance(report, ValidationReport)
    assert report.ok
    assert report.issues == ()


def test_validate_ias_missing_asset_reports_error(tree: Path):
    _set_program(tree, "{[P:/mini000/missing.snd][B:]}")

    report = validate_sd_image(tree)
    issues = _with_code(report, "IAS_MISSING_ASSET")

    assert len(issues) == 1
    assert issues[0].severity == "error"
    assert issues[0].path.endswith("01.ias")
    assert issues[0].line_no == 1
    assert "missing.snd" in issues[0].message
    assert not report.ok


def test_validate_sd_image_reports_a_misplaced_card_once(tree: Path):
    _set_program(tree, "{[P:/mini000/intro.snd][D:/mini000/S1.pmd]}\n"
                      "{[P:/mini000/missing.snd]}\n")
    parent = tree / "outer00"
    parent.mkdir()
    (tree / "mini000").rename(parent / "mini000")

    report = validate_sd_image(tree)

    misplaced, missing = report.issues
    assert misplaced.code == "IAS_CARD_MISPLACED"
    assert misplaced.path == "outer00/mini000/01.ias"
    assert "outer00/mini000" in misplaced.message
    assert missing.code == "IAS_MISSING_ASSET"
    assert missing.line_no == 2
    assert "missing.snd" in missing.message
    assert not report.ok


def test_validate_ias_diacritic_answer_reports_sk_answer_unmappable(tree: Path):
    _set_program(
        tree,
        "{[C:\u017e][a:/mini000/yes.snd][b:/Effects/no.snd]"
        "[c:/mini000/S1.pmd][e:/Effects/Tips/tip.snd]}",
    )

    report = validate_sd_image(tree)
    issues = _with_code(report, "SK_ANSWER_UNMAPPABLE")

    assert len(issues) == 1
    assert issues[0].severity == "error"
    assert "\u017e" in issues[0].message
    assert not report.ok


def test_validate_ias_program_with_diacritic_answer_reports_sk_answer_unmappable(tree: Path):
    quiz = (
        IasInstruction("C", "\u017e", None, 1, 2),
        IasInstruction("a", "/mini000/yes.snd", "/mini000/yes.snd", 1, 7),
        IasInstruction("b", "/Effects/no.snd", "/Effects/no.snd", 1, 28),
        IasInstruction("c", "/mini000/S1.pmd", "/mini000/S1.pmd", 1, 47),
        IasInstruction("e", "/Effects/Tips/tip.snd", "/Effects/Tips/tip.snd", 1, 67),
    )
    program = IasProgram("/mini000/01.ias", (IasLine(1, quiz),))

    issues = validate_ias(program, root=tree)

    assert [issue.code for issue in issues] == ["SK_ANSWER_UNMAPPABLE"]
    assert issues[0].line_no == 1


@pytest.mark.parametrize(
    ("source", "code", "fragment"),
    [
        ("{[P:/mini000/intro.snd]", "IAS_SYNTAX", "01.ias"),
        ("{[X:/mini000/intro.snd]}", "IAS_UNKNOWN_OP", "X"),
        ("{[P:/mini000/../intro.snd]}", "IAS_BAD_PATH", ".."),
        ("{[C:s][a:/mini000/yes.snd]}", "IAS_QUIZ_INCOMPLETE", "a/b/c/e"),
    ],
)
def test_validate_ias_invalid_source_reports_specific_code(tree: Path, source: str, code: str, fragment: str):
    _set_program(tree, source)

    report = validate_sd_image(tree)
    issues = _with_code(report, code)

    assert len(issues) == 1, report.issues
    assert issues[0].severity == "error"
    assert issues[0].line_no == 1
    assert fragment in issues[0].message or fragment in str(issues[0])


def test_validate_ias_case_mismatch_reports_warning_not_error(tree: Path):
    _set_program(tree, PROGRAM.replace("/mini000/S1.pmd", "/mini000/S1.PMD"))

    report = validate_sd_image(tree)
    issues = _with_code(report, "IAS_CASE_MISMATCH")

    assert len(issues) == 1
    assert issues[0].severity == "warning"
    assert "IAS_MISSING_ASSET" not in _codes(report)
    assert report.ok


def test_validate_sd_image_case_collision_reports_warning(tree: Path):
    (tree / "mini000" / "S1.PMD").write_bytes((tree / "mini000" / "S1.pmd").read_bytes())

    report = validate_sd_image(tree)
    issues = _with_code(report, "IAS_CASE_MISMATCH")

    assert issues
    assert all(issue.severity == "warning" for issue in issues)
    assert report.ok


def test_validate_sd_image_short_folder_reports_qr_folder_length_warning(tree: Path):
    (tree / "ab").mkdir()

    report = validate_sd_image(tree)
    issues = _with_code(report, "QR_FOLDER_LENGTH")

    assert len(issues) == 1
    assert issues[0].severity == "warning"
    assert "ab" in issues[0].message
    assert report.ok


def test_validate_sd_image_pmd_structure_error_reports_error(tree: Path):
    (tree / "mini000" / "S2.pmd").write_bytes(b"\x02\x00\x00\x00\x00\x00\x00\x00")

    report = validate_sd_image(tree)
    issues = _with_code(report, "PMD_STRUCTURE")

    assert len(issues) == 1
    assert issues[0].severity == "error"
    assert "offset" in issues[0].message
    assert not report.ok


@pytest.mark.parametrize("angle", [200.0, -1.0])
def test_validate_pmd_angle_outside_domain_reports_warning(angle: float):
    drawing = PmdDrawing("x.pmd", (PmdSegment((PmdPoint(angle, 120.0),)),))

    issues = validate_pmd(drawing, path="x.pmd")

    assert len(issues) == 1
    assert issues[0].code == "PMD_ANGLE_OUT_OF_DOMAIN"
    assert issues[0].severity == "warning"
    assert str(angle) in issues[0].message


def test_validate_pmd_angle_inside_domain_reports_no_issues():
    drawing = PmdDrawing("x.pmd", (PmdSegment((PmdPoint(10.0, 70.0), PmdPoint(110.0, 170.0))),))

    assert validate_pmd(drawing, path="x.pmd") == []


@pytest.mark.parametrize(
    ("data", "code"),
    [(b"", "SND_EMPTY"), (b"\x00\x01\x02", "SND_ODD_LENGTH")],
)
def test_validate_sd_image_invalid_snd_reports_error(tree: Path, data: bytes, code: str):
    (tree / "mini000" / "bad.snd").write_bytes(data)

    report = validate_sd_image(tree)
    issues = _with_code(report, code)

    assert len(issues) == 1
    assert issues[0].severity == "error"
    assert not report.ok


def test_validate_snd_clip_reports_format_issues():
    assert validate_snd(SndClip("ok.snd", PCM), path="ok.snd") == []

    odd = validate_snd(SndClip("odd.snd", b"\x00" * 3), path="odd.snd")
    assert [issue.code for issue in odd] == ["SND_ODD_LENGTH"]

    wrong_rate = validate_snd(SndClip("rate.snd", PCM, sample_rate=22050), path="rate.snd")
    assert [issue.code for issue in wrong_rate] == ["SND_FORMAT"]


def test_validate_sd_image_missing_version_txt_reports_warning(tree: Path):
    (tree / "Version.txt").unlink()

    report = validate_sd_image(tree)
    issues = _with_code(report, "VERSION_TXT_MISSING")

    assert len(issues) == 1
    assert issues[0].severity == "warning"
    assert report.ok


def test_validate_sd_image_accepts_gb18030_version_and_ignores_os_metadata(tree: Path):
    (tree / "Version.txt").write_bytes(b"117\r\n//\xc9\xcf\xc3\xe6\r\n")
    metadata = tree / "System Volume Information"
    metadata.mkdir()
    (metadata / "unexpected.ias").write_bytes(b"malformed")

    assert validate_sd_image(tree).issues == ()


def test_validate_sd_image_unknown_version_encoding_reports_warning(tree: Path):
    (tree / "Version.txt").write_bytes(b"117\n\xff\n")

    report = validate_sd_image(tree)
    issues = _with_code(report, "VERSION_TXT_ENCODING")

    assert len(issues) == 1
    assert issues[0].severity == "warning"
    assert "GB18030" in issues[0].message
    assert report.ok


def test_validate_sd_image_manifest_hash_and_presence_rules(tree: Path):
    entry = ManifestEntry(
        path="mini000/intro.snd", size=len(PCM),
        sha256=hashlib.sha256(PCM).hexdigest(), kind="snd",
    )
    manifest = Manifest(entries={entry.path: entry})

    clean = validate_sd_image(tree, manifest=manifest)
    assert "MANIFEST_HASH_MISMATCH" not in _codes(clean)
    assert "MANIFEST_MISSING" not in _codes(clean)
    assert "MANIFEST_EXTRA" in _codes(clean)

    tampered = Manifest(entries={entry.path: ManifestEntry(
        entry.path, entry.size, "0" * 64, "snd",
    )})
    report = validate_sd_image(tree, manifest=tampered)
    assert _with_code(report, "MANIFEST_HASH_MISMATCH")[0].severity == "error"

    absent = ManifestEntry("mini000/absent.snd", 8, "0" * 64, "snd")
    report = validate_sd_image(tree, manifest=Manifest(entries={absent.path: absent}))
    assert _with_code(report, "MANIFEST_MISSING")[0].severity == "error"


def test_validate_sd_image_ias_scan_cap_reports_truncation(tree: Path):
    _set_program(tree, "{[B:]}\n" * 10)

    report = validate_sd_image(tree, max_ias_lines=3)
    issues = _with_code(report, "IAS_SCAN_TRUNCATED")

    assert len(issues) == 1
    assert issues[0].severity == "warning"
    assert "3" in issues[0].message


def test_validate_content_set_reports_diacritic_quiz_answer(tree: Path):
    quiz = QuizItem("\u017e", "/mini000/yes.snd", "/Effects/no.snd", "/mini000/S1.pmd", "/Effects/Tips/tip.snd")
    card = Card(
        folder="mini000", payload=QrPayload("A", "mini000"), program="/mini000/01.ias",
        lessons=(Lesson("mini000", 1, None, None, (quiz,)),), assets=(),
    )
    content = ContentSet("sk", tree, (card,), Manifest())

    report = validate_content_set(content)
    issues = _with_code(report, "SK_ANSWER_UNMAPPABLE")

    assert len(issues) == 1
    assert issues[0].severity == "error"
    assert not report.ok


def test_validate_sd_image_reference_baseline_records_findings(reference_roots: list[Path]):
    """Record (not enforce) per-root findings; strictness is a later gate."""
    summaries: dict[str, dict[str, int]] = {}
    for root in reference_roots:
        report = validate_sd_image(root)
        counts = dict(Counter(issue.code for issue in report.issues))
        summaries[root.name] = counts
        print(f"[baseline] {root.name}: ok={report.ok} issues={counts}")

        assert all(issue.code and issue.path for issue in report.issues)
        assert all(issue.severity in ("error", "warning") for issue in report.issues)

    assert len(summaries) == len(reference_roots)
