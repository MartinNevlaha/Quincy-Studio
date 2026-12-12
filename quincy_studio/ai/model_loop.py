"""Review drawings, test a local QuincyDraw candidate, and activate it explicitly."""

from __future__ import annotations

import argparse
import errno
import hashlib
import math
import os
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from quincy_studio.authoring.knowledge import Category
from quincy_studio.authoring.projects import NoDrawableVariantError, _best_variant

from .onnx_drawing import load_drawing_model
from .raster_drawing import NoRecognizableDrawingError
from .reviewed_drawings import (
    BASE_SOURCE,
    FEEDBACK_SOURCE,
    _json_bytes,
    _read_json,
    _tag,
    _verify_dataset,
    prepare_dataset,
    record_review,
)
from .train import train_on_dataset
from .vision import OnnxDrawingClassifier

_SEEDS = (1, 13, 37, 89)
_VARIANTS = 4
_FILES = ("drawing.onnx", "baseline.onnx", "vision.onnx", "validation.json")


@dataclass(frozen=True, slots=True)
class Candidate:
    path: Path
    report_path: Path
    passed: bool


def _digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _copy_model(source: Path, destination: Path) -> None:
    import onnx

    shutil.copyfile(source, destination)
    # Checking bytes ensures the copied artifact works without external weights.
    try:
        onnx.checker.check_model(destination.read_bytes())
    except onnx.checker.ValidationError as exc:
        raise ValueError(f"expected a self-contained ONNX model at {source}: {exc}") from exc


def _score(path: Path, classes: list[str], vision: OnnxDrawingClassifier) -> dict:
    model = load_drawing_model(path)
    if model.class_map.keys() != set(classes):
        raise ValueError(f"{path.name} must cover the same classes as the reviewed dataset")
    scores = {}
    for key in classes:
        category = Category(key, key, (), "", "", "", "")
        gates, recognized = [], []
        for seed in _SEEDS:
            try:
                _, drawing = _best_variant(model, category, variants=_VARIANTS, seed=seed)
            except (NoDrawableVariantError, NoRecognizableDrawingError):
                continue
            gates.append(seed)
            if vision.check_ai_drawing(drawing, key):
                recognized.append(seed)
        scores[key] = {
            "gate": len(gates), "vision": len(recognized), "gate_seeds": gates, "vision_seeds": recognized,
        }
    return scores


def _compare(directory: Path, classes: list[str]) -> dict:
    vision = OnnxDrawingClassifier(directory / "vision.onnx")
    if not set(classes).issubset(vision.class_keys):
        raise ValueError("QuincyVision must cover every class in the candidate")
    baseline = _score(directory / "baseline.onnx", classes, vision)
    candidate = _score(directory / "drawing.onnx", classes, vision)
    issues = []
    for key in classes:
        if candidate[key]["gate"] < len(_SEEDS):
            issues.append(f"{key}: drawing gate failed for at least one seed")
        if candidate[key]["vision"] < max(1, baseline[key]["vision"]):
            issues.append(f"{key}: candidate needs a QuincyVision match and must meet the baseline score")
    return {"seeds": _SEEDS, "variants": _VARIANTS, "baseline": baseline, "candidate": candidate, "issues": issues}


def train_candidate(
    registry: Path, version: str, dataset: Path, baseline: Path, vision: Path, *,
    epochs: int = 20, fine_tune_epochs: int = 5, hidden: int = 64, seq_len: int = 64,
    batch_size: int = 32, lr: float = 1e-3, seed: int = 0,
) -> Candidate:
    """Train a version from a reviewed snapshot and score both ONNX models offline."""
    if fine_tune_epochs < 1:
        raise ValueError("a candidate needs at least one fine-tuning epoch")
    version = _tag(version, "model version")
    versions = Path(registry) / "versions"
    destination = versions / version
    if destination.exists():
        raise FileExistsError(f"model version already exists: {destination}")
    versions.mkdir(parents=True, exist_ok=True)
    config = {
        "epochs": epochs, "fine_tune_epochs": fine_tune_epochs, "hidden": hidden, "seq_len": seq_len,
        "batch_size": batch_size, "lr": lr, "seed": seed, "device": "cpu",
    }
    with TemporaryDirectory(prefix=".candidate-", dir=versions) as temporary:
        directory = Path(temporary)
        snapshot = directory / "dataset"
        dataset_digest = _verify_dataset(Path(dataset), copy_to=snapshot)
        index = _read_json(snapshot / "index.json")
        splits = {row["split"] for row in index["records"]}
        if not {"validation", "test"} <= splits:
            raise ValueError("candidate training needs distinct validation and test drawings")
        _copy_model(Path(baseline), directory / "baseline.onnx")
        _copy_model(Path(vision), directory / "vision.onnx")
        result = train_on_dataset(
            snapshot, directory / "drawing.onnx", **config, fine_tune_sources=(BASE_SOURCE, FEEDBACK_SOURCE),
        )
        losses = (*result.loss, *result.fine_tune_loss, *result.validation_loss, result.test_loss)
        if any(loss is None or not math.isfinite(loss) for loss in losses):
            raise ValueError(f"model {version} produced a missing or non-finite loss")
        comparison = _compare(directory, index["classes"])
        training_issues = []
        if not result.selected_epoch or result.selected_epoch[0] != "fine-tune":
            training_issues.append("held-out validation selected an epoch before fine-tuning")
        passed = not (comparison["issues"] or training_issues)
        (directory / "validation.json").write_bytes(_json_bytes({
            "passed": passed,
            "training": {
                "config": config, "loss": result.loss, "fine_tune_loss": result.fine_tune_loss,
                "validation_loss": result.validation_loss, "test_loss": result.test_loss,
                "selected_epoch": result.selected_epoch, "issues": training_issues,
            },
            "comparison": comparison,
        }))
        manifest = {
            "format": 1, "version": version, "dataset_sha256": dataset_digest,
            "artifacts": {name: _digest(directory / name) for name in _FILES},
        }
        (directory / "manifest.json").write_bytes(_json_bytes(manifest))
        directory.rename(destination)
    return Candidate(destination / "drawing.onnx", destination / "validation.json", passed)


def _manifest(directory: Path) -> dict:
    manifest = _read_json(directory / "manifest.json")
    if (
        manifest.get("format") != 1 or manifest.get("version") != directory.name
        or not isinstance(manifest.get("artifacts"), dict) or set(manifest["artifacts"]) != set(_FILES)
    ):
        raise ValueError(f"invalid model manifest: {directory}")
    return manifest


def _verify(path: Path, digest: str) -> Path:
    if not path.is_file() or _digest(path) != digest:
        raise ValueError(f"model integrity failure: {path}")
    return path


def _state(registry: Path) -> list[dict]:
    path = registry / "active.json"
    if not path.exists():
        return []
    state = _read_json(path)
    entries = state.get("history")
    if state.get("format") != 1 or not isinstance(entries, list) or not entries:
        raise ValueError(f"invalid QuincyDraw activation history: {path}")
    return entries


def _active_file(registry: Path, entry: dict) -> Path:
    if not isinstance(entry, dict) or entry.get("file") not in _FILES[:2]:
        raise ValueError("invalid QuincyDraw activation history entry")
    directory = registry / "versions" / _tag(entry.get("version"), "stored model version")
    _verify(directory / "manifest.json", entry.get("manifest_sha256"))
    return _verify(directory / entry["file"], _manifest(directory)["artifacts"][entry["file"]])


def active_model_path(registry: Path) -> Path | None:
    """Resolve the checked ONNX path for callers which opt into this local registry."""
    registry = Path(registry)
    history = _state(registry)
    return _active_file(registry, history[-1]) if history else None


@contextmanager
def _locked_registry(registry: Path):
    # Keep one stable file so every writer locks the same object. The OS
    # releases the lock when the handle closes, including after process exit.
    path = registry / ".activation.lock"
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in {errno.EACCES, errno.EAGAIN}:
                raise
            raise ValueError(f"model registry is locked by another activation operation: {path}") from exc
        yield


def _publish_state(registry: Path, history: list[dict]) -> None:
    with TemporaryDirectory(prefix=".activation-", dir=registry) as temporary:
        path = Path(temporary) / "active.json"
        path.write_bytes(_json_bytes({"format": 1, "history": history}))
        path.replace(registry / path.name)


def promote(registry: Path, version: str) -> Path:
    """Explicitly activate a passing version measured against the current baseline."""
    registry = Path(registry)
    version = _tag(version, "model version")
    directory = registry / "versions" / version
    with _locked_registry(registry):
        manifest = _manifest(directory)
        artifact_digests = manifest["artifacts"]
        for name, digest in artifact_digests.items():
            _verify(directory / name, digest)
        if _read_json(directory / "validation.json").get("passed") is not True:
            raise ValueError(f"model {version} did not pass validation")
        if _verify_dataset(directory / "dataset") != manifest.get("dataset_sha256"):
            raise ValueError(f"dataset integrity failure: {directory / 'dataset'}")
        history = _state(registry)
        if history and _digest(_active_file(registry, history[-1])) != artifact_digests["baseline.onnx"]:
            raise ValueError(f"model {version} was tested against a different active baseline")
        manifest_digest = _digest(directory / "manifest.json")
        if not history:
            history.append({"version": version, "file": "baseline.onnx", "manifest_sha256": manifest_digest})
        history.append({"version": version, "file": "drawing.onnx", "manifest_sha256": manifest_digest})
        _publish_state(registry, history)
    return directory / "drawing.onnx"


def rollback(registry: Path) -> Path:
    """Restore the previous checked model in the activation history."""
    registry = Path(registry)
    with _locked_registry(registry):
        history = _state(registry)
        if len(history) < 2:
            raise ValueError("no previous QuincyDraw model to restore")
        target = _active_file(registry, history[-2])
        _publish_state(registry, history[:-1])
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    record = commands.add_parser("record", help="write one human-reviewed JSON receipt")
    record.add_argument("review_dir", type=Path)
    record.add_argument("receipt", type=Path)
    prepare = commands.add_parser("prepare", help="freeze a versioned trainer-compatible dataset")
    prepare.add_argument("review_dir", type=Path)
    prepare.add_argument("dataset", type=Path)
    candidate = commands.add_parser("candidate", help="train and benchmark a candidate on CPU")
    candidate.add_argument("registry", type=Path)
    candidate.add_argument("version")
    candidate.add_argument("dataset", type=Path)
    candidate.add_argument("--baseline", type=Path, required=True)
    candidate.add_argument("--vision", type=Path, required=True)
    candidate.add_argument("--lr", type=float, default=1e-3)
    for option, default in (
        ("epochs", 20), ("fine-tune-epochs", 5), ("hidden", 64), ("seq-len", 64), ("batch-size", 32), ("seed", 0),
    ):
        candidate.add_argument(f"--{option}", type=int, default=default)
    for name in ("promote", "rollback", "active"):
        command = commands.add_parser(name)
        command.add_argument("registry", type=Path)
        if name == "promote":
            command.add_argument("version")
    args = parser.parse_args(argv)
    try:
        if args.action == "record":
            path = record_review(args.review_dir, _read_json(args.receipt))
        elif args.action == "prepare":
            path = prepare_dataset(args.review_dir, args.dataset)
        elif args.action == "candidate":
            result = train_candidate(
                args.registry, args.version, args.dataset, args.baseline, args.vision,
                epochs=args.epochs, fine_tune_epochs=args.fine_tune_epochs,
                hidden=args.hidden, seq_len=args.seq_len, batch_size=args.batch_size, lr=args.lr, seed=args.seed,
            )
            print(result.report_path.resolve())
            return 0 if result.passed else 1
        elif args.action == "promote":
            path = promote(args.registry, args.version)
        elif args.action == "rollback":
            path = rollback(args.registry)
        else:
            path = active_model_path(args.registry)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    if path is None:
        return 1
    print(path.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
