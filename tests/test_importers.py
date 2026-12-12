"""TDD tests: SVG/raster import into cm polylines and cm points into PMD.

Fixtures are generated in-memory (no verbatim SD content, no binary blobs).
Heavy image libraries are imported lazily by the implementation; these tests
import them locally only where a synthetic image must be produced.
"""

from __future__ import annotations

import builtins
import math
from pathlib import Path

import pytest

from quincy_formats import PmdDrawing, parse_pmd, serialize_pmd
from quincy_formats.errors import UnreachablePointError
from quincy_formats.kinematics import angles_to_coord, coord_to_angles_lut
from quincy_studio.importers.trace_to_pmd import paths_to_pmd
from quincy_studio.importers.vectorize import CANVAS_WIDTH_CM, load_paths

# Reachable sample points in cm (origin between motors, +y down). The canvas
# band is provisional and HARDWARE_VALIDATION_PENDING.
REACHABLE = [(0.0, 13.0), (0.0, 14.0), (0.0, 15.0)]


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _assert_in_canvas(points: list[tuple[float, float]]) -> None:
    assert points, "expected at least one point"
    for x, y in points:
        assert math.isfinite(x) and math.isfinite(y)
        assert -CANVAS_WIDTH_CM / 2 - 1e-6 <= x <= CANVAS_WIDTH_CM / 2 + 1e-6
        assert 8.9 <= y <= 21.1


# --- SVG parsing ---------------------------------------------------------


def test_load_paths_svg_simple_polyline_returns_closed_cm_path(tmp_path: Path):
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><path d="M0 0 L100 0 L100 100 L0 100 Z"/></svg>'
    paths = load_paths(_write(tmp_path, "square.svg", svg))

    assert len(paths) == 1
    assert len(paths[0]) == 5  # M + three L + the Z closing point
    _assert_in_canvas(paths[0])
    assert paths[0][0] == paths[0][-1], "Z must close the polyline"


def test_load_paths_svg_relative_and_hv_commands_are_supported(tmp_path: Path):
    svg = '<svg width="100" height="100" viewBox="0 0 100 100"><path d="M10 10 h80 v80 H10 V10"/></svg>'
    paths = load_paths(_write(tmp_path, "hv.svg", svg))

    assert len(paths) == 1
    assert len(paths[0]) == 5
    assert paths[0][0] == paths[0][-1]
    _assert_in_canvas(paths[0])


def test_load_paths_svg_curves_are_sampled_into_polylines(tmp_path: Path):
    svg = (
        '<svg width="100" height="100" viewBox="0 0 100 100">'
        '<path d="M0 50 Q50 0 100 50"/>'
        '<path d="M0 50 C25 0 75 0 100 50"/>'
        "</svg>"
    )
    paths = load_paths(_write(tmp_path, "curves.svg", svg))

    assert len(paths) == 2
    for path in paths:
        assert len(path) >= 5, "curve must be sampled into several line segments"
        _assert_in_canvas(path)


def test_load_paths_svg_multiple_paths_return_separate_polylines(tmp_path: Path):
    svg = (
        '<svg viewBox="0 0 100 100">'
        '<path d="M10 10 L90 10"/>'
        '<path d="M10 90 L90 90"/>'
        "</svg>"
    )
    paths = load_paths(_write(tmp_path, "two.svg", svg))

    assert len(paths) == 2
    assert all(len(path) == 2 for path in paths)


def test_load_paths_svg_without_viewbox_uses_path_bounds(tmp_path: Path):
    svg = '<svg><path d="M10 10 L90 10 L90 90"/></svg>'
    paths = load_paths(_write(tmp_path, "nobox.svg", svg))

    assert paths[0][0] == pytest.approx((-CANVAS_WIDTH_CM / 2, 9.0))
    assert paths[0][-1] == pytest.approx((CANVAS_WIDTH_CM / 2, 21.0))


def test_load_paths_svg_without_paths_returns_empty_list(tmp_path: Path):
    assert load_paths(_write(tmp_path, "empty.svg", "<svg></svg>")) == []


def test_load_paths_svg_invalid_utf8_raises_value_error(tmp_path: Path):
    path = tmp_path / "binary.svg"
    path.write_bytes(b"\xff\xfe<svg>")

    with pytest.raises(ValueError, match="binary.svg") as excinfo:
        load_paths(path)
    assert "UTF-8" in str(excinfo.value)


def test_load_paths_raster_corrupt_image_raises_value_error(tmp_path: Path):
    path = tmp_path / "corrupt.png"
    path.write_bytes(b"not an image")

    with pytest.raises(ValueError, match="corrupt.png") as excinfo:
        load_paths(path)
    assert "cannot read raster image" in str(excinfo.value)


def test_load_paths_svg_invalid_command_raises_value_error_with_context(tmp_path: Path):
    path = _write(tmp_path, "bad.svg", '<svg viewBox="0 0 10 10"><path d="M0 0 X5 5"/></svg>')

    with pytest.raises(ValueError, match="bad.svg") as excinfo:
        load_paths(path)
    assert "X" in str(excinfo.value)


def test_load_paths_unsupported_extension_raises_value_error(tmp_path: Path):
    path = _write(tmp_path, "notes.txt", "not an image")

    with pytest.raises(ValueError, match="notes.txt") as excinfo:
        load_paths(path)
    assert ".txt" in str(excinfo.value)


def test_load_paths_missing_file_raises_file_not_found(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        load_paths(tmp_path / "absent.svg")


# --- PNG / JPEG ----------------------------------------------------------


def _ink_square(tmp_path: Path, name: str, *, fmt: str) -> Path:
    from PIL import Image, ImageDraw

    image = Image.new("L", (64, 64), color=255)
    ImageDraw.Draw(image).rectangle((8, 8, 55, 55), fill=0)
    path = tmp_path / name
    image.save(path, format=fmt, **({"quality": 95} if fmt == "JPEG" else {}))
    return path


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_load_paths_raster_threshold_finds_square_contour(tmp_path: Path, fmt: str):
    suffix = ".png" if fmt == "PNG" else ".jpg"
    paths = load_paths(_ink_square(tmp_path, "square" + suffix, fmt=fmt))

    assert len(paths) >= 1
    assert len(paths[0]) >= 4, "square contour must have at least four vertices"
    _assert_in_canvas(paths[0])


def test_load_paths_raster_blank_image_returns_no_paths(tmp_path: Path):
    from PIL import Image

    path = tmp_path / "blank.png"
    Image.new("L", (32, 32), color=255).save(path, format="PNG")

    assert load_paths(path) == []


def test_import_robot_drawing_corrects_shaded_jpeg_and_previews_valid_pmd(tmp_path):
    import numpy as np
    from PIL import Image, ImageDraw

    from quincy_studio.authoring.validation import validate_drawing
    from quincy_studio.importers.vectorize import compile_robot_drawing, import_robot_drawing

    gradients = np.tile(np.linspace(155, 250, 320, dtype=np.uint8), (240, 1))
    image = Image.fromarray(gradients)
    ImageDraw.Draw(image).line([(95, 155), (160, 62), (224, 155), (95, 155)], fill=105, width=5)
    source = tmp_path / "shaded-paper.jpg"
    image.save(source, quality=90)

    strokes = import_robot_drawing(source)
    assert 1 <= len(strokes) <= 5
    assert validate_drawing(strokes) == []
    drawing = compile_robot_drawing(strokes)
    result = parse_pmd(serialize_pmd(drawing))
    assert len(result.segments) == len(strokes)
    assert sum(len(segment.points) for segment in result.segments) == sum(map(len, strokes))


def test_subject_outline_preserves_a_subject_close_to_the_photo_edge(tmp_path):
    from PIL import Image, ImageDraw

    from quincy_studio.importers.vectorize import compile_robot_drawing, import_robot_drawing

    photo = Image.new("RGB", (200, 240), "white")
    ImageDraw.Draw(photo).ellipse((41, 5, 159, 235), fill=(146, 28, 21))
    source = tmp_path / "close-subject.jpg"
    photo.save(source, quality=95)

    strokes = import_robot_drawing(source, subject_outline=True)
    assert len(strokes) == 1
    assert strokes[0][0] == strokes[0][-1]
    xs, ys = zip(*strokes[0], strict=True)
    aspect = (max(xs) - min(xs)) / (max(ys) - min(ys))
    assert aspect == pytest.approx(118 / 230, abs=0.015)
    assert len(compile_robot_drawing(strokes).segments) == 1


def test_import_robot_drawing_handles_alpha_and_rejects_empty_or_invalid_export(tmp_path):
    from PIL import Image, ImageDraw

    from quincy_studio.importers.vectorize import compile_robot_drawing, import_robot_drawing

    image = Image.new("RGBA", (180, 160), (0, 0, 0, 0))
    source = tmp_path / "transparent.png"
    image.save(source)
    with pytest.raises(ValueError, match="drawing"):
        import_robot_drawing(source)
    ImageDraw.Draw(image).line([(45, 50), (100, 100), (155, 50)], fill=(0, 0, 0, 255), width=4)
    image.save(source)
    assert import_robot_drawing(source)
    with pytest.raises(ValueError, match="OUT_OF_BOUNDS"):
        compile_robot_drawing([[(-5.0, 13.0), (1.0, 14.0)]])


def test_import_robot_drawing_joins_lines_at_shared_junctions(tmp_path):
    from PIL import Image, ImageDraw

    from quincy_studio.importers.vectorize import compile_robot_drawing, import_robot_drawing

    image = Image.new("L", (320, 320), "white")
    pen = ImageDraw.Draw(image)
    pen.line([(30, 155), (280, 155)], fill=0, width=3)
    for i in range(30):
        x = 35 + 8 * i
        tip = (x + 8, 215) if i % 2 else (x - 8, 90)
        pen.line([(x, 155), tip], fill=0, width=2)
    filename = tmp_path / "branching.png"
    image.save(filename)
    drawing = compile_robot_drawing(import_robot_drawing(filename))
    assert 20 <= len(drawing.segments) <= 50


def _block_import(monkeypatch: pytest.MonkeyPatch, blocked: str) -> None:
    real_import = builtins.__import__

    def blocking_import(name: str, *args: object, **kwargs: object) -> object:
        if name == blocked or name.startswith(blocked + "."):
            raise ImportError(f"simulated missing {blocked}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocking_import)


def test_load_paths_png_without_pillow_raises_contextual_import_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = _ink_square(tmp_path, "square.png", fmt="PNG")
    _block_import(monkeypatch, "PIL")

    with pytest.raises(ImportError, match="Pillow") as excinfo:
        load_paths(path)
    assert "square.png" in str(excinfo.value)


def test_load_paths_png_without_opencv_raises_contextual_import_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = _ink_square(tmp_path, "square.png", fmt="PNG")
    _block_import(monkeypatch, "cv2")

    with pytest.raises(ImportError, match="OpenCV") as excinfo:
        load_paths(path)
    assert "square.png" in str(excinfo.value)


# --- cm points -> PMD ----------------------------------------------------

from quincy_studio.importers import trace_to_pmd  # noqa: E402


def test_paths_to_pmd_single_polyline_returns_one_segment_with_valid_angles():
    drawing = paths_to_pmd([REACHABLE])

    assert isinstance(drawing, PmdDrawing)
    assert len(drawing.segments) == 1
    assert len(drawing.segments[0].points) == 3
    for point in drawing.segments[0].points:
        assert 10.0 <= point.left_angle_deg <= 110.0
        assert 70.0 <= point.right_angle_deg <= 170.0


def test_paths_to_pmd_multiple_polylines_return_matching_segments():
    drawing = paths_to_pmd([REACHABLE, REACHABLE[:2]])

    assert [len(segment.points) for segment in drawing.segments] == [3, 2]


def test_paths_to_pmd_unreachable_points_are_skipped():
    drawing = paths_to_pmd([[(0.0, 0.0), REACHABLE[0], (1000.0, 1000.0), REACHABLE[1]]])

    assert len(drawing.segments) == 1
    assert len(drawing.segments[0].points) == 2


def test_paths_to_pmd_all_unreachable_path_is_omitted():
    assert paths_to_pmd([[(0.0, 0.0), (1000.0, 1000.0)]]).segments == ()


def test_paths_to_pmd_empty_paths_returns_empty_drawing():
    assert paths_to_pmd([]).segments == ()


def test_paths_to_pmd_scale_cm_calibrates_coordinates():
    assert paths_to_pmd([REACHABLE]).segments  # default keeps cm points reachable
    # Doubling the cm coordinates pushes the points outside the motor domain.
    assert paths_to_pmd([REACHABLE], scale_cm=2.0).segments == ()


@pytest.mark.parametrize("scale", [0, -1.0, True, "2"])
def test_paths_to_pmd_invalid_scale_raises_value_error(scale: object):
    with pytest.raises(ValueError, match="scale_cm"):
        paths_to_pmd([REACHABLE], scale_cm=scale)  # type: ignore[arg-type]


def test_paths_to_pmd_serialize_parse_roundtrip_preserves_points():
    drawing = paths_to_pmd([REACHABLE, REACHABLE[:2]])
    parsed = parse_pmd(serialize_pmd(drawing))

    assert [len(s.points) for s in parsed.segments] == [3, 2]
    for original, copy in zip(drawing.segments[0].points, parsed.segments[0].points):
        assert copy.left_angle_deg == pytest.approx(original.left_angle_deg, abs=1e-5)
        assert copy.right_angle_deg == pytest.approx(original.right_angle_deg, abs=1e-5)


def test_paths_to_pmd_uses_lut_inverse_not_bruteforce(monkeypatch: pytest.MonkeyPatch):
    calls: list[tuple[float, float]] = []
    real = trace_to_pmd.coord_to_angles_lut

    def spy(x_cm: float, y_cm: float, *args: object, **kwargs: object):
        calls.append((x_cm, y_cm))
        return real(x_cm, y_cm, *args, **kwargs)

    monkeypatch.setattr(trace_to_pmd, "coord_to_angles_lut", spy)
    paths_to_pmd([REACHABLE])

    assert len(calls) == len(REACHABLE)
    for (x, y), point in zip(calls, REACHABLE):
        assert (x, y) == point
    assert coord_to_angles_lut(*REACHABLE[0])[0] == pytest.approx(
        real(*REACHABLE[0])[0]
    )


def test_paths_to_pmd_preserves_positions_within_a_millimetre():
    requested = [(3.013, 14.023), (3.15, 14.15), (0.50, 11.125)]
    drawing = parse_pmd(serialize_pmd(paths_to_pmd([requested])))
    actual = [angles_to_coord(point.left_angle_deg, point.right_angle_deg) for point in drawing.segments[0].points]
    for expected, decoded in zip(requested, actual, strict=True):
        assert math.dist(expected, decoded) < 0.1


def test_paths_to_pmd_positions_curve_points_within_existing_angle_grid():
    requested = [(2.14 + index * 0.247, 12.19 + index * 0.271) for index in range(10)]
    drawing = parse_pmd(serialize_pmd(paths_to_pmd([requested])))

    for location, point in zip(requested, drawing.segments[0].points, strict=True):
        assert math.dist(location, angles_to_coord(point.left_angle_deg, point.right_angle_deg)) < 0.025
        assert point.left_angle_deg / 0.2 == pytest.approx(round(point.left_angle_deg / 0.2), abs=1e-4)
        assert point.right_angle_deg / 0.2 == pytest.approx(round(point.right_angle_deg / 0.2), abs=1e-4)


def test_import_png_to_pmd_end_to_end_produces_reachable_segments(tmp_path: Path):
    paths = load_paths(_ink_square(tmp_path, "square.png", fmt="PNG"))
    drawing = paths_to_pmd(paths)

    assert drawing.segments, "vectorized square should yield at least one reachable stroke"
    assert all(segment.points for segment in drawing.segments)


def test_paths_to_pmd_reports_unreachable_without_raising():
    # Contract: unreachable points are a warning-level condition in the GUI,
    # never an exception escaping the import pipeline.
    try:
        drawing = paths_to_pmd([[(1000.0, 1000.0)]])
    except UnreachablePointError as exc:  # pragma: no cover - regression guard
        pytest.fail(f"unreachable point escaped as an exception: {exc}")
    assert drawing.segments == ()
