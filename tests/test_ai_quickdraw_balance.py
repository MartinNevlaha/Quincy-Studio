import json
from collections import Counter

import pytest

from quincy_studio.ai.dataset import build_dataset
from quincy_studio.ai.quickdraw_balance import prepare_balanced_dataset
from tests.test_ai_dataset import _make_corpus


def _quickdraw_file(path, label):
    with path.open("w", encoding="utf-8") as file:
        for i in range(1, 150):
            file.write(json.dumps({
                "key_id": f"{label}-{i}", "word": label, "recognized": i > 5,
                "drawing": [[[0, i, 255], [0, (i * 3) % 256, 200]]],
            }) + "\n")


def test_balanced_dataset_keeps_matching_pmd_and_has_disjoint_exact_quotas(tmp_path):
    root = tmp_path / "original_sd_eng"
    _make_corpus(root)
    original = tmp_path / "pmd"
    build_dataset([root], original)
    raw = tmp_path / "raw"
    raw.mkdir()
    _quickdraw_file(raw / "cat.ndjson", "cat")
    _quickdraw_file(raw / "apple.ndjson", "apple")
    splits = {"train": 10, "validation": 5, "test": 5}

    report = prepare_balanced_dataset(raw, original, tmp_path / "first", quotas=splits, seed=3)
    repeated = prepare_balanced_dataset(raw, original, tmp_path / "second", quotas=splits, seed=3)

    assert report.classes == ("apple", "cat")
    assert report.records == repeated.records
    counts = Counter((r["key"], r["split"]) for r in report.records if r["source"] == "quickdraw")
    assert counts == {(key, split): count for key in report.classes for split, count in splits.items()}
    [base] = [r for r in report.records if r["source"] == "quincy-pmd"]
    assert base["key"] == "apple" and base["split"] == "train"
    seen = {}
    for record in report.records:
        assert seen.setdefault(record["sha256"], record["split"]) == record["split"]
        if record["source"] == "quickdraw":
            assert record["source_line"] > 5
        assert (report.out_dir / "strokes" / f"{record['sha256']}.json").is_file()


def test_balanced_dataset_reports_insufficient_eligible_drawings(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    _quickdraw_file(raw / "cat.ndjson", "cat")
    original = tmp_path / "pmd"
    original.mkdir()
    (original / "index.json").write_text('{"records": []}')
    out = tmp_path / "balanced"
    with pytest.raises(ValueError, match=r"cat.ndjson.*train"):
        prepare_balanced_dataset(raw, original, out, quotas={"train": 200, "validation": 5, "test": 5})
    assert not (out / "index.json").exists()
