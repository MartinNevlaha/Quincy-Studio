"""Generate a whole sketch with ONNX, then trace its ink into robot strokes."""
from __future__ import annotations

import math

from quincy_formats.errors import QuincyError
from quincy_studio.authoring.quincydraw import PathPoints, fit_drawing_to_cm
from quincy_studio.authoring.validation import DEFAULT_MAX_STROKES
from quincy_studio.importers.trace_to_pmd import join_junctions

RASTER_BACKEND = "raster_ddim_v1"
BACKEND_METADATA = "quincy.draw.backend"
GUIDANCE_METADATA = "quincy.draw.guidance"
DEFAULT_GUIDANCE = 3.0
RASTER_PIXELS = 32
SUPPORTED_RASTER_SIZES = (32, 64, 128, 256)
DIFFUSION_STEPS = 256
_SAMPLE_STEPS = 32
_BATCH_LIMIT = 4
_INK_THRESHOLD = 0.30
_MIN_CLASS_CONFIDENCE = 0.35


class NoRecognizableDrawingError(QuincyError):
    """The verifier rejected all generated candidates for the requested class."""


def alpha_at(step: int) -> float:
    """Cumulative signal power on the cosine schedule used in training."""
    angle = (step / DIFFUSION_STEPS + 0.008) / 1.008 * math.pi / 2
    start = 0.008 / 1.008 * math.pi / 2
    return max(0.0001, (math.cos(angle) / math.cos(start)) ** 2)


def _thin(mask):
    """Thin foreground to a single-pixel centerline using Zhang–Suen."""
    import numpy as np

    ink = np.pad(mask, 1, constant_values=False)
    core = ink[1:-1, 1:-1]
    while True:
        changed = False
        for second in (False, True):
            north, east, south, west = ink[:-2, 1:-1], ink[1:-1, 2:], ink[2:, 1:-1], ink[1:-1, :-2]
            around = (north, ink[:-2, 2:], east, ink[2:, 2:], south, ink[2:, :-2], west, ink[:-2, :-2])
            count = np.sum(around, axis=0)
            transitions = np.sum([~a & b for a, b in zip(around, (*around[1:], around[0]), strict=True)], axis=0)
            remove = core & (count >= 2) & (count <= 6) & (transitions == 1)
            if second:
                remove &= ~(north & east & west) & ~(north & south & west)
            else:
                remove &= ~(north & east & south) & ~(east & south & west)
            if remove.any():
                core[remove] = False
                changed = True
        if not changed:
            return core


def _pixel_paths(mask):
    import numpy as np

    pixels = {(int(x), int(y)) for y, x in np.argwhere(mask)}
    neighbors = {}
    for x, y in sorted(pixels):
        adjacent = []
        for dx, dy in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
            other = x + dx, y + dy
            if other in pixels and not (dx and dy and ((x + dx, y) in pixels or (x, y + dy) in pixels)):
                adjacent.append(other)
        neighbors[x, y] = adjacent
    edges = {(a, b) for a, adjacent in neighbors.items() for b in adjacent if a < b}

    def follow(start, next_point):
        path = [start]
        while True:
            edge = tuple(sorted((path[-1], next_point)))
            if edge not in edges:
                return path
            edges.remove(edge)
            path.append(next_point)
            adjacent = neighbors[next_point]
            if len(adjacent) != 2:
                return path
            next_point = adjacent[1] if adjacent[0] == path[-2] else adjacent[0]

    paths = []
    for point, adjacent in neighbors.items():
        if not adjacent:
            paths.append([point])
        elif len(adjacent) != 2:
            for other in adjacent:
                if tuple(sorted((point, other))) in edges:
                    paths.append(follow(point, other))
    while edges:
        paths.append(follow(*min(edges)))
    return paths


def _smooth_centerline(points, closed):
    """Average pixel stair-steps without moving endpoints or rounding sharp corners."""
    import numpy as np

    if len(points) < 9:
        return points
    padded = np.pad(points, ((4, 4), (0, 0)), mode="wrap" if closed else "edge")
    middle = padded[4:-4]
    incoming, outgoing = middle - padded[:-8], padded[8:] - middle
    dot = (incoming * outgoing).sum(axis=1)
    magnitudes = np.linalg.norm(incoming, axis=1) * np.linalg.norm(outgoing, axis=1)
    corner = dot < 0.65 * magnitudes
    weights = (1, 8, 28, 56, 70, 56, 28, 8, 1)
    smoothed = sum(weight * padded[index:index + len(points)]
                   for index, weight in enumerate(weights)) / sum(weights)
    smoothed[corner] = points[corner]
    if not closed:
        smoothed[[0, -1]] = points[[0, -1]]
    return smoothed


def trace_ink(raster, *, smooth=False, threshold=_INK_THRESHOLD) -> list[PathPoints]:
    """Trace normalized positive ink as centerlines, split at junctions."""
    import cv2
    import numpy as np

    image = cv2.resize(np.asarray(raster, dtype=np.float32), None, fx=2, fy=2)
    mask = (image >= threshold).astype(np.uint8)
    _, labels, stats, centers = cv2.connectedComponentsWithStats(mask, connectivity=8)
    keep = stats[:, cv2.CC_STAT_AREA] >= 5
    keep[0] = False
    centerlines = _thin(keep[labels])
    # Symmetric tiny components can vanish during thinning. Preserve their dot.
    missing = set(np.flatnonzero(keep)) - set(np.unique(labels[centerlines]))
    for label in missing:
        pixels = np.argwhere(labels == label)
        closest = ((pixels - centers[label, ::-1]) ** 2).sum(axis=1).argmin()
        y, x = pixels[closest]
        centerlines[y, x] = True

    paths = []
    for path in _pixel_paths(centerlines):
        closed = len(path) > 2 and path[0] == path[-1]
        points = np.asarray(path[:-1] if closed else path, dtype=np.float32)
        if smooth:
            points = _smooth_centerline(points, closed)
        simple = cv2.approxPolyDP(points, 0.70, closed).reshape(-1, 2)
        stroke = [(float(x), float(y)) for x, y in simple]
        if closed and len(stroke) > 2:
            stroke.append(stroke[0])
        paths.append(stroke)
    return paths


class RasterDrawingModel:
    """CPU drawing backend for a class-conditioned velocity denoiser."""

    def __init__(
        self, session, class_map: dict[str, int], *, unconditional_id: int, target_cm: float = 6.0,
        image_size: int = RASTER_PIXELS, rank_by_class: bool = False, guidance: float = DEFAULT_GUIDANCE,
    ) -> None:
        if not math.isfinite(guidance) or guidance < 0:
            raise ValueError("guidance must be finite and nonnegative")
        self._session = session
        self.class_map = dict(class_map)
        self.unconditional_id = unconditional_id
        self.target_cm = target_cm
        self.image_size = image_size
        self.rank_by_class = rank_by_class
        self.guidance = guidance

    def generate(self, category, *, seed: int | None = None, count: int = 4) -> list[PathPoints]:
        """Return the first line of each candidate for single-stroke callers."""
        return [drawing[0] if drawing else [] for drawing in self.generate_drawings(category, seed=seed, count=count)]

    def generate_drawings(self, category, *, seed: int | None = None, count: int = 4) -> list[list[PathPoints]]:
        """Return reproducible, calibrated drawings with their pen lifts."""
        import numpy as np

        key = getattr(category, "key", category)
        if key not in self.class_map:
            raise KeyError(f"class for {key!r} is not in the trained model")
        rng = np.random.default_rng(seed)
        count = max(1, count)
        class_id = self.class_map[key]
        candidates = []
        for start in range(0, count, _BATCH_LIMIT):
            batch = min(_BATCH_LIMIT, count - start)
            rasters = self._sample(class_id, rng, batch)
            candidates.extend(self._trace_candidates(rasters, class_id))
        if self.rank_by_class and not candidates:
            candidates = self._trace_candidates(self._sample(class_id, rng, _BATCH_LIMIT), class_id)
            if not candidates:
                raise NoRecognizableDrawingError(f"QuincyDraw found no recognizable variant for {key!r}")
        return [drawing for _, drawing in sorted(candidates, key=lambda item: -item[0])[:count]]

    def _trace_candidates(self, rasters, class_id: int):
        import numpy as np

        if self.rank_by_class:
            [logits] = self._session.run(["class_logits"], {
                "noisy": (rasters * 2 - 1)[:, None],
                "step": np.zeros(len(rasters), dtype=np.float32),
                "class_id": np.full(len(rasters), class_id, dtype=np.int64),
            })
            weight = np.exp(logits - logits.max(axis=1, keepdims=True))
            confidence = weight[:, class_id] / weight.sum(axis=1)
            selected = (logits.argmax(axis=1) == class_id) & (confidence >= _MIN_CLASS_CONFIDENCE)
        else:
            confidence = np.zeros(len(rasters))
            selected = np.ones(len(rasters), dtype=bool)
        candidates = []
        for raster, score in zip(rasters[selected], confidence[selected], strict=True):
            paths = trace_ink(raster)
            if len(paths) > DEFAULT_MAX_STROKES:
                paths = join_junctions(paths)
            drawing = fit_drawing_to_cm(paths, self.target_cm)
            if drawing:
                candidates.append((float(score), drawing))
        return candidates

    def _sample(self, class_id: int, rng, count: int):
        import numpy as np

        noisy = rng.standard_normal((count, 1, self.image_size, self.image_size), dtype=np.float32)
        labels = np.repeat(np.array([class_id, self.unconditional_id], dtype=np.int64), count)
        times = np.rint(np.linspace(DIFFUSION_STEPS, 0, _SAMPLE_STEPS + 1)).astype(int)
        for step, next_step in zip(times[:-1], times[1:], strict=True):
            [velocity] = self._session.run(["velocity"], {
                "noisy": np.concatenate((noisy, noisy)),
                "step": np.full(2 * count, step, dtype=np.float32),
                "class_id": labels,
            })
            cond, uncond = np.split(velocity, 2)
            guided = uncond + self.guidance * (cond - uncond)
            a, next_a = alpha_at(step), alpha_at(next_step)
            signal = np.clip(math.sqrt(a) * noisy - math.sqrt(1 - a) * guided, -1, 1)
            noise = (noisy - math.sqrt(a) * signal) / math.sqrt(1 - a)
            noisy = math.sqrt(next_a) * signal + math.sqrt(1 - next_a) * noise
        return 0.5 * (noisy[:, 0] + 1)
