"""Train QuincyDraw locally from a prepared dataset and export an ONNX model."""
from __future__ import annotations

import argparse
import json
import math
import random
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Callable, Sequence

from .draw_model import _import_torch, _sequence_loss, _train_step, build_sketchrnn, export_onnx
from .stroke_sequence import CLASS_ORDER_METADATA, PEN_DOWN, PEN_UP, STOP

if TYPE_CHECKING:
    import numpy as np

_DEFAULT_FINE_TUNE_SOURCES = ("quickdraw", "quincy-pmd")


@dataclass(frozen=True, slots=True)
class TrainingReport:
    path: Path
    classes: tuple[str, ...]
    loss: tuple[float, ...]
    fine_tune_loss: tuple[float, ...] = ()
    validation_loss: tuple[float, ...] = ()
    test_loss: float | None = None
    selected_epoch: tuple[str, int] | None = None


@dataclass(frozen=True, slots=True)
class _Sample:
    path: Path
    label: int
    source: str | None
    split: str


def normalize_strokes(cm_strokes: Sequence[Sequence[tuple[float, float]]]) -> list[np.ndarray]:
    """Translate the first point to zero and scale the largest extent to one.

    Each row moves by (dx, dy) before its pen event. A stroke's last row
    lifts the pen, so the first move in the next stroke leaves no connecting
    line. The final zero-motion STOP row ends the drawing.
    """
    import numpy as np

    paths = [np.asarray(stroke, dtype=np.float64) for stroke in cm_strokes if len(stroke)]
    if not paths or any(path.ndim != 2 or path.shape[1] != 2 for path in paths):
        raise ValueError("drawing must contain non-empty paths of (x, y) points")
    points = np.concatenate(paths)
    if not np.isfinite(points).all():
        raise ValueError("drawing contains non-finite coordinates")
    extent = float(np.ptp(points, axis=0).max())
    if not math.isfinite(extent) or extent <= 0:
        raise ValueError("drawing must have a finite, nonzero extent")

    deltas = np.diff(points, axis=0, prepend=points[:1]) / extent
    sequence = np.full((len(points), 3), PEN_DOWN, dtype=np.float32)
    sequence[:, :2] = deltas
    ends = np.cumsum([len(path) for path in paths])
    sequence[ends - 1, 2] = PEN_UP
    return [*np.split(sequence, ends[:-1]), np.array([[0, 0, STOP]], dtype=np.float32)]


def _fit_sequence(strokes, seq_len: int):
    """Fit the graph's step budget with even subsampling and pen lifts."""
    import numpy as np

    moves = np.concatenate(strokes[:-1])
    budget = seq_len - 1
    if len(moves) > budget:
        # Reserve endpoints, then apportion spare points by stroke length.
        ends = np.cumsum([len(stroke) for stroke in strokes[:-1]])
        segments = list(zip(np.r_[0, ends[:-1]], ends, strict=True))
        if sum(min(2, end - start) for start, end in segments) > budget:
            retained = np.linspace(0, len(segments) - 1, budget // 2, dtype=int)
            segments = [segments[index] for index in retained]
        base = [min(2, end - start) for start, end in segments]
        spare = budget - sum(base)
        capacity = [end - start - keep for (start, end), keep in zip(segments, base, strict=True)]
        room = sum(capacity)
        if room:
            distribution = np.cumsum([0, *capacity]) * min(spare, room) // room
            base = [keep + int(extra) for keep, extra in zip(base, np.diff(distribution), strict=True)]
        points = moves[:, :2].cumsum(axis=0, dtype=np.float64)
        indices = np.concatenate([
            np.linspace(start, end - 1, keep, dtype=int)
            for (start, end), keep in zip(segments, base, strict=True)
        ])
        sampled = points[indices]
        moves = np.full((len(indices), 3), PEN_DOWN, dtype=np.float32)
        moves[:, :2] = np.diff(sampled, axis=0, prepend=sampled[:1])
        moves[np.cumsum(base) - 1, 2] = PEN_UP
    return np.concatenate([moves, strokes[-1]])


def _read_document(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return data


def _read_index(path: Path, class_keys: Sequence[str] | None = None) -> tuple[tuple[str, ...], list[_Sample]]:
    data = _read_document(path)
    classes = data.get("classes")
    if (
        not isinstance(classes, list) or not classes
        or any(not isinstance(key, str) or not key for key in classes)
        or len(set(classes)) != len(classes)
    ):
        raise ValueError(f"{path}: expected a non-empty, unique class list")
    catalog_keys = set(classes)
    if class_keys is not None:
        missing = set(class_keys) - catalog_keys
        if missing:
            raise ValueError(f"{path}: selected classes missing from dataset: {', '.join(sorted(missing))}")
        keys = set(class_keys)
        classes = [key for key in classes if key in keys]
        if not classes:
            raise ValueError(f"{path}: select at least one class")
    class_map = {key: index for index, key in enumerate(classes)}
    records = data.get("records")
    if not isinstance(records, list) or not records:
        raise ValueError(f"{path}: expected non-empty dataset records")
    samples = []
    seen_classes = set()
    assignments: dict[str, str] = {}
    for index, record in enumerate(records):
        key = record.get("key") if isinstance(record, dict) else None
        digest = record.get("sha256") if isinstance(record, dict) else None
        if not isinstance(key, str) or key not in catalog_keys:
            raise ValueError(f"{path}: invalid class in record {index}: {key!r}")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError(f"{path}: invalid sha256 in record {index}: {digest!r}")
        split = record.get("split", "train")
        if split not in ("train", "validation", "test"):
            raise ValueError(f"{path}: invalid split in record {index}: {split!r}")
        prior_split = assignments.setdefault(digest, split)
        if split != prior_split:
            raise ValueError(f"{path}: {digest} appears in both {prior_split} and {split}")
        if key not in class_map:
            continue
        samples.append(_Sample(
            path.parent / "strokes" / f"{digest}.json", class_map[key], record.get("source"), split,
        ))
        if split == "train":
            seen_classes.add(key)
    if seen_classes != class_map.keys():
        raise ValueError(f"{path}: classes without training records: {sorted(class_map.keys() - seen_classes)}")
    return tuple(classes), samples


def _split_sources(
    samples: list[_Sample], classes: tuple[str, ...], sources: tuple[str, str],
) -> tuple[dict[int, list[_Sample]], list[_Sample]]:
    base_source, feedback_source = sources
    base: dict[int, list[_Sample]] = defaultdict(list)
    feedback = []
    for sample in samples:
        if sample.source == base_source:
            base[sample.label].append(sample)
        elif sample.source == feedback_source:
            feedback.append(sample)
        else:
            raise ValueError(f"{sample.path}: staged training needs {base_source!r} or {feedback_source!r}, got {sample.source!r}")
    missing = [key for label, key in enumerate(classes) if label not in base]
    base_name, feedback_name = ("QuickDraw", "PMD") if sources == _DEFAULT_FINE_TUNE_SOURCES else sources
    if missing:
        preview = ", ".join(missing[:8])
        raise ValueError(f"{base_name} samples missing for {len(missing)} selected class(es): {preview}")
    if not feedback:
        raise ValueError(f"fine-tuning needs at least one {feedback_name} drawing in the selected classes")
    return base, feedback


def train_on_dataset(
    index_path_or_dir: str | Path,
    out: str | Path,
    *,
    epochs: int = 20,
    hidden: int = 64,
    seq_len: int = 64,
    batch_size: int = 32,
    lr: float = 1e-3,
    device: str = "cpu",
    seed: int = 0,
    class_keys: Sequence[str] | None = None,
    fine_tune_epochs: int = 0,
    fine_tune_sources: tuple[str, str] = _DEFAULT_FINE_TUNE_SOURCES,
    on_epoch: Callable[[str, int, int, float, float | None], None] | None = None,
) -> TrainingReport:
    """Train selected classes in index order and atomically publish a class-tagged ONNX.

    With fine-tuning enabled, ``epochs`` pretrains on the base source. Each
    fine-tuning epoch uses feedback samples with bounded base replay. By default
    the sources are QuickDraw and PMD. A validation split selects the exported
    epoch. The test split is evaluated once on that model.
    """
    if min(epochs, hidden, batch_size) < 1 or seq_len < 3 or not math.isfinite(lr) or lr <= 0:
        raise ValueError("epochs, hidden, batch size and learning rate must be positive, with seq_len >= 3")
    if fine_tune_epochs < 0:
        raise ValueError("fine_tune_epochs must be non-negative")
    path, out = Path(index_path_or_dir), Path(out)
    classes, samples = _read_index(path / "index.json" if path.is_dir() else path, class_keys)
    training = [sample for sample in samples if sample.split == "train"]
    validation = [sample for sample in samples if sample.split == "validation"]
    test = [sample for sample in samples if sample.split == "test"]
    if fine_tune_epochs:
        if len(fine_tune_sources) != 2 or not all(fine_tune_sources) or len(set(fine_tune_sources)) != 2:
            raise ValueError("fine_tune_sources must name two distinct sources")
        base, feedback = _split_sources(training, classes, fine_tune_sources)
        pretrain = [sample for group in base.values() for sample in group]
    else:
        pretrain = training

    torch, _ = _import_torch()
    import onnx

    device = torch.device(device)
    torch.manual_seed(seed)

    def collate(records):
        sequences, labels = [], []
        for record in records:
            sample = _read_document(record.path)
            try:
                strokes = normalize_strokes(sample["strokes"])
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"{record.path}: invalid strokes: {exc}") from exc
            sequences.append(torch.from_numpy(_fit_sequence(strokes, seq_len)))
            labels.append(record.label)
        return (
            torch.nn.utils.rnn.pad_sequence(sequences, batch_first=True),
            torch.tensor(labels, dtype=torch.long),
            torch.tensor([len(sequence) for sequence in sequences], dtype=torch.long),
        )

    shuffle = torch.Generator().manual_seed(seed)
    model = build_sketchrnn(len(classes), hidden=hidden, condition_on_moves=True).to(device)
    model.seq_len = seq_len
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    def run_epoch(epoch_samples: list[_Sample], *, update: bool) -> float:
        loader = torch.utils.data.DataLoader(
            epoch_samples, batch_size=batch_size, shuffle=update, collate_fn=collate,
            generator=shuffle if update else None,
        )
        model.train(update)
        total_loss = 0.0
        with torch.set_grad_enabled(update):
            for sequences, labels, lengths in loader:
                sequences, labels, lengths = sequences.to(device), labels.to(device), lengths.to(device)
                if update:
                    loss = _train_step(model, torch, optimizer, sequences, labels, lengths=lengths)
                else:
                    loss = _sequence_loss(model, torch, sequences, labels, lengths=lengths).item()
                total_loss += loss * len(labels)
        return total_loss / len(epoch_samples)

    validation_history = []
    best_loss = math.inf
    best_state = selected_epoch = None

    def fit_epoch(phase: str, epoch: int, total: int, epoch_samples: list[_Sample]) -> float:
        nonlocal best_loss, best_state, selected_epoch
        loss = run_epoch(epoch_samples, update=True)
        val_loss = None
        if validation:
            val_loss = run_epoch(validation, update=False)
            validation_history.append(val_loss)
            if val_loss < best_loss:
                best_loss = val_loss
                best_state = {key: value.detach().to("cpu", copy=True) for key, value in model.state_dict().items()}
                selected_epoch = (phase, epoch)
        if on_epoch is not None:
            on_epoch(phase, epoch, total, loss, val_loss)
        return loss

    phase = "pretrain" if fine_tune_epochs else "train"
    history = tuple(fit_epoch(phase, epoch, epochs, pretrain) for epoch in range(1, epochs + 1))
    fine_history = []
    if fine_tune_epochs:
        if best_state is not None:
            model.load_state_dict(best_state)
        optimizer = torch.optim.Adam(model.parameters(), lr=lr * 0.25)
        per_class = Counter(sample.label for sample in feedback)
        rng = random.Random(seed)
        for epoch in range(1, fine_tune_epochs + 1):
            replay = [
                sample
                for label, group in base.items()
                for sample in rng.sample(group, min(len(group), max(1, per_class[label])))
            ]
            fine_history.append(fit_epoch("fine-tune", epoch, fine_tune_epochs, [*feedback, *replay]))

    if best_state is not None:
        model.load_state_dict(best_state)
    test_loss = run_epoch(test, update=False) if test else None

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".quincydraw-", dir=out.parent) as temp:
        staged = export_onnx(model.cpu(), Path(temp) / out.name)
        graph = onnx.load(staged)
        metadata = graph.metadata_props.add()
        metadata.key = CLASS_ORDER_METADATA
        metadata.value = json.dumps(classes, ensure_ascii=False)
        onnx.checker.check_model(graph)
        onnx.save(graph, staged)
        staged.replace(out)
    return TrainingReport(
        out, classes, history, tuple(fine_history), tuple(validation_history), test_loss, selected_epoch,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="dataset directory or path to index.json")
    parser.add_argument("out", type=Path, help="output ONNX model path")
    parser.add_argument("--device", default="cpu", help="torch device, e.g. cpu or cuda:0")
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--hidden", type=int, default=64)
    parser.add_argument("--seq-len", type=int, default=64)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--class", dest="class_keys", action="append", help="train this exact class key; repeat as needed")
    parser.add_argument("--fine-tune-epochs", type=int, default=0, help="pretrain on QuickDraw, then fine-tune on PMD")
    args = parser.parse_args(argv)

    def progress(phase: str, epoch: int, total: int, loss: float, validation: float | None) -> None:
        metric = f" | validation {validation:.4f}" if validation is not None else ""
        print(f"{phase} {epoch}/{total} | loss {loss:.4f}{metric}", flush=True)

    try:
        report = train_on_dataset(
            args.dataset, args.out, device=args.device, epochs=args.epochs,
            hidden=args.hidden, seq_len=args.seq_len, batch_size=args.batch_size,
            lr=args.lr, seed=args.seed, class_keys=args.class_keys, fine_tune_epochs=args.fine_tune_epochs,
            on_epoch=progress,
        )
    except (ValueError, FloatingPointError, RuntimeError, OSError, ImportError) as exc:
        parser.exit(1, f"QuincyDraw training failed: {exc}\n")
    print(f"{report.path} | {len(report.classes)} classes | loss {report.loss[0]:.4f} → {report.loss[-1]:.4f}")
    if report.fine_tune_loss:
        print(f"Fine-tune loss {report.fine_tune_loss[0]:.4f} → {report.fine_tune_loss[-1]:.4f}")
    if report.selected_epoch:
        print(f"Selected {report.selected_epoch[0]} epoch {report.selected_epoch[1]}")
    if report.test_loss is not None:
        print(f"Test loss {report.test_loss:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
