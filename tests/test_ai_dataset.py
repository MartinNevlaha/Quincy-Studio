"""TDD tests for the drawing dataset: decode a shipped .pmd to cm strokes,
normalize class labels, dedup case-insensitively, and record provenance + a
non-redistributable license marker (ADR-007)."""
import json
import struct
from pathlib import Path

import pytest

from quincy_formats.errors import PmdStructureError
from quincy_formats.pmd import PmdDrawing, PmdPoint, PmdSegment, read_pmd
from quincy_studio.ai.dataset import (
    DatasetManifest,
    build_dataset,
    decode_pmd_to_strokes,
    normalize_label,
    stroke_set_hash,
)


def _pmd_bytes(points):
    """magic + segment_count + (point_count + (left,right) floats)."""
    out = bytearray(b"\x01")
    out += struct.pack("<i", 1)                 # one segment
    out += struct.pack("<i", len(points))
    for left, right in points:
        out += struct.pack("<ff", left, right)
    return bytes(out)


def test_decode_pmd_to_strokes_uses_angles_to_coord():
    d = PmdDrawing(
        "t",
        (PmdSegment((PmdPoint(60.0, 90.0), PmdPoint(70.0, 100.0))),),
    )
    strokes = decode_pmd_to_strokes(d)
    assert len(strokes) == 1
    assert len(strokes[0]) == 2
    assert all(len(pt) == 2 for pt in strokes[0])
    # a second, distinct segment becomes a second polyline
    d2 = PmdDrawing(
        "t",
        (
            PmdSegment((PmdPoint(60.0, 90.0),)),
            PmdSegment((PmdPoint(70.0, 100.0), PmdPoint(80.0, 110.0))),
        ),
    )
    assert len(decode_pmd_to_strokes(d2)) == 2


def test_normalize_label_strips_digits_and_lowercases():
    assert normalize_label("1apple0") == "apple"
    assert normalize_label("CUP0000") == "cup"
    assert normalize_label("1Bluebe") == "bluebe"


def test_stroke_set_hash_is_direction_sensitive():
    # A stroke set is a list of polylines, each polyline a list of (x, y) points.
    a = [[(1.0, 2.0), (3.0, 4.0)]]
    b = [[(1.0, 2.0), (3.0, 4.0)]]
    c = [[(3.0, 4.0), (1.0, 2.0)]]        # same stroke, reversed direction
    assert stroke_set_hash(a) == stroke_set_hash(b)
    assert stroke_set_hash(a) != stroke_set_hash(c)


def _make_corpus(root: Path) -> None:
    # apple folder: two segment files, one .PMD (case mix) -> ONE drawing
    # (folder = one complete object = concatenation of its segment files).
    (root / "1apple0").mkdir(parents=True, exist_ok=True)
    (root / "1apple0" / "S1.pmd").write_bytes(_pmd_bytes([(60.0, 90.0), (70.0, 100.0)]))
    (root / "1apple0" / "S2.PMD").write_bytes(_pmd_bytes([(61.0, 91.0), (71.0, 101.0)]))
    # cup folder: one file, distinct content
    (root / "cup0000").mkdir(parents=True, exist_ok=True)
    (root / "cup0000" / "LC.pmd").write_bytes(_pmd_bytes([(80.0, 120.0), (81.0, 121.0)]))


def test_build_dataset_decodes_dedups_marks_reference_only(tmp_path):
    root = tmp_path / "original_sd_eng"
    _make_corpus(root)
    out = tmp_path / "dataset"
    manifest = build_dataset([root], out)

    assert isinstance(manifest, DatasetManifest)
    assert manifest.reference_only is True                 # ADR-007
    assert manifest.count >= 2
    assert "apple" in manifest.classes
    assert "cup" in manifest.classes
    assert (out / "index.json").is_file()
    assert (out / "manifest.json").is_file()
    assert (out / "strokes").is_dir()

    # every written sample has >=1 stroke and records provenance
    for rec in manifest.records:
        assert rec["sha256"]
        assert rec["sources"]
        assert rec["key"]


def test_build_dataset_folder_is_one_sample_with_all_segments(tmp_path):
    root = tmp_path / "original_sd_eng"
    _make_corpus(root)
    out = tmp_path / "dataset"
    manifest = build_dataset([root], out)
    apple = [r for r in manifest.records if r["key"] == "apple"]
    assert len(apple) == 1                     # one folder -> one drawing
    assert apple[0]["strokes_count"] == 2      # S1 + S2 concatenated


def test_build_dataset_dedups_case_insensitive_duplicate_files(tmp_path):
    # S1.pmd and S1.PMD with IDENTICAL content are the same logical file.
    root = tmp_path / "original_sd_eng"
    (root / "cup0000").mkdir(parents=True, exist_ok=True)
    (root / "cup0000" / "S1.pmd").write_bytes(_pmd_bytes([(80.0, 120.0), (81.0, 121.0)]))
    (root / "cup0000" / "S1.PMD").write_bytes(_pmd_bytes([(80.0, 120.0), (81.0, 121.0)]))
    out = tmp_path / "dataset"
    manifest = build_dataset([root], out)
    cup = [r for r in manifest.records if r["key"] == "cup"]
    assert len(cup) == 1
    assert cup[0]["strokes_count"] == 1        # duplicate file collapsed


def test_build_dataset_rejects_missing_root(tmp_path):
    with pytest.raises(ValueError):
        build_dataset([tmp_path / "does_not_exist"], tmp_path / "out")


def test_build_dataset_real_corpus_smoke(tmp_path):
    """Proves the decode against REAL shipped bytes (test_sd_files)."""
    root = Path(__file__).resolve().parents[1] / "test_sd_files"
    if not root.is_dir():
        pytest.skip("test_sd_files not present")
    out = tmp_path / "smoke"
    manifest = build_dataset([root], out)
    assert manifest.count > 0
    assert all(r["strokes_count"] >= 1 for r in manifest.records)


def _quickdraw_ndjson(path: Path) -> None:
    import json
    cat = [[[0.0, 1.0, 2.0], [0.0, 1.0, 2.0], [0, 100, 200]]]        # one 3-pt stroke
    cat_dup = [[[0.0, 1.0, 2.0], [0.0, 1.0, 2.0], [5, 150, 250]]]     # same shape, diff time
    dog = [[[0.0, 0.0, 1.0], [1.0, 1.0, 2.0]], [[1.0, 1.0], [2.0, 0.0]]]  # two strokes
    with path.open("w", encoding="utf-8") as fh:
        for word, drawing in (("cat", cat), ("cat", cat_dup), ("dog", dog)):
            fh.write(json.dumps({"word": word, "drawing": drawing}) + "\n")


def test_ingest_quickdraw_parses_tags_and_dedups(tmp_path):
    from quincy_studio.ai.dataset import ingest_quickdraw

    src = tmp_path / "quickdraw"
    src.mkdir()
    _quickdraw_ndjson(src / "cat.ndjson")
    _quickdraw_ndjson(src / "dog.ndjson")
    out = tmp_path / "ds"

    manifest = ingest_quickdraw([src], out, scale_cm=6.0)
    # cat appears twice with identical shape -> dedups to 1; dog -> 1
    assert manifest.count == 2
    assert "cat" in manifest.classes and "dog" in manifest.classes
    for rec in manifest.records:
        assert rec["source"] == "quickdraw"
        assert rec["license"] == "CC BY 4.0"
        assert rec["redistributable"] is False
        assert rec["strokes_count"] >= 1


def test_ingest_quickdraw_scales_coordinates(tmp_path):
    from quincy_studio.ai.dataset import ingest_quickdraw

    src = tmp_path / "qd"
    src.mkdir()
    _quickdraw_ndjson(src / "cat.ndjson")
    out = tmp_path / "ds"
    ingest_quickdraw([src], out, scale_cm=6.0)
    import json
    data = json.loads((out / "index.json").read_text())
    sha = next(r["sha256"] for r in data["records"] if r["key"] == "cat")
    strokes = json.loads((out / "strokes" / f"{sha}.json").read_text())["strokes"]
    # first point (0,0)->(0,0); second (1,1)->(6,6) at scale_cm=6.0
    assert strokes[0][1] == [6.0, 6.0]


def test_ingest_quickdraw_merges_into_existing_dataset(tmp_path):
    from quincy_studio.ai.dataset import build_dataset, ingest_quickdraw

    # a tiny shipped .pmd corpus
    root = tmp_path / "original_sd_eng"
    (root / "cup0000").mkdir(parents=True)
    (root / "cup0000" / "LC.pmd").write_bytes(_pmd_bytes([(80.0, 120.0), (81.0, 121.0)]))
    out = tmp_path / "ds"
    build_dataset([root], out)
    before = next(r["sha256"] for r in json.loads((out / "index.json").read_text())["records"])

    src = tmp_path / "qd"; src.mkdir()
    _quickdraw_ndjson(src / "cat.ndjson")
    ingest_quickdraw([src], out)

    records = json.loads((out / "index.json").read_text())["records"]
    assert before in {r["sha256"] for r in records}          # pmd sample kept
    assert any(r.get("source") == "quickdraw" for r in records)  # quickdraw added


@pytest.mark.parametrize(
    ("kind", "raw", "points"),
    [
        ("trailing_bytes", _pmd_bytes([(60, 90), (61, 91)]) + b"\x00\x00\x70\x42", 2),
        ("legacy_single_stroke", struct.pack("<BIIffff", 0x31, 2, 1, 60, 90, 61, 91), 2),
        ("nonfinite_prefix", _pmd_bytes([(59, float("nan")), (60, 90), (61, 91)]), 2),
    ],
)
def test_build_dataset_repairs_pmd_to_local_copy_and_records_provenance(tmp_path, kind, raw, points):
    root = tmp_path / "original_sd_eng"
    broken = root / "1apple0" / "S3.PMD"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(raw)
    out = tmp_path / "dataset"

    manifest = build_dataset([root], out, repair_pmd=True)

    assert manifest.classes == ("apple",)
    [repair] = manifest.repairs
    assert repair["kind"] == kind
    assert repair["source"] == str(broken)
    assert repair["removed_points"] == (1 if kind == "nonfinite_prefix" else 0)
    assert broken.read_bytes() == raw
    corrected = out / repair["output"]
    assert len(read_pmd(corrected).segments[0].points) == points
    assert json.loads((out / "manifest.json").read_text())["repairs"] == [repair]
    with pytest.raises(PmdStructureError):
        read_pmd(broken)


@pytest.mark.parametrize("data", [b"\x01", _pmd_bytes([(60, 90)])[:-4]])
def test_build_dataset_refuses_to_guess_missing_pmd_structure(tmp_path, data):
    root = tmp_path / "original_sd_eng"
    broken = root / "1apple0" / "S3.PMD"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(data)
    out = tmp_path / "dataset"

    with pytest.raises(PmdStructureError):
        build_dataset([root], out, repair_pmd=True)

    assert not (out / "index.json").exists()


def test_quickdraw_cli_imports_simplified_pixels_and_caps_each_class(tmp_path, capsys):
    from quincy_studio.ai.dataset import main

    src = tmp_path / "example.ndjson"
    rows = [
        {"word": "cat", "drawing": [[[0, 255], [0, 127.5]], [[64], [64]]]},
        {"word": "cat", "drawing": [[[0, 127.5], [0, 255]]]},
        {"word": "house", "drawing": [[[0, 255], [0, 127.5]], [[64], [64]]]},
    ]
    src.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    out = tmp_path / "dataset"

    args = [str(out), str(src), "--quickdraw", "--limit-per-class", "1"]
    assert main(args) == 0
    assert main(args) == 0

    index = json.loads((out / "index.json").read_text())
    assert [record["key"] for record in index["records"]] == ["cat", "house"]
    sample = out / "strokes" / f"{index['records'][0]['sha256']}.json"
    drawing = json.loads(sample.read_text())["strokes"]
    assert drawing[0] == [[0.0, 0.0], [6.0, 3.0]]
    assert len(drawing[1]) == 1
    assert "cat=1, apple=0, snake=0, house=1" in capsys.readouterr().out


def test_ingest_quickdraw_reports_unequal_axes_with_line_number(tmp_path):
    from quincy_studio.ai.dataset import ingest_quickdraw

    src = tmp_path / "broken.ndjson"
    src.write_text('\n{"word": "cat", "drawing": [[[0, 1], [1]]]}\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"broken.ndjson:2"):
        ingest_quickdraw([src], tmp_path / "dataset")
