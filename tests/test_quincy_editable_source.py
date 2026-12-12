import hashlib
import json
import zipfile

import pytest

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment
from quincy_studio.authoring.service import approve_project_audio
from quincy_studio.content.build import build_content, plan_content
from quincy_studio.content.models import ContentCategory, ContentProject, LessonSpec, QuizSpec, StepSpec, StoryBranch
from quincy_studio.packaging.quincy_pkg import PackageIntegrityError, pack, unpack
from tests.test_authoring_service import FakeSynth


SOURCE_NAME = "source/projects.v1.json"


@pytest.fixture
def staged_project(tmp_path):
    segment = PmdSegment((PmdPoint(60.25, 120.5), PmdPoint(70.5, 130.75)))
    drawing = PmdDrawing(str(tmp_path / "private-drawing.pmd"), (segment,))
    lesson = LessonSpec(
        "Začíname kresliť.", (StepSpec("Obkresli čiaru.", drawing), StepSpec(None, segment)),
        (QuizSpec("a", "Čo kreslíme?", "Správne.", "Pozri sem.", "Skús znova."),),
        (StoryBranch("a", "Ďalej", "Next", 1),), drawing,
    )
    project = ContentProject("sk", ContentCategory.DRAWING, "kat0001", "Mačka", "Cat", (lesson,))
    staged = build_content(project, approved_clips=approve_project_audio(project, FakeSynth()), staging_root=tmp_path / "stage")
    return project, staged.staging_root


def test_pack_roundtrips_editable_project_and_rebuilds_staged_content(staged_project, tmp_path):
    project, staged = staged_project
    package = unpack(pack(staged, tmp_path / "editable.quincy", title=project.title_sk, projects=(project,)))
    assert package.verify_integrity()
    assert SOURCE_NAME in package.names()
    restored, = package.projects()
    assert (restored.title_sk, restored.title_en, restored.card_folder) == ("Mačka", "Cat", "kat0001")
    lesson, = restored.lesson_specs
    assert lesson.steps[0].drawing.source is None
    assert lesson.steps[0].drawing.segments[0].points[0] == PmdPoint(60.25, 120.5)
    assert isinstance(lesson.steps[1].drawing, PmdSegment)
    assert lesson.quizzes[0].prompt_sk == "Čo kreslíme?"
    assert lesson.branches[0].label_en == "Next"
    doc = package.editable_source()
    assert b"private-drawing.pmd" not in doc
    assert "kat0001/L0Q0P.snd" in json.loads(doc)["projects"][0]["audio_paths"]
    assert plan_content(restored).audio_texts == plan_content(project).audio_texts
    rebuilt = build_content(restored, approved_clips=approve_project_audio(restored, FakeSynth()), staging_root=tmp_path / "rebuilt")
    for path in staged.rglob("*"):
        if path.is_file():
            assert (rebuilt.staging_root / path.relative_to(staged)).read_bytes() == path.read_bytes()


def test_old_archive_without_source_keeps_its_original_behavior(staged_project, tmp_path):
    project, staged = staged_project
    package = unpack(pack(staged, tmp_path / "old.quincy", title=project.title_sk, version="0.9"))
    assert package.verify_integrity()
    assert package.projects() == ()
    assert package.editable_source() is None
    assert SOURCE_NAME not in package.names()


def _rewrite_archive(original, path, modify_source, *, update_hash):
    with zipfile.ZipFile(original) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    payload = json.loads(files[SOURCE_NAME])
    modify_source(payload)
    files[SOURCE_NAME] = json.dumps(payload).encode("utf-8")
    if update_hash:
        digests = json.loads(files["integrity.sha256"])
        digests[SOURCE_NAME] = hashlib.sha256(files[SOURCE_NAME]).hexdigest()
        files["integrity.sha256"] = json.dumps(digests).encode("utf-8")
    with zipfile.ZipFile(path, "w") as archive:
        for name, contents in files.items():
            archive.writestr(name, contents)
    return unpack(path)


def test_import_rejects_modified_source_even_before_rebuilding(staged_project, tmp_path):
    project, staged = staged_project
    package = pack(staged, tmp_path / "editable.quincy", title=project.title_sk, projects=(project,))
    edited = _rewrite_archive(package, tmp_path / "changed.quincy", lambda doc: doc.update(version=2), update_hash=False)
    with pytest.raises(PackageIntegrityError, match="integrity"):
        edited.projects()


def test_import_rejects_source_that_does_not_match_the_packaged_drawings(staged_project, tmp_path):
    project, staged = staged_project
    package = pack(staged, tmp_path / "editable.quincy", title=project.title_sk, projects=(project,))

    def change_drawing(doc):
        doc["projects"][0]["lessons"][0]["steps"][0]["drawing"]["segments"][0][0][0] = 100

    changed = _rewrite_archive(package, tmp_path / "wrong.quincy", change_drawing, update_hash=True)
    assert changed.verify_integrity()
    with pytest.raises(PackageIntegrityError, match="L0D0.pmd"):
        changed.projects()


def test_import_refuses_a_source_with_external_drawing_reference(staged_project, tmp_path):
    project, staged = staged_project
    package = pack(staged, tmp_path / "editable.quincy", title=project.title_sk, projects=(project,))

    def change_drawing(doc):
        doc["projects"][0]["lessons"][0]["steps"][0]["drawing"] = {"path": str(tmp_path / "unrelated.pmd")}

    changed = _rewrite_archive(package, tmp_path / "wrong.quincy", change_drawing, update_hash=True)
    with pytest.raises(PackageIntegrityError, match="drawing"):
        changed.projects()


def test_cli_extracts_verified_source_without_replacing_files(staged_project, tmp_path, capsys):
    from quincy_studio.cli import main

    project, staged = staged_project
    src = pack(staged, tmp_path / "editable.quincy", title=project.title_sk, projects=(project,))
    assert main(["quincy-source", str(src)]) == 0
    assert json.loads(capsys.readouterr().out)["projects"][0]["title_sk"] == "Mačka"
    dest = tmp_path / "editable.json"
    assert main(["quincy-source", str(src), "--output", str(dest)]) == 0
    assert main(["quincy-source", str(src), "--output", str(dest)]) == 1
    assert dest.read_bytes() == unpack(src).editable_source()


def test_extracted_source_can_be_edited_and_decoded_offline(staged_project, tmp_path):
    from quincy_studio.packaging.quincy_source import decode_projects

    project, staged = staged_project
    package = unpack(pack(staged, tmp_path / "editable.quincy", title=project.title_sk, projects=(project,)))
    source = json.loads(package.editable_source())
    source["projects"][0]["title_sk"] = "Kreslenie mačky"
    data = json.dumps(source, ensure_ascii=False)
    restored, = decode_projects(data.encode("utf-8"))
    assert plan_content(restored).audio_texts["/kat0001/S00.snd"] == "Kreslenie mačky"
    with pytest.raises(ValueError, match="editable source"):
        decode_projects(data.encode("utf-16"))
