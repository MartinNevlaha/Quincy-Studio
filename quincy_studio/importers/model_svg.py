"""Extract drawable geometry from model SVG without rendering the markup."""
from __future__ import annotations

import math
import re
from xml.etree import ElementTree

from quincy_studio.authoring.quincydraw import PathPoints, fit_drawing_to_cm
from .vectorize import _bezier

_NUMBER = r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?"
_TRANSFORM = re.compile(r"([a-zA-Z]+)\s*\(([^()]*)\)")
_IGNORED = {"defs", "title", "desc", "metadata", "style"}
_SHAPES = {"path", "line", "rect", "circle", "ellipse", "polygon", "polyline"}


def _numbers(value: str) -> list[float]:
    if re.sub(_NUMBER + r"|[\s,]", "", value):
        raise ValueError(f"invalid numeric SVG value: {value[:80]!r}")
    result = [float(part) for part in re.findall(_NUMBER, value)]
    if not all(math.isfinite(number) for number in result):
        raise ValueError("non-finite SVG geometry")
    return result


def _transform(value: str, transform):
    if _TRANSFORM.sub("", value).strip(" ,\n\t"):
        raise ValueError("invalid SVG transform")
    result = transform
    for spec in _TRANSFORM.finditer(value):
        name, args = spec[1], _numbers(spec[2])
        if name == "translate" and 1 <= len(args) <= 2:
            result = result.translate(*args)
        elif name == "scale" and 1 <= len(args) <= 2:
            result = result.scale(*args)
        elif name == "matrix" and len(args) == 6:
            result = result.transform(type(transform)(*args))
        elif name == "rotate" and len(args) in (1, 3):
            angle, *center = args
            x, y = center or (0, 0)
            result = result.translate(x, y).rotate(math.radians(angle)).translate(-x, -y)
        else:
            raise ValueError(f"unsupported SVG transform: {name}")
    return result


def _parse_path(data: str) -> list[PathPoints]:
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.svgLib.path import parse_path

    pen = RecordingPen()
    parse_path(data, pen)
    paths: list[PathPoints] = []
    current: PathPoints = []
    for command, args in pen.value:
        if command == "moveTo":
            if current:
                paths.append(current)
            current = [args[0]]
        elif command == "lineTo":
            current.append(args[0])
        elif command in {"curveTo", "qCurveTo"}:
            current.extend(_bezier(current[-1], *args))
        elif command == "closePath":
            if current and current[0] != current[-1]:
                current.append(current[0])
        elif command != "endPath":
            raise ValueError(f"unsupported parsed SVG command: {command}")
    if current:
        paths.append(current)
    return paths


def _shape(node, name: str) -> list[PathPoints]:
    def number(key: str) -> float:
        value = float(node.get(key, "0"))
        if not math.isfinite(value):
            raise ValueError("non-finite SVG geometry")
        return value

    if name == "path":
        return _parse_path(node.get("d", ""))
    if name == "line":
        return [[(number("x1"), number("y1")), (number("x2"), number("y2"))]]
    if name in {"circle", "ellipse"}:
        x, y = number("cx"), number("cy")
        rx, ry = (number("r"), number("r")) if name == "circle" else (number("rx"), number("ry"))
        if min(rx, ry) <= 0:
            return []
        loop = [(x + rx * math.cos(j * math.tau / 40), y + ry * math.sin(j * math.tau / 40)) for j in range(40)]
        return [loop + [loop[0]]]
    if name == "rect":
        x, y, w, h = (number(key) for key in ("x", "y", "width", "height"))
        if min(w, h) <= 0:
            return []
        return [[(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]]
    coords = _numbers(node.get("points", ""))
    points = list(zip(coords[::2], coords[1::2], strict=True))
    if name == "polygon" and points:
        points.append(points[0])
    return [points] if points else []


def model_svg_to_paths(svg: str, *, target_cm: float = 6.0) -> list[PathPoints]:
    """Reduce bounded SVG to cm polylines. References and executable elements are refused."""
    from fontTools.misc.transform import Identity

    if len(svg) > 32768 or "<!" in svg:
        raise ValueError("unsupported SVG markup")
    try:
        root = ElementTree.fromstring(svg)
    except ElementTree.ParseError as exc:
        raise ValueError(f"invalid SVG: {exc}") from exc
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError("SVG root missing")
    strokes = []
    pending = [(root, Identity)]
    while pending:
        node, inherited = pending.pop()
        name = node.tag.rsplit("}", 1)[-1]
        if name in _IGNORED:
            continue
        if name not in _SHAPES | {"svg", "g"}:
            raise ValueError(f"unsupported SVG element: {name}")
        if any(key.rsplit("}", 1)[-1].lower().startswith(("on", "href")) for key in node.attrib):
            raise ValueError("unsupported SVG attribute")
        if node.get("display") == "none":
            continue
        transform = _transform(node.get("transform", ""), inherited)
        if name in {"svg", "g"}:
            pending.extend((child, transform) for child in reversed(node))
            continue
        if node.get("stroke", "none") == "none" and node.get("fill", "").lower() in {"white", "#fff", "#ffffff", "none"}:
            continue
        strokes.extend([transform.transformPoint(point) for point in path] for path in _shape(node, name))
    if not strokes or not all(math.isfinite(coord) for stroke in strokes for point in stroke for coord in point):
        raise ValueError("no valid SVG geometry")
    return fit_drawing_to_cm(strokes, target_cm)
