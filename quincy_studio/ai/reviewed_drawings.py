"""Local human review receipts and reproducible QuincyDraw dataset snapshots."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from quincy_studio.authoring.quincydraw import PathPoints
from quincy_studio.authoring.validation import validate_drawing

from .dataset import stroke_set_hash

BASE_SOURCE = "reviewed-base"
FEEDBACK_SOURCE = "reviewed-feedback"
TRAINING_LICENSES = ("CC0-1.0", "CC-BY-4.0", "Apache-2.0", "MIT")
_ORIGINS = {"synthetic", "adult-authored", "generated", "licensed-public"}
_REVIEW_FIELDS = {
    "id", "class_key", "decision", "phase", "split", "origin", "source_ref",
    "license", "reviewed", "contains_personal_data",
}


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: invalid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return value


def _tag(value: str, name: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", value) or value.endswith("."):
        raise ValueError(f"invalid {name}: expected an alphanumeric ID with dots, underscores or hyphens")
    return value


def _contains(value, options) -> bool:
    return isinstance(value, str) and value in options


def _review_strokes(value) -> list[PathPoints]:
    if not isinstance(value, list) or not value:
        raise ValueError("a reviewed drawing must contain cm stroke polylines")
    strokes = []
    for path in value:
        if not isinstance(path, (list, tuple)) or not path:
            raise ValueError("reviewed drawing paths must contain cm coordinate pairs")
        stroke = []
        for point in path:
            if not isinstance(point, (list, tuple)) or len(point) != 2 or not all(
                type(coordinate) in (int, float) and 0 <= coordinate <= 30 and math.isfinite(coordinate)
                for coordinate in point
            ):
                raise ValueError("reviewed drawing points need two finite cm coordinates in the 0–30 cm canvas")
            stroke.append(tuple(map(float, point)))
        strokes.append(stroke)
    if not any(len(set(stroke)) > 1 for stroke in strokes):
        raise ValueError("a reviewed drawing must contain a line with nonzero length")
    issues = validate_drawing(strokes)
    if issues:
        raise ValueError(f"reviewed drawing failed the drawing gate: {issues[0].message}")
    return strokes


def _checked_review(value: Mapping) -> dict:
    if not isinstance(value, Mapping) or set(value) - {"strokes"} != _REVIEW_FIELDS:
        raise ValueError("provide only the supported review fields and cm stroke vectors")
    receipt = {field: value[field] for field in _REVIEW_FIELDS}
    _tag(receipt["id"], "review ID")
    key = receipt["class_key"]
    if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_]{0,63}", key):
        raise ValueError("class_key must be a QuincyDraw class ID")
    if receipt["reviewed"] is not True or receipt["contains_personal_data"] is not False:
        raise ValueError("review must explicitly confirm human review and absence of personal data")
    if not _contains(receipt["origin"], _ORIGINS) or not _contains(receipt["license"], TRAINING_LICENSES):
        raise ValueError("review requires an eligible non-child origin and a supported training license")
    ref = receipt["source_ref"]
    if not isinstance(ref, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,159}", ref):
        raise ValueError("source_ref must be a provenance identifier without personal information")
    if not _contains(receipt["decision"], {"approved", "corrected", "rejected"}):
        raise ValueError("decision must be approved, corrected or rejected")
    if not _contains(receipt["phase"], {"base", "feedback"}) or not _contains(
        receipt["split"], {"train", "validation", "test"},
    ):
        raise ValueError("review must name an explicit phase and data split")
    if receipt["decision"] == "corrected" and receipt["phase"] != "feedback":
        raise ValueError("a corrected example belongs to the feedback phase")
    if receipt["decision"] != "rejected":
        receipt["strokes"] = _review_strokes(value.get("strokes"))
    return receipt


def record_review(review_dir: Path, review: Mapping) -> Path:
    """Record one intentional review. Rejected receipts retain no stroke data."""
    receipt = _checked_review(review)
    review_dir = Path(review_dir)
    review_dir.mkdir(parents=True, exist_ok=True)
    destination = review_dir / f"{receipt['id']}.json"
    with TemporaryDirectory(prefix=".review-", dir=review_dir) as temporary:
        staged = Path(temporary) / "review.json"
        staged.write_bytes(_json_bytes(receipt))
        os.link(staged, destination)
    return destination


def _snapshot_documents(receipts: Sequence[Mapping]) -> dict[str, bytes]:
    reviews = sorted((_checked_review(receipt) for receipt in receipts), key=lambda row: row["id"])
    if len({row["id"] for row in reviews}) != len(reviews):
        raise ValueError("duplicate review IDs in dataset")
    documents = {"reviews.json": _json_bytes({"version": 1, "reviews": reviews})}
    records = []
    for receipt in reviews:
        if receipt["decision"] == "rejected":
            continue
        strokes = receipt["strokes"]
        digest = stroke_set_hash(strokes)
        name = f"strokes/{digest}.json"
        if name in documents:
            raise ValueError(f"duplicate drawing in review {receipt['id']!r}")
        record = {
            "key": receipt["class_key"], "sha256": digest, "strokes_count": len(strokes),
            "split": receipt["split"], "review_id": receipt["id"], "origin": receipt["origin"],
            "source": BASE_SOURCE if receipt["phase"] == "base" else FEEDBACK_SOURCE,
            "source_ref": receipt["source_ref"], "license": receipt["license"],
            "redistributable": False,
        }
        documents[name] = _json_bytes({**record, "strokes": strokes})
        records.append(record)
    if not records:
        raise ValueError("dataset needs at least one approved or corrected drawing")
    documents["index.json"] = _json_bytes({
        "format": "quincy-draw-dataset", "version": 1, "reference_only": True,
        "count": len(records), "classes": sorted({row["key"] for row in records}), "records": records,
    })
    return documents


def _write_snapshot(destination: Path, documents: dict[str, bytes]) -> None:
    if destination.exists():
        raise FileExistsError(f"dataset snapshot already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".dataset-", dir=destination.parent) as temporary:
        staged = Path(temporary)
        (staged / "strokes").mkdir()
        for name, content in documents.items():
            (staged / name).write_bytes(content)
        staged.rename(destination)


def prepare_dataset(review_dir: Path, destination: Path) -> Path:
    """Freeze records and a dataset compatible with the existing stroke trainer."""
    documents = _snapshot_documents([_read_json(path) for path in Path(review_dir).glob("*.json")])
    destination = Path(destination)
    _write_snapshot(destination, documents)
    return destination


def _verify_dataset(source: Path, *, copy_to: Path | None = None) -> str:
    """Check that the training inputs match the recorded reviews."""
    try:
        receipts = _read_json(source / "reviews.json").get("reviews")
        if not isinstance(receipts, list):
            raise ValueError("expected a list of review records")
        documents = _snapshot_documents(receipts)
    except (OSError, ValueError) as exc:
        raise ValueError(f"dataset integrity failure: {source}: {exc}") from exc
    for name, data in documents.items():
        path = source / name
        if not path.is_file() or path.read_bytes() != data:
            raise ValueError(f"dataset integrity failure: {path}")
    if copy_to is not None:
        _write_snapshot(copy_to, documents)
    return hashlib.sha256(documents["reviews.json"]).hexdigest()
