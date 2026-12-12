"""QuincyVision: recognize/verify line drawings with an explicit uncertainty.

QuincyVision classifies a cm-space stroke set into a known object class and
reports a calibrated **uncertainty**. It is used to *check AI-drawn correctness*
(did the model actually draw the class it was asked for?) -- it is **not** a
grader for a child's free drawing, which is always accepted (the "never
penalizes a child" contract, documented below).

The production adapter runs a calibrated raster classifier through ONNX on
CPU. The small synthetic MLP remains available for development. Both runtimes
are imported only when called.

Contract:
- A drawing is classified only when it is non-degenerate and the model is
  confident enough; otherwise ``Recognition.reject`` is True and ``label`` is
  None. The classifier never forces a confident wrong label.
- ``check_ai_drawing`` uses ``recognize`` to verify an AI drawing matches its
  intended class. A child's free drawing is never passed through a fail path.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from quincy_studio.authoring.quincydraw import PathPoints

_FEATURE_DIM = 10
_COORD_SCALE = 10.0
_DEFAULT_THRESHOLD = 0.6
VISION_IMAGE_SIZE = 32
_VISION_RASTER_SIZE = 64
VISION_LABELS = "quincy_vision_labels"
VISION_THRESHOLD = "quincy_vision_threshold"
VISION_TEMPERATURE = "quincy_vision_temperature"


@dataclass(frozen=True, slots=True)
class Recognition:
    """A single classification result with an explicit uncertainty."""

    label: str | None
    confidence: float
    uncertainty: float
    reject: bool


def rasterize_strokes(strokes: list[PathPoints], *, image_size: int = VISION_IMAGE_SIZE):
    """Normalize position and scale and render ink with the training geometry."""
    import cv2
    import numpy as np

    points = np.asarray([point for stroke in strokes for point in stroke], dtype=np.float64)
    if len(points) < 2 or not np.isfinite(points).all():
        return None
    low, high = points.min(axis=0), points.max(axis=0)
    width = float(max(high - low))
    if not math.isfinite(width) or width <= 1e-9:
        return None
    center = low + (high - low) / 2
    paths = [(np.asarray(stroke) - center) * (52 / width) + 31.5 for stroke in strokes if len(stroke)]

    def render(scale):
        size = _VISION_RASTER_SIZE * scale
        canvas = np.zeros((size, size), dtype=np.uint8)
        lines = []
        for path in paths:
            # Align pixel centers when drawing on the larger canvas.
            coords = path if scale == 1 else (path + 0.5) * scale - 0.5
            line = np.rint(coords * 16).astype(np.int32)
            if len(line) == 1:
                cv2.circle(canvas, tuple(line[0]), 14 * scale, 255, -1, cv2.LINE_AA, 4)
            else:
                lines.append(line)
        if lines:
            cv2.polylines(canvas, lines, False, 255, 2 * scale, cv2.LINE_AA, 4)
        if scale > 1:
            canvas = cv2.resize(canvas, (_VISION_RASTER_SIZE, _VISION_RASTER_SIZE),
                                interpolation=cv2.INTER_AREA)
        return ((canvas.astype(np.uint16) + 42) // 85).astype(np.float32) / 3

    ink = render(1)
    if image_size == _VISION_RASTER_SIZE:
        # Closely spaced motor samples repeatedly paint the same edge pixels.
        # Blend the trained pen appearance with a coverage estimate at 4x.
        steps = [np.linalg.norm(np.diff(path, axis=0), axis=1) for path in paths if len(path) > 1]
        if steps:
            lengths = np.concatenate(steps)
            moving = lengths[lengths > 0]
            if moving.size and np.median(moving) < 0.5:
                ink = (ink + render(4)) * 0.5
        return ink
    return cv2.resize(ink, (image_size, image_size), interpolation=cv2.INTER_AREA)


class OnnxDrawingClassifier:
    """Run QuincyVision with CPU inference and an explicit abstention threshold."""

    def __init__(self, path: Path) -> None:
        import onnxruntime as ort
        from onnxruntime.capi import onnxruntime_pybind11_state as ort_errors

        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        try:
            self._session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        except (
            ort_errors.Fail, ort_errors.InvalidArgument, ort_errors.InvalidGraph,
            ort_errors.InvalidProtobuf, ort_errors.NoSuchFile, ort_errors.NotImplemented,
            ort_errors.RuntimeException,
        ) as exc:
            raise ValueError(f"cannot load QuincyVision model {path}: {exc}") from exc
        inputs = {item.name: item for item in self._session.get_inputs()}
        outputs = {item.name: item for item in self._session.get_outputs()}
        supported_shapes = ([1, VISION_IMAGE_SIZE, VISION_IMAGE_SIZE], [1, _VISION_RASTER_SIZE, _VISION_RASTER_SIZE])
        if (set(inputs) != {"ink"} or set(outputs) != {"logits"} or
            inputs["ink"].shape[1:] not in supported_shapes):
            raise ValueError(f"Invalid QuincyVision model interface in {path}")
        self._image_size = inputs["ink"].shape[-1]
        metadata = self._session.get_modelmeta().custom_metadata_map
        try:
            keys = json.loads(metadata[VISION_LABELS])
            temperature = float(metadata[VISION_TEMPERATURE])
            threshold = float(metadata[VISION_THRESHOLD])
            if (not isinstance(keys, list) or not keys or
                not all(isinstance(key, str) and key for key in keys) or len(set(keys)) != len(keys) or
                not math.isfinite(temperature) or temperature <= 0 or not 0 <= threshold <= 1):
                raise ValueError("invalid label order or calibration")
        except (KeyError, ValueError) as exc:
            raise ValueError(f"Invalid QuincyVision metadata in {path}") from exc
        self.class_keys = tuple(keys)
        self.temperature = temperature
        self.threshold = threshold

    def recognize(self, strokes: list[PathPoints], *, max_uncertainty: float | None = None) -> Recognition:
        """Classify a drawing, or abstain when the available evidence is weak."""
        import numpy as np

        raster = rasterize_strokes(strokes, image_size=self._image_size)
        if raster is None:
            return Recognition(None, 0.0, 1.0, True)
        logits, = self._session.run(["logits"], {"ink": raster[None, None]})
        if logits.shape != (1, len(self.class_keys)) or not np.isfinite(logits).all():
            raise ValueError("Invalid QuincyVision model output")
        scores = (logits[0].astype(np.float64) - logits.max()) / self.temperature
        weights = np.exp(scores)
        index = int(weights.argmax())
        confidence = float(weights[index] / weights.sum())
        uncertainty = 1.0 - confidence
        reject = confidence < self.threshold or (max_uncertainty is not None and uncertainty > max_uncertainty)
        return Recognition(None if reject else self.class_keys[index], confidence, uncertainty, reject)

    def check_ai_drawing(self, strokes: list[PathPoints], expected_key: str) -> bool:
        """Verify a generated drawing for a requested class."""
        return self.recognize(strokes).label == expected_key


def _features(strokes: list[list[tuple[float, float]]]) -> list[float]:
    pts = [p for s in strokes for p in s]
    if not pts:
        return [0.0] * _FEATURE_DIM
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    width = (max(xs) - min(xs)) / _COORD_SCALE
    height = (max(ys) - min(ys)) / _COORD_SCALE
    cx = sum(xs) / len(xs) / _COORD_SCALE
    cy = sum(ys) / len(ys) / _COORD_SCALE
    length = 0.0
    for s in strokes:
        for a, b in zip(s, s[1:]):
            length += math.hypot(a[0] - b[0], a[1] - b[1])
    length /= _COORD_SCALE
    n_strokes = min(len(strokes), 8) / 8.0
    start = (pts[0][0] / _COORD_SCALE, pts[0][1] / _COORD_SCALE)
    end = (pts[-1][0] / _COORD_SCALE, pts[-1][1] / _COORD_SCALE)
    return [width, height, cx, cy, length, n_strokes, start[0], start[1], end[0], end[1]]


def _is_degenerate(strokes: list[list[tuple[float, float]]]) -> bool:
    pts = [p for s in strokes for p in s]
    if len(pts) < 2:
        return True
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (max(xs) - min(xs) < 1e-9) and (max(ys) - min(ys) < 1e-9)


def _synth_strokes(num_classes: int, per_class: int, seed: int):
    """Fabricate per-class cm stroke sets with class-separable centers."""
    import torch

    g = torch.Generator().manual_seed(seed)
    centers = [
        (5.0 + 3.0 * math.cos(i), 10.0 + 3.0 * math.sin(i)) for i in range(num_classes)
    ]
    X, y = [], []
    for c in range(num_classes):
        for _ in range(per_class):
            cx, cy = centers[c]
            n = int(torch.randint(3, 7, (1,), generator=g).item())
            pts = []
            x, yv = cx, cy
            for _ in range(n):
                x += float(torch.randn(1, generator=g))
                yv += float(torch.randn(1, generator=g))
                pts.append((x, yv))
            X.append([pts])
            y.append(c)
    return X, torch.tensor(y, dtype=torch.long)


class DrawingClassifier:
    """Classifies a stroke set into a known class with an explicit uncertainty."""

    def __init__(self, net, class_keys: list[str], *, threshold: float = _DEFAULT_THRESHOLD) -> None:
        self._net = net
        self.class_keys = list(class_keys)
        self.threshold = threshold

    @classmethod
    def from_training(cls, model, class_keys: list[str], *, epochs: int = 8, seed: int = 0, threshold: float = _DEFAULT_THRESHOLD) -> "DrawingClassifier":
        """Build + train a classifier on synthetic strokes for ``class_keys``.

        ``model`` (a trained QuincyDraw generator) is accepted for contract
        symmetry / future encoder reuse; the classifier trains its own
        recognition head, which is what actually maps a drawing to a class.
        """
        import torch

        net = _build_mlp(_FEATURE_DIM, len(class_keys))
        clf = cls(net, class_keys, threshold=threshold)
        X, y = _synth_strokes(len(class_keys), 24, seed)
        clf.fit(X, y, epochs=epochs)
        return clf

    def fit(self, X, y, *, epochs: int = 8, lr: float = 1e-2) -> None:
        import torch

        self._net.train()
        Xt = torch.tensor([_features(row) for row in X], dtype=torch.float32)
        opt = torch.optim.Adam(self._net.parameters(), lr=lr)
        dataset = torch.utils.data.TensorDataset(Xt, y)
        loader = torch.utils.data.DataLoader(dataset, batch_size=16, shuffle=True)
        for _ in range(epochs):
            for bx, by in loader:
                opt.zero_grad()
                loss = torch.nn.functional.cross_entropy(self._net(bx), by)
                loss.backward()
                opt.step()
        self._net.eval()

    def recognize(self, strokes: list[list[tuple[float, float]]], *, max_uncertainty: float | None = None) -> Recognition:
        """Classify ``strokes``; reject when degenerate or below the confidence bar."""
        import torch

        if _is_degenerate(strokes):
            return Recognition(label=None, confidence=0.0, uncertainty=1.0, reject=True)
        self._net.eval()
        with torch.no_grad():
            logits = self._net(torch.tensor([_features(strokes)], dtype=torch.float32))
            probs = torch.softmax(logits, dim=-1)[0]
            conf, idx = torch.max(probs, 0)
        conf = float(conf)
        label = self.class_keys[int(idx)] if conf >= self.threshold else None
        uncertainty = 1.0 - conf
        reject = label is None or (max_uncertainty is not None and uncertainty > max_uncertainty)
        return Recognition(label=label, confidence=conf, uncertainty=uncertainty, reject=reject)

    def check_ai_drawing(self, strokes: list[list[tuple[float, float]]], expected_key: str) -> bool:
        """True iff an AI drawing is recognized as its intended class (not rejected)."""
        rec = self.recognize(strokes)
        return (not rec.reject) and rec.label == expected_key


def _build_mlp(feature_dim: int, num_classes: int):
    import torch.nn as nn

    class _Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.net = nn.Sequential(
                nn.Linear(feature_dim, 32),
                nn.ReLU(),
                nn.Linear(32, num_classes),
            )

        def forward(self, x):
            return self.net(x)

    return _Net()
