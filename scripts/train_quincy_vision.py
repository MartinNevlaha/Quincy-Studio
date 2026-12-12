"""Train and calibrate QuincyVision from the prepared QuickDraw partitions."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from quincy_studio.ai.vision import VISION_IMAGE_SIZE, VISION_LABELS, VISION_TEMPERATURE, VISION_THRESHOLD

_PLANE_BYTES = 512
_RECORD_BYTES = 1025
_INK_MAX = 12


def load_partition(root: Path, classes: list[str], split: str, limit: int, *, seed: int):
    """Sample recognized records from one partition and pool each 2x2 pixel group."""
    rng = np.random.default_rng(seed)
    images, labels = [], []
    for label, key in enumerate(classes):
        path = root / f"{key}.{split}.bits"
        records = np.memmap(path, dtype=np.uint8, mode="r").reshape(-1, _RECORD_BYTES)
        order = rng.permutation(len(records))
        picked = []
        for offset in range(0, len(order), max(1, limit * 2)):
            candidates = np.sort(order[offset:offset + limit * 2])
            picks = candidates[records[candidates, -1] == 1][:limit - len(picked)]
            picked.extend(picks.tolist())
            if len(picked) == limit:
                break
        if not picked:
            raise ValueError(f"No recognized samples in {path}")
        payload = records[picked]
        low = np.unpackbits(payload[:, :_PLANE_BYTES], axis=1)
        high = np.unpackbits(payload[:, _PLANE_BYTES:-1], axis=1)
        grid = (low + 2 * high).reshape(-1, VISION_IMAGE_SIZE, 2, VISION_IMAGE_SIZE, 2)
        images.append(grid.sum(axis=(2, 4), dtype=np.uint8))
        labels.extend([label] * len(picked))
    return np.concatenate(images), np.asarray(labels, dtype=np.int64)


def _network(classes: int) -> nn.Module:
    layers = []
    widths = (1, 24, 48, 96, 128)
    for channels_in, channels_out in zip(widths[:-1], widths[1:], strict=True):
        layers.extend((
            nn.Conv2d(channels_in, channels_out, 3, padding=1, bias=False),
            nn.BatchNorm2d(channels_out), nn.ReLU(), nn.MaxPool2d(2),
        ))
    layers.extend((nn.Flatten(), nn.Dropout(0.1), nn.Linear(512, classes)))
    return nn.Sequential(*layers)


@torch.no_grad()
def _score(model, images, batch):
    model.eval()
    return torch.cat([model(ink[:, None].float() / _INK_MAX).cpu() for ink in images.split(batch)])


def _calibrate(scores, labels, target_accuracy: float):
    log_temp = torch.zeros((), requires_grad=True)
    optimizer = torch.optim.LBFGS([log_temp], line_search_fn="strong_wolfe", max_iter=25)

    def closure():
        optimizer.zero_grad()
        loss = F.cross_entropy(scores / log_temp.exp(), labels)
        loss.backward()
        return loss

    optimizer.step(closure)
    temperature = float(log_temp.detach().exp())
    confidence, predicted = (scores / temperature).softmax(dim=1).max(dim=1)
    order = confidence.argsort(descending=True)
    counts = torch.arange(1, len(confidence) + 1)
    cumulative = (predicted[order] == labels[order]).cumsum(0) / counts
    distinct = torch.cat((confidence[order][1:] < confidence[order][:-1], torch.tensor([True])))
    eligible = torch.nonzero(distinct & (cumulative >= target_accuracy), as_tuple=True)[0]
    threshold = float(confidence[order[eligible[-1]]]) if len(eligible) else 1.0
    return temperature, threshold


def evaluate_scores(scores, labels, *, temperature: float, threshold: float) -> dict:
    """Measure classification and abstention separately on one labeled set."""
    probabilities = (scores / temperature).softmax(dim=1)
    confidence, predicted = probabilities.max(dim=1)
    correct = predicted == labels
    accepted = confidence >= threshold
    count = len(labels)
    correct_accepted = int((accepted & correct).sum())
    top3 = probabilities.topk(min(3, scores.shape[1]), dim=1).indices
    bin_ids = (confidence * 15).long().clamp(max=14)
    calibration_error = 0.0
    for index in range(15):
        mask = bin_ids == index
        if mask.any():
            gap = (correct[mask].float().mean() - confidence[mask].mean()).abs()
            calibration_error += float(gap) * int(mask.sum()) / count
    return {
        "count": count,
        "correct_top1": int(correct.sum()), "top1": float(correct.float().mean()),
        "top3": float((top3 == labels[:, None]).any(dim=1).float().mean()),
        "accepted": int(accepted.sum()), "correct_accepted": correct_accepted,
        "coverage": float(accepted.float().mean()),
        "accepted_accuracy": correct_accepted / int(accepted.sum()) if accepted.any() else None,
        "mean_uncertainty": float((1 - confidence).mean()),
        "calibration_error_15_bins": calibration_error,
    }


def _export(model, path, classes, temperature, threshold):
    import onnx
    import onnxruntime as ort

    model = model.cpu().eval()
    with TemporaryDirectory(prefix=".quincy-vision-", dir=path.parent) as temp:
        staged = Path(temp) / path.name
        shape = (1, 1, VISION_IMAGE_SIZE, VISION_IMAGE_SIZE)
        example = torch.rand(shape)
        torch.onnx.export(
            model, example, staged, input_names=["ink"], output_names=["logits"],
            opset_version=17, dynamo=False,
        )
        graph = onnx.load(staged)
        onnx.helper.set_model_props(graph, {
            VISION_LABELS: json.dumps(classes),
            VISION_TEMPERATURE: repr(temperature), VISION_THRESHOLD: repr(threshold),
        })
        onnx.checker.check_model(graph)
        onnx.save(graph, staged)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        session = ort.InferenceSession(str(staged), opts, providers=["CPUExecutionProvider"])
        actual, = session.run(["logits"], {"ink": example.numpy()})
        with torch.no_grad():
            np.testing.assert_allclose(actual, model(example).numpy(), rtol=1e-4, atol=1e-4)
        staged.replace(path)


def _train(args):
    device = torch.device(args.device)
    manifest_path = args.packed.parent / "packed-manifest.json"
    manifest = json.loads(manifest_path.read_text())
    classes = manifest["classes"]
    args.output.mkdir(parents=True, exist_ok=True)
    checkpoint = args.output / "best-weights.pt"
    temporary_checkpoint = args.output / ".best-weights.partial"
    torch.manual_seed(args.seed)
    torch.set_num_threads(4)
    if device.type == "cuda":
        torch.backends.cudnn.benchmark = True
        torch.set_float32_matmul_precision("high")
    use_bfloat16 = device.type == "cuda" and torch.cuda.is_bf16_supported()
    partitions = {}
    for index, (split, limit) in enumerate((("train", args.train_per_class),
                                          ("validation", args.eval_per_class), ("test", args.eval_per_class))):
        ink, labels = load_partition(args.packed, classes, split, limit, seed=args.seed + index)
        partitions[split] = torch.from_numpy(ink).to(device), torch.from_numpy(labels)
        print(f"{split}: {len(labels):,} recognized drawings", flush=True)
    train_images, train_labels = partitions["train"]
    train_labels = train_labels.to(device)
    val_images, val_labels = partitions["validation"]
    model = _network(len(classes)).to(device, memory_format=torch.channels_last)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.003)
    batches = (len(train_images) + args.batch - 1) // args.batch
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=0.003, epochs=args.epochs, steps_per_epoch=batches)
    best_loss = float("inf")
    history = []
    for epoch in range(args.epochs):
        model.train()
        for ids in torch.randperm(len(train_images), device=device).split(args.batch):
            inputs = train_images[ids, None].float() / _INK_MAX
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=use_bfloat16):
                loss = F.cross_entropy(model(inputs), train_labels[ids])
            loss.backward()
            optimizer.step()
            schedule.step()
        scores = _score(model, val_images, args.batch)
        loss = float(F.cross_entropy(scores, val_labels))
        accuracy = float((scores.argmax(dim=1) == val_labels).float().mean())
        history.append({"epoch": epoch + 1, "validation_loss": loss, "validation_accuracy": accuracy})
        print(f"epoch {epoch + 1}/{args.epochs}: validation accuracy {accuracy:.1%}, loss {loss:.3f}", flush=True)
        if loss < best_loss:
            best_loss = loss
            torch.save({key: value.detach().cpu() for key, value in model.state_dict().items()}, temporary_checkpoint)
            temporary_checkpoint.replace(checkpoint)

    model.load_state_dict(torch.load(checkpoint, weights_only=True))
    val_scores = _score(model, val_images, args.batch)
    temperature, threshold = _calibrate(val_scores, val_labels, args.target_accuracy)
    test_images, test_labels = partitions["test"]
    test_scores = _score(model, test_images, args.batch)
    destination = args.output / "quincyvision-345.onnx"
    _export(model, destination, classes, temperature, threshold)
    test = evaluate_scores(test_scores, test_labels, temperature=temperature, threshold=threshold)
    report = {
        "source": manifest["source"], "license": manifest["license"], "recognized_examples_only": True,
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "class_count": len(classes), "seed": args.seed, "device": str(device),
        "partition_sizes": {split: len(labels) for split, (_, labels) in partitions.items()},
        "temperature": temperature, "confidence_threshold": threshold,
        "validation_target_accuracy": args.target_accuracy, "history": history,
        "validation": evaluate_scores(val_scores, val_labels, temperature=temperature, threshold=threshold),
        "test": test,
        "test_by_class": {
            key: evaluate_scores(test_scores[test_labels == i], test_labels[test_labels == i],
                                 temperature=temperature, threshold=threshold)
            for i, key in enumerate(classes)
        },
        "onnx_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
    }
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(test, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packed", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--train-per-class", type=int, default=2048)
    parser.add_argument("--eval-per-class", type=int, default=128)
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--batch", type=int, default=384)
    parser.add_argument("--seed", type=int, default=717)
    parser.add_argument("--target-accuracy", type=float, default=0.90)
    args = parser.parse_args()
    if min(args.train_per_class, args.eval_per_class, args.epochs, args.batch) < 1:
        parser.error("Sample counts, batch size and epoch count must be positive")
    if not 0 < args.target_accuracy <= 1:
        parser.error("Target accuracy must be between zero and one")
    _train(args)


if __name__ == "__main__":
    main()
