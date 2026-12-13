"""Local FLUX.2 Klein generation through stable-diffusion.cpp on CPU or Vulkan."""
from __future__ import annotations

from math import dist
import os
import random
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from quincy_formats.errors import QuincyError
from quincy_studio import flux_install
from quincy_studio.ai.raster_drawing import trace_ink
from quincy_studio.authoring.quincydraw import PathPoints, fit_drawing_to_cm
from quincy_studio.authoring.validation import DEFAULT_MAX_STROKES, validate_drawing
from quincy_studio.importers.trace_to_pmd import join_junctions as _join_junctions

_WEIGHTS = {
    "--diffusion-model": "flux-2-klein-4b-q4_0.gguf",
    "--llm": "Qwen3-4B-Q4_K_S.gguf",
    "--vae": "flux2-vae.safetensors",
}
_IMAGE_SIZE = 512
_TIMEOUT_SECONDS = 300
_SUBJECTS = {
    "apple": "one apple with a single leaf and a stem",
    "bicycle": "a side view of a bicycle with two wheels, a triangular frame, a seat and handlebars",
    "cat": "a front-facing cat face with pointed ears, nose, eyes and whiskers",
    "dog": "a friendly puppy face seen from the front with two floppy ears, two round eyes, a nose and a smile",
    "house": "one simple small house with a triangular roof, a door and two windows",
    "saint_nicholas": (
        "a friendly smiling Saint Nicholas bishop face from Slovakia, front view, wearing a tall "
        "pointed bishop's mitre with a single outlined cross, kind round eyes, a moustache "
        "and a big fluffy white beard with a simple scalloped outline, just the head and hat"
    ),
    "the_great_wall_of_china": (
        "the Great Wall seen from the side as a curving stone battlement climbing a hillside, "
        "with two square stone watchtowers and small arched doors"
    ),
}


class FluxDrawingError(QuincyError):
    """Local image generation failed before a robot drawing could be exported."""


def _creation_flags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def gpu_devices(root: Path) -> dict[str, str]:
    """Only hardware Vulkan devices reported by this exact runtime can be selected."""
    try:
        result = subprocess.run(
            [str(flux_install.executable(root)), "--list-devices"], cwd=root,
            capture_output=True, check=True, text=True, errors="replace", timeout=12,
            creationflags=_creation_flags(),
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    devices = {}
    for line in result.stdout.splitlines():
        key, _, name = line.partition("\t")
        if re.fullmatch(r"Vulkan[0-9]+", key, re.I) and name and not re.search(
            "llvmpipe|lavapipe|swiftshader|software", name, re.I,
        ):
            devices[key.lower()] = name.strip()
    return devices


class FluxDrawingModel:
    """Generate an outline on demand and convert its lines to calibrated polylines."""

    def __init__(self, root: Path, *, backend="cpu", cancel=None) -> None:
        if backend != "cpu" and not re.fullmatch(r"vulkan[0-9]+", backend):
            raise FluxDrawingError("Zvoľte CPU alebo dostupnú grafickú kartu.")
        self.backend = backend
        self.cancel = cancel
        self.root = Path(root).resolve()
        if not self.is_available(self.root):
            raise FluxDrawingError(f"V priečinku {self.root} chýba lokálny program alebo váhy FLUX.")

    @staticmethod
    def is_available(root: Path) -> bool:
        if (root / "ready.json").is_file() or root.name == flux_install.FOLDER:
            return flux_install.ready(root)
        return flux_install.executable(root).is_file() and all((root / name).is_file() for name in _WEIGHTS.values())

    def generate(self, category, *, seed: int | None = None, count: int = 4) -> list[PathPoints]:
        """Return the first line of each candidate for single-stroke callers."""
        return [drawing[0] for drawing in self.generate_drawings(category, seed=seed, count=count)]

    def generate_drawings(self, category, *, seed: int | None = None, count: int = 4) -> list[list[PathPoints]]:
        key = getattr(category, "key", category)
        name = getattr(category, "name_en", None) or key.replace("_", " ")
        subject = _SUBJECTS.get(key, name)
        rng = random.Random(seed)
        variant_seed = rng.randrange(2**31) if seed is None else seed % (2**31)
        count = max(1, count)
        drawings = []
        with TemporaryDirectory(prefix="quincydraw-flux-") as workdir:
            if count > 1:
                target = Path(workdir) / "batch.png"
                self._generate_outline(subject, variant_seed, target, count=count)
                for index in range(count):
                    self._check_cancelled()
                    path = target.with_name(f"batch_{index}.png")
                    if path.is_file() and (drawing := _robot_paths(path)):
                        drawings.append(drawing)
                if drawings:
                    return drawings
                raise FluxDrawingError("FLUX nevytvoril použiteľné návrhy. Skúste to znova.")
            for index in range(count + 1):
                path = Path(workdir) / f"drawing-{index}.png"
                self._generate_outline(subject, variant_seed, path)
                drawing = _robot_paths(path)
                if drawing:
                    drawings.append(drawing)
                if len(drawings) == count:
                    return drawings
                variant_seed = rng.randrange(2**31)
        if not drawings:
            raise FluxDrawingError("Vygenerované obrysy FLUX sa nepodarilo previesť na kresbu pre robota.")
        return drawings

    def _check_cancelled(self):
        if self.cancel is not None and self.cancel.is_set():
            raise FluxDrawingError("Generovanie bolo zastavené.")

    def _generate_outline(self, subject: str, seed: int, target: Path, *, count=1) -> None:
        prompt = (
            "Minimal vector line icon for a child's coloring page, thick smooth uniform black "
            f"continuous contour lines on a pure white background. Draw {subject}. "
            "Centered, side margins. Only the object. No shadow, no hatching, "
            "no text, no coloring, no background, no solid fills."
        )
        command = [str(flux_install.executable(self.root)), "--backend", self.backend,
                   "--auto-fit", "off", "--batch-count", str(count)]
        for flag, filename in _WEIGHTS.items():
            command.extend((flag, str(self.root / filename)))
        command.extend((
            "--attn-type", "off,diffusion=flash", "--steps", "4", "--cfg-scale", "1.0", "--sampling-method", "euler",
            "-t", str(min(12, os.cpu_count() or 4)), "-W", str(_IMAGE_SIZE), "-H", str(_IMAGE_SIZE),
            "-s", str(seed), "-p", prompt, "-o", str(target),
        ))
        timeout = _TIMEOUT_SECONDS * count
        self._check_cancelled()
        options = dict(cwd=self.root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=_creation_flags())
        try:
            if self.cancel is None:
                subprocess.run(command, timeout=timeout, check=True, **options)
                return
            with subprocess.Popen(command, **options) as process:
                try:
                    deadline = monotonic() + timeout
                    while process.poll() is None:
                        self.cancel.wait(0.15)
                        self._check_cancelled()
                        if monotonic() > deadline:
                            raise subprocess.TimeoutExpired(command, timeout)
                    if process.returncode:
                        raise subprocess.CalledProcessError(process.returncode, command)
                finally:
                    if process.poll() is None:
                        process.kill()
        except subprocess.TimeoutExpired as exc:
            raise FluxDrawingError("FLUX prekročil časový limit pri generovaní kresby.") from exc
        except (OSError, subprocess.CalledProcessError) as exc:
            if self.backend != "cpu":
                raise FluxDrawingError(
                    "FLUX sa na GPU nepodarilo spustiť. Skontrolujte ovládač a voľnú pamäť GPU alebo zvoľte CPU."
                ) from exc
            raise FluxDrawingError("FLUX sa na CPU nepodarilo spustiť. Skontrolujte inštaláciu a voľnú RAM.") from exc


def _trace_fidelity(paths, resolution, source_mask, near_source):
    """Score retained linework in the source image frame, before fitting the drawing."""
    import cv2
    import numpy as np

    traced = np.zeros(source_mask.shape, dtype=np.uint8)
    scale = traced.shape[0] / (2 * resolution)
    for path in paths:
        points = np.rint(((np.asarray(path) + 0.5) * scale - 0.5) * 16).astype(np.int32)
        if len(points) == 1:
            cv2.circle(traced, tuple(points[0]), 8, 1, -1, shift=4)
        else:
            cv2.polylines(traced, [points], False, 1, 1, shift=4)
    if not traced.any():
        return 0.0
    near_trace = cv2.distanceTransform(1 - traced, cv2.DIST_L2, 5) <= 2.0
    coverage = float(near_trace[source_mask].mean())
    precision = float(near_source[traced != 0].mean())
    return 2 * coverage * precision / max(coverage + precision, 1e-6)


def _robot_paths(path: Path) -> list[PathPoints]:
    import cv2
    import numpy as np

    # Read via pathlib so non-ASCII Windows user directories work as well.
    image = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise FluxDrawingError("FLUX nevrátil čitateľný obrázok.")
    # Solid features (e.g. a puppy's nose) would shrink to a single point
    # during thinning. Trace their outlines while keeping narrow lines intact.
    thickness = max(3, round(max(image.shape) / 64))
    # Ignore tiny highlights fully enclosed by ink when measuring thickness.
    # Closing all gaps here would also erase parts of nearby, unrelated lines.
    _, labels, stats, _ = cv2.connectedComponentsWithStats((image >= 150).astype(np.uint8))
    holes = (stats[:, cv2.CC_STAT_WIDTH] <= 2 * thickness) & (stats[:, cv2.CC_STAT_HEIGHT] <= 2 * thickness)
    solid = ((labels == 0) | holes[labels]).astype(np.uint8)
    radius = cv2.distanceTransform(solid, cv2.DIST_L2, 5)
    core = (radius > thickness).astype(np.uint8)
    core = cv2.morphologyEx(core, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    image[core != 0] = 255
    check_size = min(128, max(image.shape))
    source_mask = cv2.resize(image, (check_size, check_size), interpolation=cv2.INTER_AREA) <= 196
    if not source_mask.any():
        return []
    near_source = cv2.distanceTransform((~source_mask).astype(np.uint8), cv2.DIST_L2, 5) <= 2.0
    best_score = -1.0
    best = []
    for resolution, threshold in ((176, 0.23), (176, 0.30), (144, 0.23), (112, 0.24), (96, 0.24), (96, 0.51)):
        resolution = min(resolution, max(image.shape))
        pixels = cv2.resize(image, (resolution, resolution), interpolation=cv2.INTER_AREA)
        ink = 1 - pixels.astype(np.float32) / 255
        paths = _join_junctions(trace_ink(ink, smooth=True, threshold=threshold))
        if len(paths) > DEFAULT_MAX_STROKES:
            # Keep long contours ahead of small tracing fragments.
            lengths = [sum(dist(a, b) for a, b in zip(path, path[1:])) for path in paths]
            longest = sorted(range(len(paths)), key=lengths.__getitem__, reverse=True)
            paths = [paths[index] for index in sorted(longest[:DEFAULT_MAX_STROKES])]
        drawing = fit_drawing_to_cm(paths, 6)
        if validate_drawing(drawing):
            continue
        score = _trace_fidelity(paths, resolution, source_mask, near_source)
        if score >= 0.995:
            return drawing
        if score > best_score:
            best_score, best = score, drawing
    return best


