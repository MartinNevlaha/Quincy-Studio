"""ONNX inference backend for the QuincyDraw model (implements DrawingModel).

Runs the exported SketchRNN graph with onnxruntime and *samples* stochastic
cm-space stroke polylines from the GMM parameters the graph outputs -- exactly
what the existing ``trace_to_pmd`` / validation gate consume, so a trained
model drops into ``create_card`` with no other change.

``onnxruntime`` and ``numpy`` are imported lazily: importing this module (and
thus the engine) stays runtime-free, matching the rest of the AI core.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from quincy_studio.authoring.quincydraw import PathPoints, fit_drawing_to_cm

from .raster_drawing import (
    BACKEND_METADATA,
    DEFAULT_GUIDANCE,
    GUIDANCE_METADATA,
    RASTER_BACKEND,
    SUPPORTED_RASTER_SIZES,
    RasterDrawingModel,
)
from .stroke_sequence import CLASS_ORDER_METADATA, PEN_DOWN, PEN_UP, STOP

_DEFAULT_TARGET_CM = 6.0
_DEFAULT_SEQ_LEN = 16
_OUTPUTS = ("pi", "logsigma", "rho", "mu", "pen")
_MOVEMENT_TEMPERATURE = 0.45


def _softmax(x):
    m = max(x)
    e = [math.exp(v - m) for v in x]
    s = sum(e)
    return [v / s for v in e]


class OnnxDrawingModel:
    """Draw via an exported ONNX graph; honours the ``DrawingModel`` protocol."""

    def __init__(
        self, session, class_map: dict[str, int], *,
        target_cm: float = _DEFAULT_TARGET_CM, pen_lifts: bool = False,
    ) -> None:
        self._session = session
        self.class_map = dict(class_map)
        self.target_cm = target_cm
        inputs = {item.name: item for item in session.get_inputs()}
        self._uses_moves = "move_input" in inputs
        self._pen_lifts = pen_lifts or self._uses_moves
        # infer the graph's (batch, seq_len) pen_input shape
        pen_input = inputs["pen_input"]
        shape = list(pen_input.shape)
        self._seq_len = shape[1] if len(shape) > 1 and isinstance(shape[1], int) else _DEFAULT_SEQ_LEN

    def generate(self, category, *, seed: int | None = None, count: int = 4) -> list[PathPoints]:
        """Return the first polyline of each candidate for single-stroke callers."""
        return [
            drawing[0] if drawing else []
            for drawing in self.generate_drawings(category, seed=seed, count=count)
        ]

    def generate_drawings(
        self, category, *, seed: int | None = None, count: int = 4,
    ) -> list[list[PathPoints]]:
        """Return whole cm-space drawings, including separate pen-lifted paths."""
        import numpy as np

        key = getattr(category, "key", category)
        class_id = self.class_map.get(key)
        if class_id is None:
            raise KeyError(f"class for {key!r} is not in the trained model")
        rng = np.random.default_rng(seed)
        cid = np.array([class_id], dtype=np.int64)
        pen_input = np.full((1, self._seq_len), PEN_UP, dtype=np.int64)
        if self._pen_lifts:
            return [
                self._to_cm(self._sample_drawing(cid, pen_input.copy(), rng))
                for _ in range(max(1, count))
            ]
        outputs = self._run(cid, pen_input)
        return [self._to_cm([self._sample_legacy(outputs, rng)]) for _ in range(max(1, count))]

    def _run(self, class_id, pen_input, move_input=None):
        inputs = {"class_id": class_id, "pen_input": pen_input}
        if move_input is not None:
            inputs["move_input"] = move_input
        return self._session.run(list(_OUTPUTS), inputs)

    def _sample_move(self, outputs, step, rng) -> tuple[float, float]:
        pi, logsigma, rho, mu, _ = outputs
        temperature = _MOVEMENT_TEMPERATURE if self._uses_moves else 1.0
        weights = _softmax([float(value) / temperature for value in pi[0, step]])
        mixture = int(rng.choice(len(weights), p=weights))
        mux, muy = mu[0, step, mixture]
        log_sx, log_sy = logsigma[0, step, mixture].clip(-13.8, 10.0)
        r = max(-0.999, min(float(rho[0, step, mixture]), 0.999))
        z1, z2 = rng.standard_normal(2)
        spread = math.sqrt(temperature)
        dx = float(mux) + math.exp(float(log_sx)) * spread * z1
        dy = float(muy) + math.exp(float(log_sy)) * spread * (r * z1 + math.sqrt(1 - r * r) * z2)
        return float(dx), float(dy)

    def _sample_drawing(self, class_id, pen_input, rng) -> list[PathPoints]:
        import numpy as np

        pen_input[0, 0] = PEN_DOWN
        move_input = np.zeros((1, self._seq_len, 2), dtype=np.float32) if self._uses_moves else None
        strokes: list[PathPoints] = []
        current: PathPoints = []
        x = y = 0.0
        for step in range(self._seq_len):
            outputs = self._run(class_id, pen_input, move_input)
            offset = 0 if step else 1
            pen_logits = outputs[-1][0, step, offset:]
            if self._uses_moves:
                weights = _softmax([float(value) / _MOVEMENT_TEMPERATURE for value in pen_logits])
                state = int(rng.choice(len(weights), p=weights)) + offset
            else:
                state = int(pen_logits.argmax()) + offset
            if state == STOP:
                break
            dx, dy = (0.0, 0.0) if step == 0 and self._uses_moves else self._sample_move(outputs, step, rng)
            x, y = x + dx, y + dy
            current.append((x, y))
            if state == PEN_UP:
                strokes.append(current)
                current = []
            if step + 1 < self._seq_len:
                pen_input[0, step + 1] = state
                if move_input is not None:
                    move_input[0, step + 1] = (dx, dy)
        if current:
            strokes.append(current)
        return strokes

    def _sample_legacy(self, outputs, rng) -> PathPoints:
        x = y = 0.0
        points: PathPoints = [(0.0, 0.0)]
        for t in range(self._seq_len):
            dx, dy = self._sample_move(outputs, t, rng)
            x += dx
            y += dy
            points.append((x, y))
            if int(outputs[-1][0, t].argmax()) == STOP:
                break
        return points

    def _to_cm(self, strokes: list[PathPoints]) -> list[PathPoints]:
        """Fit the whole drawing into the same box, preserving stroke spacing."""
        return fit_drawing_to_cm(strokes, self.target_cm)


def load_drawing_model(
    path: Path, class_map: dict[str, int] | None = None, *,
    target_cm: float = _DEFAULT_TARGET_CM,
) -> OnnxDrawingModel | RasterDrawingModel:
    """Load a local model. Older exports require an explicit class map."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"QuincyDraw model not found: {path}")
    if not math.isfinite(target_cm) or target_cm <= 0:
        raise ValueError(f"QuincyDraw target_cm must be finite and positive, got {target_cm!r}")

    import onnxruntime as ort
    from onnxruntime.capi import onnxruntime_pybind11_state as ort_errors

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    try:
        session = ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
    except (
        ort_errors.Fail, ort_errors.InvalidArgument, ort_errors.InvalidGraph,
        ort_errors.InvalidProtobuf, ort_errors.NoSuchFile, ort_errors.NotImplemented,
        ort_errors.RuntimeException,
    ) as exc:
        raise ValueError(f"cannot load QuincyDraw model {path}: {exc}") from exc
    metadata = session.get_modelmeta().custom_metadata_map
    inputs = {item.name: item for item in session.get_inputs()}
    outputs = {item.name for item in session.get_outputs()}
    class_order = metadata.get(CLASS_ORDER_METADATA)
    if class_order is not None:
        try:
            classes = json.loads(class_order)
        except json.JSONDecodeError as exc:
            raise ValueError(f"model {path} has invalid QuincyDraw class metadata") from exc
        if (
            not isinstance(classes, list) or not classes
            or any(not isinstance(key, str) or not key for key in classes)
            or len(set(classes)) != len(classes)
        ):
            raise ValueError(f"model {path} has invalid QuincyDraw class metadata")
        trained_map = {key: index for index, key in enumerate(classes)}
        if class_map is None:
            class_map = trained_map
        elif any(trained_map.get(key) != index for key, index in class_map.items()):
            raise ValueError(f"class map differs from the training order in model {path}")
    if class_map is None:
        raise ValueError(f"model {path} has no embedded class order; supply class_map")

    if metadata.get(BACKEND_METADATA) == RASTER_BACKEND:
        if set(inputs) != {"noisy", "step", "class_id"} or "velocity" not in outputs:
            raise ValueError(f"model {path} has an invalid raster denoiser interface")
        shape = inputs["noisy"].shape
        if (class_order is None or len(shape) != 4 or shape[1] != 1
                or shape[2] not in SUPPORTED_RASTER_SIZES or shape[3] != shape[2]):
            raise ValueError(f"model {path} requires embedded classes and a supported square raster")
        try:
            return RasterDrawingModel(
                session, class_map, unconditional_id=len(classes), target_cm=target_cm,
                image_size=shape[2], rank_by_class="class_logits" in outputs,
                guidance=float(metadata.get(GUIDANCE_METADATA, DEFAULT_GUIDANCE)),
            )
        except ValueError as exc:
            raise ValueError(f"model {path} has invalid raster guidance") from exc

    if set(inputs) not in ({"class_id", "pen_input"}, {"class_id", "pen_input", "move_input"}):
        raise ValueError(f"model {path} must have class_id and pen_input inputs")
    if not set(_OUTPUTS) <= outputs:
        raise ValueError(f"model {path} must have the QuincyDraw outputs {_OUTPUTS}")
    return OnnxDrawingModel(
        session, class_map, target_cm=target_cm, pen_lifts=class_order is not None,
    )
