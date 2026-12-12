from pathlib import Path

import pytest

from quincy_formats import parse_ias, validate_sd_image
from quincy_studio.authoring.quincydraw import FakeModel
from quincy_studio.packaging.quincy_pkg import unpack
from tests.test_authoring_service import FakeSynth, _minimal_base_card


def test_generated_lesson_exports_robot_cards_and_printable_material(tmp_path):
    pytest.importorskip("reportlab")
    pytest.importorskip("qrcode")
    from quincy_studio.authoring.lesson import export_lesson, generate_lesson

    base = tmp_path / "base"
    _minimal_base_card(base)
    lesson = generate_lesson("Lesné zvieratá", age=5, minutes=10, model=FakeModel())
    assert [activity.title for activity in lesson.activities] == ["veverica", "sova"]
    assert len(lesson.project.lesson_specs) == 3

    dest = tmp_path / "nová lekcia"
    result = export_lesson(lesson, dest, synth=FakeSynth(), base_card=base)
    assert result.root == dest
    assert result.worksheet.read_bytes().startswith(b"%PDF-")
    assert result.coloring.read_bytes().startswith(b"%PDF-")
    package = unpack(result.package)
    assert package.verify_integrity()
    assert [project.card_folder for project in package.projects()] == [
        lesson.project.card_folder, *(activity.card.card_folder for activity in lesson.activities),
    ]
    assert {"pracovny-list.pdf", "omalovanky.pdf"} <= {Path(name).name for name in package.names()}
    assert not any(name.startswith("Effects/") for name in package.names())
    assert validate_sd_image(result.sd_root).ok
    program = parse_ias(result.sd_root / lesson.project.card_folder / "01.ias")
    assert sum(op.op == "C" for line in program.lines for op in line.instructions) == 3
    assert len(list(result.sd_root.glob("*/01.ias"))) == 3


def test_lesson_validates_settings_and_keeps_existing_export(tmp_path):
    from quincy_studio.authoring.lesson import export_lesson, generate_lesson

    with pytest.raises(ValueError, match="age"):
        generate_lesson("mačka", age=2, minutes=5, model=FakeModel())
    with pytest.raises(ValueError, match="topic"):
        generate_lesson("neznáma vec", age=5, minutes=5, model=FakeModel())
    lesson = generate_lesson("mačka", age=8, minutes=5, model=FakeModel())
    marker = tmp_path / "existing.txt"
    marker.write_text("ponechať", encoding="utf-8")
    with pytest.raises(FileExistsError):
        export_lesson(lesson, tmp_path, synth=FakeSynth())
    assert list(tmp_path.iterdir()) == [marker]


@pytest.mark.parametrize("raced", [False, True])
def test_windows_lesson_publish_renames_without_replacing_a_directory(tmp_path, monkeypatch, raced):
    pytest.importorskip("reportlab")
    pytest.importorskip("qrcode")
    from quincy_studio.authoring import lesson as authoring

    project = authoring.generate_lesson("mačka", age=5, minutes=5, model=FakeModel())
    destination = tmp_path / "lekcia"
    path_rename = Path.rename
    path_replace = Path.replace

    def rename_as_on_windows(source, target):
        if target == destination:
            if raced:
                destination.mkdir()
            if destination.exists():
                raise FileExistsError(destination)
        return path_rename(source, target)

    def replace_as_on_windows(source, target):
        if target == destination and destination.is_dir():
            raise PermissionError("Windows cannot replace an existing directory")
        return path_replace(source, target)

    monkeypatch.setattr(authoring, "platform", "win32", raising=False)
    monkeypatch.setattr(Path, "rename", rename_as_on_windows)
    monkeypatch.setattr(Path, "replace", replace_as_on_windows)
    if raced:
        with pytest.raises(FileExistsError):
            authoring.export_lesson(project, destination, synth=FakeSynth())
        assert destination.is_dir() and not list(destination.iterdir())
    else:
        result = authoring.export_lesson(project, destination, synth=FakeSynth())
        assert result.package.is_file()
        assert result.worksheet.is_file()
        assert result.coloring.is_file()


def test_lesson_export_does_not_publish_when_sd_manifest_fails(tmp_path, monkeypatch):
    from quincy_formats import WriteReport
    from quincy_studio.authoring import lesson as authoring
    from quincy_studio.packaging.builder import ContentValidationError

    base = tmp_path / "base"
    _minimal_base_card(base)
    destination = tmp_path / "nová lekcia"
    lesson = authoring.generate_lesson("mačka", age=5, minutes=5, model=FakeModel())
    monkeypatch.setattr(authoring, "build_complete_sd_image", lambda *a, **k: WriteReport((), (), None, False, ()))
    with pytest.raises(ContentValidationError):
        authoring.export_lesson(lesson, destination, synth=FakeSynth(), base_card=base)
    assert not destination.exists()
