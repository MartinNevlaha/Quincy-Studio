from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from quincy_formats.pmd import parse_pmd, serialize_pmd
from quincy_studio.ai.dataset import decode_pmd_to_strokes
from quincy_studio.ai import flux_drawing
from quincy_studio.authoring.nlp import match_category
from quincy_studio.authoring.validation import validate_drawing
from quincy_studio.importers.trace_to_pmd import paths_to_pmd


def install_fake_bundle(root):
    executable = root / "bin" / "sd-cli"
    executable.parent.mkdir()
    executable.touch(mode=0o755)
    for name in ("flux-2-klein-4b-q4_0.gguf", "Qwen3-4B-Q4_K_S.gguf", "flux2-vae.safetensors"):
        (root / name).touch()
    return executable


def test_flux_drawing_model_generates_new_robot_paths_offline(tmp_path, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    executable = install_fake_bundle(tmp_path)
    generated = []

    def run(command, **kwargs):
        assert command[0] == str(executable)
        assert command[command.index("--backend") + 1] == "cpu"
        assert "bicycle" in command[command.index("-p") + 1]
        assert command[command.index("-s") + 1] == "50"
        image = np.full((384, 384), 255, dtype=np.uint8)
        cv2.circle(image, (95, 220), 65, 0, 7)
        cv2.circle(image, (285, 220), 65, 0, 7)
        path = Path(command[command.index("-o") + 1])
        assert cv2.imwrite(str(path), image)
        generated.append(path)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(flux_drawing.subprocess, "run", run)
    model = flux_drawing.FluxDrawingModel(tmp_path)
    drawings = model.generate_drawings(match_category("bicykel").category, count=1, seed=50)
    assert len(drawings) == 1 and len(drawings[0]) == 2
    assert not validate_drawing(drawings[0])
    assert len(generated) == 1 and not generated[0].parent.exists()


def test_flux_drawing_model_maps_timeout_to_drawing_error(tmp_path, monkeypatch):
    install_fake_bundle(tmp_path)

    def run(command, **kwargs):
        raise subprocess.TimeoutExpired(command[0], kwargs["timeout"])

    monkeypatch.setattr(flux_drawing.subprocess, "run", run)
    with pytest.raises(flux_drawing.FluxDrawingError, match="časový limit"):
        flux_drawing.FluxDrawingModel(tmp_path).generate_drawings("bicycle", count=1)


def test_flux_great_wall_prompt_describes_the_building(tmp_path, monkeypatch):
    install_fake_bundle(tmp_path)
    model = flux_drawing.FluxDrawingModel(tmp_path)
    subjects = []

    def capture_subject(subject, seed, target):
        subjects.append(subject)

    monkeypatch.setattr(model, "_generate_outline", capture_subject)
    monkeypatch.setattr(flux_drawing, "_robot_paths", lambda _path: [[(2.0, 13.0), (3.0, 13.0)]])
    model.generate_drawings(match_category("Veľký čínsky múr").category, count=1, seed=53)

    assert len(subjects) == 1
    assert "watchtowers" in subjects[0]
    assert "crenellations" in subjects[0] or "battlement" in subjects[0]


def test_flux_drawing_model_uses_windows_executable(tmp_path, monkeypatch):
    executable = install_fake_bundle(tmp_path).with_suffix(".exe")
    executable.with_suffix("").rename(executable)
    monkeypatch.setattr(sys, "platform", "win32")
    commands = []

    def run(command, **kwargs):
        commands.append(command[0])
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(flux_drawing.subprocess, "run", run)
    model = flux_drawing.FluxDrawingModel(tmp_path)
    model._generate_outline("an apple", 1, tmp_path / "outline.png")
    assert commands == [str(executable)]


def test_flux_drawing_model_retries_when_first_outline_cannot_be_drawn(tmp_path, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    install_fake_bundle(tmp_path)
    seeds = []

    def run(command, **kwargs):
        seeds.append(command[command.index("-s") + 1])
        image = np.full((384, 384), 255, dtype=np.uint8)
        if len(seeds) == 2:
            cv2.circle(image, (192, 192), 85, 0, 7)
        assert cv2.imwrite(command[command.index("-o") + 1], image)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(flux_drawing.subprocess, "run", run)
    drawings = flux_drawing.FluxDrawingModel(tmp_path).generate_drawings("bicycle", count=1, seed=50)
    assert len(drawings) == 1 and not validate_drawing(drawings[0])
    assert len(set(seeds)) == 2


def test_flux_drawing_model_preserves_thin_detail_and_smooth_curve_in_pmd(tmp_path, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    install_fake_bundle(tmp_path)

    def run(command, **kwargs):
        image = np.full((384, 384), 255, dtype=np.uint8)
        cv2.circle(image, (192, 192), 120, 0, 6, cv2.LINE_AA)
        cv2.circle(image, (150, 163), 18, 0, 1, cv2.LINE_AA)
        assert cv2.imwrite(command[command.index("-o") + 1], image)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(flux_drawing.subprocess, "run", run)
    [drawing] = flux_drawing.FluxDrawingModel(tmp_path).generate_drawings("apple", count=1, seed=50)
    encoded = serialize_pmd(paths_to_pmd([[(x + 0.1, y) for x, y in path] for path in drawing]))
    decoded = decode_pmd_to_strokes(parse_pmd(encoded))

    assert len(decoded) == 2
    assert all(path[0] == path[-1] for path in decoded)
    outer = max((np.asarray(path) for path in decoded), key=lambda path: float(np.ptp(path[:, 0])))
    center = (outer.max(axis=0) + outer.min(axis=0)) / 2
    radii = np.linalg.norm(outer - center, axis=1)
    assert radii.std() < 0.025


def test_flux_drawing_model_preserves_dense_details_within_the_stroke_limit(tmp_path, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    install_fake_bundle(tmp_path)
    model = flux_drawing.FluxDrawingModel(tmp_path)

    def generate(_subject, _seed, target):
        image = np.full((384, 384), 255, dtype=np.uint8)
        cv2.rectangle(image, (23, 23), (361, 361), 0, 7)
        for y in range(52, 350, 39):
            for x in range(52, 350, 39):
                cv2.circle(image, (x, y), 8, 125, 2, cv2.LINE_AA)
        assert cv2.imwrite(str(target), image)

    monkeypatch.setattr(model, "_generate_outline", generate)
    [drawing] = model.generate_drawings("square", count=1, seed=50)

    assert 40 <= len(drawing) <= 50
    assert not validate_drawing(drawing)


def test_flux_batches_four_variants_on_chosen_vulkan_device(tmp_path, monkeypatch):
    install_fake_bundle(tmp_path)
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        if "--list-devices" in command:
            return subprocess.CompletedProcess(command, 0, stdout="CPU\tIntel\nVulkan0\tllvmpipe\nVulkan1\tNVIDIA\n")
        assert command[command.index("--batch-count") + 1] == "4"
        assert command[command.index("--backend") + 1] == "vulkan1"
        assert command[command.index("--auto-fit") + 1] == "off"
        target = Path(command[command.index("-o") + 1])
        for i in range(4):
            target.with_name(f"batch_{i}.png").touch()
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(flux_drawing.subprocess, "run", run)
    monkeypatch.setattr(flux_drawing, "_robot_paths", lambda path: [[(1, 13), (2, 14)]])
    assert flux_drawing.gpu_devices(tmp_path) == {"vulkan1": "NVIDIA"}
    model = flux_drawing.FluxDrawingModel(tmp_path, backend="vulkan1")
    assert len(model.generate_drawings("dog", count=4)) == 4
    assert len(calls) == 2


def test_solid_features_keep_outlines_and_pen_route_avoids_empty_travel(tmp_path):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    from quincy_studio.authoring.projects import _robot_drawing

    raster = np.full((512, 512), 255, dtype=np.uint8)
    cv2.circle(raster, (256, 256), 45, 0, -1)
    target = tmp_path / "outline.png"
    assert cv2.imwrite(str(target), raster)
    [nose] = flux_drawing._robot_paths(target)
    assert len(nose) > 8 and nose[0] == nose[-1]
    drawing = _robot_drawing([[(1, 13), (1, 13), (2, 13)], [(5, 14), (4, 14)], [(3, 13), (2.1, 13)]])
    paths = decode_pmd_to_strokes(drawing)
    assert len(paths) == 3 and abs(paths[1][0][0] - 2.1) < .05
    assert all(0 < np.linalg.norm(np.subtract(a, b)) < .16 for line in paths for a, b in zip(line, line[1:]))
