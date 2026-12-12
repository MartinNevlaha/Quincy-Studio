"""Drawing dataset: decode the shipped ``.pmd`` corpus to cm-space strokes.

This is the *data-preparation* half of the QuincyDraw pipeline. It turns the
robot's motor-angle ``.pmd`` files into line-drawing strokes in **cm canvas
space** (via :func:`quincy_formats.kinematics.angles_to_coord`) -- exactly the
space the drawing model learns in and the existing ``trace_to_pmd`` consumes.

It is stdlib-only (no torch/numpy): decoding is pure math, so it runs anywhere
and is cheap to test against the real shipped bytes.

Licensing (ADR-007): the decoded strokes are a *derivative* of the shipped
content and are **reference-only** -- used for LOCAL training only. They are
never redistributed and never packaged into a ``.quincy`` bundle; the manifest
records this so no downstream step can accidentally ship them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from quincy_formats.errors import PmdStructureError
from quincy_formats.kinematics import angles_to_coord
from quincy_formats.models import PmdDrawing
from quincy_formats.pmd import MAGIC, parse_pmd, read_pmd

PathPoints = list[tuple[float, float]]

_DATASET_VERSION = "1.0"
_LANGUAGE_PREFIX = "original_sd_"

# Google Quick, Draw! is CC BY 4.0 (NOT CC0 -- verified 2026-12-10). We only use
# it for LOCAL pretraining and never redistribute it, so attribution is not
# triggered; we still record provenance here as hygiene.
_QUICKDRAW_LICENSE = "CC BY 4.0"
_QUICKDRAW_PROVIDER = "Google, Inc."


@dataclass(frozen=True, slots=True)
class StrokeSample:
    """One decoded drawing: a class label, its cm polylines, and provenance."""

    key: str
    strokes: tuple[PathPoints, ...]
    sources: tuple[str, ...]
    sha256: str


@dataclass(frozen=True, slots=True)
class DatasetManifest:
    """Summary of a built dataset (the machine index is ``index.json``)."""

    out_dir: Path
    count: int
    classes: tuple[str, ...]
    records: tuple[dict, ...]
    reference_only: bool
    repairs: tuple[dict, ...] = ()


def decode_pmd_to_strokes(drawing: PmdDrawing) -> list[PathPoints]:
    """Return one cm polyline per non-empty segment of ``drawing``.

    Each point's (left, right) motor angles are resolved to an (x, y) canvas
    position in cm. Segments become separate polylines (a pen lift between
    them); empty polylines are dropped.
    """
    strokes: list[PathPoints] = []
    for segment in drawing.segments:
        polyline: PathPoints = [
            angles_to_coord(point.left_angle_deg, point.right_angle_deg)
            for point in segment.points
        ]
        if polyline:
            strokes.append(polyline)
    return strokes


def normalize_label(folder: str) -> str:
    """Reduce a card folder name to a stable ascii class label.

    ``1apple0`` -> ``apple``, ``CUP0000`` -> ``cup``, ``1Bluebe`` -> ``bluebe``.
    Leading/trailing digits are stripped, the result is lower-cased, and any
    run of non-alphanumeric characters becomes a single ``_``.
    """
    text = folder.casefold().strip()
    text = text.lstrip("0123456789").rstrip("0123456789")
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text or folder.casefold().strip("_") or "obj"


def stroke_set_hash(strokes: list[PathPoints]) -> str:
    """Content hash of a stroke set.

    Direction *within* a polyline matters (a stroke and its reverse differ);
    the order of pen-lifted polylines does *not* (they are sorted before
    hashing). This is what makes the dedup stable and case-insensitive.
    """
    canonical_polylines = []
    for polyline in strokes:
        points = tuple((round(x, 4), round(y, 4)) for x, y in polyline)
        canonical_polylines.append(points)
    canonical = tuple(sorted(canonical_polylines))
    payload = json.dumps(canonical, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def _language_of(root: Path) -> str | None:
    name = root.name
    if name.startswith(_LANGUAGE_PREFIX):
        return name[len(_LANGUAGE_PREFIX):] or None
    return None


def _unique_segment_files(files: list[Path]) -> list[Path]:
    """Dedup segment files by case-insensitive basename, sorted deterministically."""
    chosen: dict[str, Path] = {}
    for path in files:
        chosen.setdefault(path.name.casefold(), path)
    return [chosen[name] for name in sorted(chosen)]


def _repair_bytes(data: bytes, error: PmdStructureError) -> tuple[bytes, str, int] | None:
    if " trailing byte(s) after drawing" in error.detail:
        # All declared strokes were parsed before EOF verification.
        return data[:error.offset], "trailing_bytes", 0

    if len(data) < 9:
        return None
    magic, first, second = struct.unpack_from("<Bii", data)
    if magic == 0x31 and second == 1 and first > 0 and len(data) == 9 + first * 8:
        # The two English test drawings store point count before stroke count.
        return struct.pack("<Bii", MAGIC, second, first) + data[9:], "legacy_single_stroke", 0

    if (
        magic == MAGIC and first == 1 and len(data) == 9 + second * 8
        and error.offset == 9 and "non-finite angle" in error.detail
    ):
        # One shipped stroke starts with missing motor angles. Keep its finite suffix.
        dropped = 0
        for pair in struct.iter_unpack("<ff", memoryview(data)[9:]):
            if all(math.isfinite(angle) for angle in pair):
                break
            dropped += 1
        if second - dropped >= 2:
            header = struct.pack("<Bii", MAGIC, first, second - dropped)
            return header + data[9 + dropped * 8:], "nonfinite_prefix", dropped
    return None


def _read_repaired_pmd(path: Path, out_dir: Path, relative: Path, repairs: list[dict]) -> PmdDrawing:
    data = path.read_bytes()
    try:
        return parse_pmd(data, source_name=path)
    except PmdStructureError as error:
        repair = _repair_bytes(data, error)
        if repair is None:
            raise
        corrected, kind, removed_points = repair
        drawing = parse_pmd(corrected, source_name=path)
        target = out_dir / relative
        if target.resolve() == path.resolve():
            raise ValueError(f"repair output points to the original PMD: {path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(corrected)
        elif target.read_bytes() != corrected:
            raise FileExistsError(f"repair output already exists with different bytes: {target}")
        repairs.append({
            "kind": kind,
            "source": str(path),
            "output": relative.as_posix(),
            "source_sha256": hashlib.sha256(data).hexdigest(),
            "output_sha256": hashlib.sha256(corrected).hexdigest(),
            "removed_bytes": len(data) - len(corrected),
            "removed_points": removed_points,
            "source_error": error.detail,
        })
        return drawing


def build_dataset(
    roots: list[Path],
    out_dir: Path,
    *,
    languages: tuple[str, ...] | None = None,
    dedup: bool = True,
    repair_pmd: bool = False,
) -> DatasetManifest:
    """Decode a corpus of ``.pmd`` roots into a cm-stroke dataset at ``out_dir``.

    A card *folder* is one training sample: its segment files (``.pmd``/``.PMD``,
    case-insensitively de-duplicated) are decoded and concatenated into one
    stroke set. Samples are deduplicated by ``(label, content-hash)`` when
    ``dedup`` is true. Writes ``strokes/<sha>.json`` (per sample),
    ``index.json`` (machine index) and ``manifest.json`` (human summary with
    the ADR-007 reference-only marker). With ``repair_pmd=True``, supported
    repairs are written under ``repaired_pmd/`` and recorded in the manifest.
    """
    out_dir = Path(out_dir)
    if languages is not None and not isinstance(languages, (tuple, list)):
        raise TypeError("languages must be a tuple of language codes or None")

    seen: set[tuple[str, str]] = set()
    records: list[dict] = []
    repairs: list[dict] = []
    strokes_dir = out_dir / "strokes"
    strokes_dir.mkdir(parents=True, exist_ok=True)

    for root in roots:
        root = Path(root)
        if not root.is_dir():
            raise ValueError(f"corpus root does not exist: {root}")
        language = _language_of(root)
        if languages is not None and language is not None and language not in languages:
            continue

        folders: dict[Path, list[Path]] = {}
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.lower() == ".pmd":
                folders.setdefault(path.parent, []).append(path)

        for folder in sorted(folders):
            files = _unique_segment_files(folders[folder])
            strokes: list[PathPoints] = []
            sources: list[str] = []
            for file_path in files:
                if repair_pmd:
                    relative = Path("repaired_pmd") / root.name / file_path.relative_to(root)
                    drawing = _read_repaired_pmd(file_path, out_dir, relative, repairs)
                else:
                    drawing = read_pmd(file_path)
                strokes.extend(decode_pmd_to_strokes(drawing))
                sources.append(str(file_path))
            if not strokes:
                continue

            key = normalize_label(folder.name)
            sha = stroke_set_hash(strokes)
            if dedup and (key, sha) in seen:
                continue
            if dedup:
                seen.add((key, sha))

            sample = StrokeSample(
                key=key,
                strokes=tuple(strokes),
                sources=tuple(sources),
                sha256=sha,
            )
            record = {
                "key": sample.key,
                "sha256": sample.sha256,
                "strokes_count": len(sample.strokes),
                "sources": list(sample.sources),
                "language": language,
                "folder": folder.name,
                "source": "quincy-pmd",
            }
            records.append(record)
            (strokes_dir / f"{sha}.json").write_text(
                json.dumps(
                    {
                        "key": sample.key,
                        "sha256": sample.sha256,
                        "strokes": [list(p) for p in sample.strokes],
                        "sources": list(sample.sources),
                        "language": language,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

    return _finalize(out_dir, records, repairs=repairs)


def _read_existing_index(out_dir: Path) -> dict:
    """Load the catalog already written to ``out_dir/index.json`` for merging."""
    index_path = out_dir / "index.json"
    if not index_path.is_file():
        return {}
    return json.loads(index_path.read_text(encoding="utf-8"))


def _finalize(out_dir: Path, records: list[dict], *, repairs: list[dict]) -> DatasetManifest:
    """Write ``index.json`` + ``manifest.json`` from ``records``."""
    classes = tuple(sorted({rec["key"] for rec in records}))
    index = {
        "format": "quincy-draw-dataset",
        "version": _DATASET_VERSION,
        "count": len(records),
        "classes": classes,
        "reference_only": True,
        "records": records,
        "repairs": repairs,
    }
    (out_dir / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    manifest_doc = {
        "format": "quincy-draw-dataset",
        "version": _DATASET_VERSION,
        "count": len(records),
        "classes": classes,
        "reference_only": True,
        "redistributable": False,
        "license_note": (
            "ADR-007: decoded from shipped .pmd for LOCAL TRAINING only; never "
            "redistribute and never package into a .quincy bundle."
        ),
        "generated_by": "quincy-studio",
        "out_dir": str(out_dir),
        "repairs": repairs,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest_doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return DatasetManifest(
        out_dir=out_dir, count=len(records), classes=classes,
        records=tuple(records), reference_only=True, repairs=tuple(repairs),
    )


def ingest_quickdraw(
    sources: list[Path],
    out_dir: Path,
    *,
    scale_cm: float = 6.0,
    dedup: bool = True,
    coordinate_extent: float | None = None,
    limit_per_class: int | None = None,
) -> DatasetManifest:
    """Ingest Google Quick, Draw! ``.ndjson`` drawings into the same dataset.

    Reads the ``drawing`` field of each line (a list of strokes, each stroke
    ``[x_array, y_array, optional_time_array]``), scales the coordinates to cm,
    and writes the same ``strokes/<sha>.json`` + ``index.json`` layout as
    :func:`build_dataset`, tagged ``source=quickdraw`` /
    ``license=CC BY 4.0`` / ``redistributable=false``. Merges into an existing
    ``out_dir``. Set ``coordinate_extent=255`` for Google's simplified pixels.
    Without an extent, ``scale_cm`` is a direct coordinate multiplier.
    """
    if not math.isfinite(scale_cm) or scale_cm <= 0:
        raise ValueError(f"scale_cm must be finite and positive, got {scale_cm!r}")
    if coordinate_extent is not None and (not math.isfinite(coordinate_extent) or coordinate_extent <= 0):
        raise ValueError(f"coordinate_extent must be finite and positive, got {coordinate_extent!r}")
    if limit_per_class is not None and limit_per_class < 1:
        raise ValueError("limit_per_class must be positive")
    scale = scale_cm / coordinate_extent if coordinate_extent is not None else scale_cm

    out_dir = Path(out_dir)
    strokes_dir = out_dir / "strokes"
    strokes_dir.mkdir(parents=True, exist_ok=True)

    existing = _read_existing_index(out_dir)
    records: list[dict] = existing.get("records", [])
    existing_quickdraw = [record for record in records if record.get("source") == "quickdraw"]
    seen = {(rec["key"], rec["sha256"]) for rec in existing_quickdraw} if dedup else set()
    counts = Counter(record["key"] for record in existing_quickdraw)

    ndjson_files: list[Path] = []
    for src in sources:
        src = Path(src)
        if not src.exists():
            raise ValueError(f"quickdraw source does not exist: {src}")
        if src.is_dir():
            ndjson_files.extend(sorted(src.rglob("*.ndjson")))
        else:
            ndjson_files.append(src)
    if not ndjson_files:
        raise ValueError("no local QuickDraw NDJSON files found")

    for ndjson in ndjson_files:
        with ndjson.open(encoding="utf-8") as lines:
            for line_no, line in enumerate(lines, start=1):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                    word = entry.get("word") or "doodle"
                    key = normalize_label(word)
                    if limit_per_class is not None and counts[key] >= limit_per_class:
                        continue
                    strokes = _quickdraw_strokes(entry.get("drawing") or [], scale, coordinate_extent)
                except (ValueError, TypeError, IndexError, AttributeError, OverflowError) as exc:
                    raise ValueError(f"{ndjson}:{line_no}: invalid QuickDraw drawing: {exc}") from exc
                if not strokes:
                    continue

                sha = stroke_set_hash(strokes)
                if dedup and (key, sha) in seen:
                    continue
                if dedup:
                    seen.add((key, sha))

                record = {
                    "key": key,
                    "sha256": sha,
                    "strokes_count": len(strokes),
                    "sources": [f"quickdraw:{ndjson.name}"],
                    "language": None,
                    "folder": word,
                    "source": "quickdraw",
                    "license": _QUICKDRAW_LICENSE,
                    "provider": _QUICKDRAW_PROVIDER,
                    "redistributable": False,
                }
                sample = strokes_dir / f"{sha}.json"
                if not sample.exists():
                    sample.write_text(
                        json.dumps({**record, "strokes": strokes}, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                records.append(record)
                counts[key] += 1

    return _finalize(out_dir, records, repairs=existing.get("repairs", []))


def _quickdraw_strokes(drawing, scale: float, coordinate_extent: float | None) -> list[PathPoints]:
    strokes = []
    for stroke in drawing:
        xs, ys = stroke[0], stroke[1]
        points = []
        for x, y in zip(xs, ys, strict=True):
            x, y = float(x), float(y)
            for value in (x, y):
                if not math.isfinite(value) or (
                    coordinate_extent is not None and not 0 <= value <= coordinate_extent
                ):
                    raise ValueError(f"coordinate {value!r} is outside the expected range")
            points.append((x * scale, y * scale))
        if points:
            strokes.append(points)
    if strokes and any(point != strokes[0][0] for stroke in strokes for point in stroke):
        return strokes
    return []


def main(argv: list[str] | None = None) -> int:
    from quincy_studio.authoring.knowledge import CATEGORIES

    parser = argparse.ArgumentParser(description="Prepare local QuincyDraw training data from PMD or QuickDraw.")
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("roots", type=Path, nargs="+")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--repair-pmd", action="store_true", help="save supported repairs as local PMD copies")
    mode.add_argument("--quickdraw", action="store_true", help="merge local simplified QuickDraw NDJSON")
    parser.add_argument("--limit-per-class", type=int, help="cap QuickDraw samples per class")
    args = parser.parse_args(argv)
    if args.limit_per_class is not None and not args.quickdraw:
        parser.error("--limit-per-class requires --quickdraw")
    try:
        if args.quickdraw:
            manifest = ingest_quickdraw(
                args.roots, args.out_dir, coordinate_extent=255, limit_per_class=args.limit_per_class,
            )
        else:
            manifest = build_dataset(args.roots, args.out_dir, repair_pmd=args.repair_pmd)
    except (OSError, ValueError, PmdStructureError) as exc:
        parser.exit(1, f"Could not prepare QuincyDraw dataset: {exc}\n")
    print(f"{manifest.out_dir}: {manifest.count} samples, {len(manifest.classes)} classes, "
          f"{len(manifest.repairs)} repaired PMD files")
    counts = Counter(record["key"] for record in manifest.records)
    print("Studio classes: " + ", ".join(f"{category.key}={counts[category.key]}" for category in CATEGORIES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
