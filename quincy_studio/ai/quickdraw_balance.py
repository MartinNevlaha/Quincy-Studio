"""Prepare a balanced, reproducible QuickDraw corpus with sealed holdouts."""
from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import shutil
from pathlib import Path

from .dataset import (
    DatasetManifest, PathPoints, _finalize, _QUICKDRAW_LICENSE, _QUICKDRAW_PROVIDER,
    _quickdraw_strokes, _read_existing_index, normalize_label, stroke_set_hash,
)

_SPLITS = ("train", "validation", "test")
_PIXELS = 255


def _select_drawings(
    path: Path, label: str, quotas: dict[str, int], pmd_hashes: set[str], seed: int,
) -> dict[str, list[tuple[int, int, str, list[PathPoints]]]]:
    """Keep the highest-ranked distinct drawings per split across the whole file."""
    queues = {split: [] for split in _SPLITS}
    chosen: set[str] = set()
    with path.open(encoding="utf-8") as lines:
        for line_no, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if row.get("recognized") is not True:
                    continue
                if normalize_label(row["word"]) != label:
                    raise ValueError(f"expected only examples of {label!r}")
                ranking = hashlib.blake2b(
                    f"{seed}:{row['key_id']}".encode("utf-8"), digest_size=8,
                ).digest()
                priority = -int.from_bytes(ranking, "big")
                if all(len(queue) >= quotas[split] and priority <= queue[0][0]
                       for split, queue in queues.items()):
                    continue
                strokes = _quickdraw_strokes(row["drawing"], 6 / _PIXELS, _PIXELS)
            except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
                raise ValueError(f"{path}:{line_no}: {exc}") from exc
            if not any(len(stroke) > 1 for stroke in strokes):
                continue
            digest = stroke_set_hash(strokes)
            if digest in chosen:
                continue
            bucket = int(digest[:8], 16) % 10
            split = "train" if bucket < 8 or digest in pmd_hashes else _SPLITS[bucket - 7]
            queue = queues[split]
            item = (priority, line_no, digest, strokes)
            if len(queue) < quotas[split]:
                heapq.heappush(queue, item)
            elif priority > queue[0][0]:
                removed = heapq.heapreplace(queue, item)
                chosen.remove(removed[2])
            else:
                continue
            chosen.add(digest)
    if incomplete := [f"{split} {len(queues[split])}/{quotas[split]}"
                      for split in _SPLITS if len(queues[split]) != quotas[split]]:
        raise ValueError(f"{path}: insufficient distinct recognized drawings ({', '.join(incomplete)})")
    return queues


def prepare_balanced_dataset(
    raw_dir: Path, pmd_dir: Path, out_dir: Path, *,
    quotas: dict[str, int], seed: int = 0,
) -> DatasetManifest:
    """Select exact per-class quotas and copy only PMD samples of those classes.

    QuickDraw samples are ranked over each full source file. Identical stroke
    hashes always land in the same split, even across class files or PMD.
    """
    if set(quotas) != set(_SPLITS) or min(quotas.values()) < 1:
        raise ValueError("provide positive train, validation and test quotas")
    files = sorted(Path(raw_dir).glob("*.ndjson"))
    labels = [normalize_label(path.stem) for path in files]
    if not labels or len(set(labels)) != len(labels):
        raise ValueError(f"{raw_dir}: expected local NDJSON files with unique class names")
    if not (pmd_dir / "index.json").is_file():
        raise FileNotFoundError(f"PMD dataset index not found: {pmd_dir / 'index.json'}")
    base = _read_existing_index(pmd_dir)
    records = [
        {**record, "split": "train"} for record in base["records"]
        if record["source"] == "quincy-pmd" and record["key"] in labels
    ]
    pmd_hashes = {record["sha256"] for record in records}
    used_sources = {source for record in records for source in record["sources"]}
    repairs = [repair for repair in base.get("repairs", []) if repair["source"] in used_sources]

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=False)
    strokes_dir = out_dir / "strokes"
    strokes_dir.mkdir()
    for digest in sorted(pmd_hashes):
        name = f"{digest}.json"
        shutil.copyfile(pmd_dir / "strokes" / name, strokes_dir / name)
    for repair in repairs:
        target = out_dir / repair["output"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pmd_dir / repair["output"], target)

    stored = set(pmd_hashes)
    for path, label in zip(files, labels, strict=True):
        draws = _select_drawings(path, label, quotas, pmd_hashes, seed)
        for split, queue in draws.items():
            for _, line_no, digest, strokes in sorted(queue, reverse=True):
                record = {
                    "key": label, "sha256": digest, "strokes_count": len(strokes),
                    "sources": [f"quickdraw:{path.name}"], "source_line": line_no,
                    "language": None, "folder": path.stem, "source": "quickdraw",
                    "license": _QUICKDRAW_LICENSE, "provider": _QUICKDRAW_PROVIDER,
                    "redistributable": False, "split": split,
                }
                if digest not in stored:
                    (strokes_dir / f"{digest}.json").write_text(
                        json.dumps({"strokes": strokes}, separators=(",", ":")), encoding="utf-8",
                    )
                    stored.add(digest)
                records.append(record)
    return _finalize(out_dir, records, repairs=repairs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_dir", type=Path)
    parser.add_argument("pmd_dataset", type=Path)
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--train-per-class", type=int, default=8000)
    parser.add_argument("--validation-per-class", type=int, default=1000)
    parser.add_argument("--test-per-class", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    quotas = {split: getattr(args, f"{split}_per_class") for split in _SPLITS}
    try:
        result = prepare_balanced_dataset(args.raw_dir, args.pmd_dataset, args.out_dir, quotas=quotas, seed=args.seed)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not prepare balanced dataset: {exc}\n")
    print(f"{result.out_dir} | {len(result.classes)} classes | {result.count} samples")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
