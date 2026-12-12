"""Import SVG paths and thresholded PNG/JPEG images as cm polylines.

Pillow/OpenCV/NumPy are imported lazily in the raster branch. Coordinates are
normalized into a provisional canvas (origin between motors, +y down); its size
is HARDWARE_VALIDATION_PENDING.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from quincy_formats import PmdDrawing
from quincy_studio.importers.trace_to_pmd import PathPoints, join_junctions, paths_to_pmd

CANVAS_WIDTH_CM = 20.0
CANVAS_TOP_CM = 9.0
CANVAS_HEIGHT_CM = 12.0
DEFAULT_THRESHOLD = 128
MIN_AREA_PX2 = 12.0
_SUPPORTED = {".svg", ".png", ".jpg", ".jpeg"}
_N = r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?"
_TOKEN = re.compile(r"[MmLlHhVvCcQqZz]|" + _N)
_STRIP = re.compile(_N + r"|[,\s]")
_PATH = re.compile(r"<path\b[^>]*\bd\s*=\s*([\"'])(.*?)\1", re.I | re.S)
_VIEWBOX = re.compile(r"\bviewBox\s*=\s*[\"']([^\"']+)[\"']", re.I)
_ARITY = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "Q": 4}

def _bezier(p0, p1, p2, p3=None):
    """Sample a quadratic/cubic Bezier into a polyline of 16 steps."""
    result = []
    for i in range(1, 17):
        t, u = i / 16, 1 - i / 16
        pts = (p0, p1, p2) if p3 is None else (p0, p1, p2, p3)
        weights = (u*u, 2*u*t, t*t) if p3 is None else (u**3, 3*u*u*t, 3*u*t*t, t**3)
        result.append(tuple(sum(w*p[k] for w, p in zip(weights, pts)) for k in (0, 1)))
    return result

def _parse_svg_path(d: str) -> list[list[tuple[float, float]]]:
    """Parse M/L/C/Q/H/V/Z (absolute or relative) into subpaths."""
    unknown = sorted({c for c in _STRIP.sub("", d) if c not in "MmLlHhVvCcQqZz"})
    if unknown: raise ValueError(f"unsupported SVG path command(s): {', '.join(unknown)}")
    tokens = _TOKEN.findall(d)
    subs: list[list[tuple[float, float]]] = []
    points: list[tuple[float, float]] = []
    cur = (0.0, 0.0)
    start: tuple[float, float] | None = None
    op = ""
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token.isalpha():
            op, i = token, i + 1
            if op in "Zz":
                if points and start is not None:
                    points.append(start); cur = start
                continue
        base = op.upper()
        if base not in _ARITY: raise ValueError(f"unsupported or missing SVG command {op!r}")
        count = _ARITY[base]
        if i + count > len(tokens): raise ValueError(f"SVG command {op!r} needs {count} numbers")
        values = [float(value) for value in tokens[i:i + count]]; i += count
        relative = op.islower(); delta = cur if relative else (0.0, 0.0)
        if base in ("M", "L"):
            point = (values[0] + delta[0], values[1] + delta[1])
            if base == "M":
                if points: subs.append(points)
                points, start = [], point; op = "l" if relative else "L"
            points.append(point); cur = point
        elif base == "H":
            cur = (values[0] + delta[0], cur[1]); points.append(cur)
        elif base == "V":
            cur = (cur[0], values[0] + delta[1]); points.append(cur)
        elif base == "Q":
            end = (values[2] + delta[0], values[3] + delta[1])
            points.extend(_bezier(cur, (values[0]+delta[0], values[1]+delta[1]), end)); cur = end
        else:
            end = (values[4] + delta[0], values[5] + delta[1])
            ctrl = [(values[j]+delta[j % 2], values[j+1]+delta[(j+1) % 2]) for j in (0, 2)]
            points.extend(_bezier(cur, ctrl[0], ctrl[1], end)); cur = end
    if points: subs.append(points)
    return subs

def _to_cm(points, extent) -> list[tuple[float, float]]:
    min_x, min_y, width, height = extent
    width, height = width or 1.0, height or 1.0
    return [(((x-min_x)/width - 0.5)*CANVAS_WIDTH_CM,
             CANVAS_TOP_CM + (y-min_y)/height*CANVAS_HEIGHT_CM) for x, y in points]

def _svg_extent(text: str, subs) -> tuple[float, float, float, float]:
    box = _VIEWBOX.search(text)
    if box and len(v := [float(x) for x in re.findall(_N, box.group(1))]) == 4 and v[2] > 0 and v[3] > 0:
        return tuple(v)
    xs = [x for path in subs for x, _ in path]; ys = [y for path in subs for _, y in path]
    if not xs: return (0.0, 0.0, 1.0, 1.0)
    return (min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys))

def _read_svg_paths(source: Path) -> tuple[str, list[PathPoints]]:
    try:
        text = source.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"cannot decode SVG {source} as UTF-8: {exc}") from exc
    subs: list[list[tuple[float, float]]] = []
    for match in _PATH.finditer(text):
        try: subs.extend(_parse_svg_path(match.group(2)))
        except ValueError as exc: raise ValueError(f"{source}: {exc}") from exc
    return text, subs


def _load_svg(source: Path) -> list[PathPoints]:
    text, subs = _read_svg_paths(source)
    extent = _svg_extent(text, subs)
    return [_to_cm(path, extent) for path in subs]

def _load_raster(source: Path, threshold: int) -> list[list[tuple[float, float]]]:
    try:
        from PIL import Image
    except ImportError as exc:
        raise ImportError(f"Pillow is required to import raster image {source}: {exc}") from exc
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise ImportError(f"OpenCV is required to vectorize raster image {source}: {exc}") from exc
    try:
        gray = np.asarray(Image.open(source).convert("L"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read raster image {source}: {exc}") from exc
    _, binary = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY_INV)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    height, width = gray.shape
    paths: list[list[tuple[float, float]]] = []
    for contour in contours:
        if cv2.contourArea(contour) < MIN_AREA_PX2: continue
        approx = cv2.approxPolyDP(contour, 0.01*cv2.arcLength(contour, True), True)
        points = [(float(p[0][0]), float(p[0][1])) for p in approx]
        if len(points) >= 2:
            points.append(points[0]); paths.append(_to_cm(points, (0.0, 0.0, width, height)))
    return paths

def load_paths(path: Path | str, *, threshold: int = DEFAULT_THRESHOLD) -> list[list[tuple[float, float]]]:
    """Return ordered cm polylines from an SVG, PNG or JPEG file.

    Dark pixels are ink. ``threshold`` is the grayscale cutoff for rasters;
    specific ``ValueError``/``ImportError`` include the offending file path.
    """
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix not in _SUPPORTED:
        raise ValueError(f"unsupported import format {source.suffix or '(none)'!r} for {source}: expected .svg, .png, .jpg or .jpeg")
    if not source.is_file(): raise FileNotFoundError(f"import source does not exist: {source}")
    return _load_svg(source) if suffix == ".svg" else _load_raster(source, threshold)


def _photo_paths(source: Path, *, subject_outline: bool, contrast: int) -> list[PathPoints]:
    import cv2
    import numpy as np
    from PIL import Image, ImageOps

    from quincy_studio.ai.raster_drawing import trace_ink

    try:
        with Image.open(source) as image:
            if image.width * image.height > 32_000_000:
                raise ValueError("images above 32 megapixels must be resized before import")
            photo = ImageOps.exif_transpose(image)
            photo.thumbnail((320, 320), Image.Resampling.LANCZOS)
            rgba = photo.convert("RGBA")
            white = Image.new("RGBA", rgba.size, "white")
            pixels = np.asarray(Image.alpha_composite(white, rgba).convert("RGB"))
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(f"cannot open image {source}: {exc}") from exc

    height, width = pixels.shape[:2]
    if min(height, width) < 12:
        raise ValueError(f"image {source} is too small to trace")
    if subject_outline:
        margin = max(2, min(height, width) // 15)
        # A close subject can extend into the margin. Only the frame itself
        # is a fixed background seed, so GrabCut can keep nearby subject pixels.
        mask = np.full((height, width), cv2.GC_PR_BGD, dtype=np.uint8)
        mask[margin:-margin, margin:-margin] = cv2.GC_PR_FGD
        mask[[0, -1], :] = cv2.GC_BGD
        mask[:, [0, -1]] = cv2.GC_BGD
        background = np.zeros((1, 65), dtype=np.float64)
        foreground = np.zeros_like(background)
        cv2.grabCut(pixels, mask, None, background, foreground, 4, cv2.GC_INIT_WITH_MASK)
        selected = ((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)).astype(np.uint8)
        contours, _ = cv2.findContours(selected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        paths = []
        for contour in contours:
            if cv2.contourArea(contour) < height * width * 0.003:
                continue
            approx = cv2.approxPolyDP(contour, 0.7, True).reshape(-1, 2)
            if len(approx) > 2:
                path = [tuple(map(float, point)) for point in approx]
                paths.append(path + [path[0]])
        return paths

    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    diameter = max(7, min(height, width) // 12) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (diameter, diameter))
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)
    ink = cv2.subtract(paper, gray) >= contrast
    return join_junctions(trace_ink(ink))


def _order_strokes(strokes: list[PathPoints]) -> list[PathPoints]:
    remaining = list(strokes)
    ordered = [remaining.pop(0)]
    while remaining:
        position = ordered[-1][-1]
        index, reverse = min(
            ((i, side) for i in range(len(remaining)) for side in (False, True)),
            key=lambda item: math.dist(position, remaining[item[0]][-1 if item[1] else 0]),
        )
        path = remaining.pop(index)
        ordered.append(path[::-1] if reverse else path)
    original_distance = sum(math.dist(a[-1], b[0]) for a, b in zip(strokes, strokes[1:]))
    new_distance = sum(math.dist(a[-1], b[0]) for a, b in zip(ordered, ordered[1:]))
    return ordered if new_distance < original_distance else strokes


def import_robot_drawing(source: Path | str, *, subject_outline: bool = False, contrast: int = 24) -> list[PathPoints]:
    """Prepare photo or vector strokes in the provisional reachable drawing box."""
    import cv2
    import numpy as np

    from quincy_studio.authoring.quincydraw import fit_drawing_to_cm
    from quincy_studio.authoring.validation import DEFAULT_MAX_STROKES

    path = Path(source)
    if path.suffix.lower() not in _SUPPORTED:
        raise ValueError(f"unsupported drawing format: {path.name}")
    if not 1 <= contrast <= 255:
        raise ValueError("ink contrast must be between 1 and 255")
    if path.suffix.lower() == ".svg":
        _, strokes = _read_svg_paths(path)
    else:
        try:
            strokes = _photo_paths(path, subject_outline=subject_outline, contrast=contrast)
        except cv2.error as exc:
            raise ValueError(f"cannot trace the subject in {path.name}") from exc
    if not strokes or not any(len(stroke) >= 2 for stroke in strokes):
        raise ValueError(f"no drawing was found in {path.name}")
    if not all(math.isfinite(coord) for stroke in strokes for point in stroke for coord in point):
        raise ValueError(f"non-finite coordinates in {path.name}")
    paths = fit_drawing_to_cm(strokes, 6)
    simplified = []
    for stroke in paths:
        if len(stroke) < 3:
            simplified.append(stroke)
            continue
        closed = stroke[0] == stroke[-1]
        points = np.asarray(stroke[:-1] if closed else stroke, dtype=np.float32)
        result = cv2.approxPolyDP(points, 0.025, closed).reshape(-1, 2)
        line = [tuple(map(float, p)) for p in result]
        if closed:
            line = line + [line[0]] if len(line) > 2 else stroke
        simplified.append(line)
    return _order_strokes(simplified) if len(simplified) <= DEFAULT_MAX_STROKES else simplified


def compile_robot_drawing(strokes: list[PathPoints]) -> PmdDrawing:
    """Convert an edited drawing only if all of its points pass the robot gate."""
    from quincy_studio.authoring.validation import validate_drawing

    if not strokes or any(not stroke for stroke in strokes):
        raise ValueError("drawing must contain non-empty strokes")
    if not all(math.isfinite(coord) for stroke in strokes for point in stroke for coord in point):
        raise ValueError("drawing coordinates must be finite")
    issues = validate_drawing(strokes)
    if issues:
        issue = issues[0]
        raise ValueError(f"{issue.code}: {issue.message}")
    drawing = paths_to_pmd(strokes)
    if sum(len(segment.points) for segment in drawing.segments) != sum(map(len, strokes)):
        raise ValueError("some drawing points could not be converted to motor angles")
    return drawing
