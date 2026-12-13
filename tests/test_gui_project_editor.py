import os
from threading import Event
from time import monotonic, sleep
from zipfile import ZipFile

import pytest

from quincy_formats import PmdDrawing, PmdPoint, PmdSegment, parse_ias
from quincy_formats.snd import pcm16_to_snd
from quincy_studio.audio import AudioBuffer
from quincy_studio.content.build import plan_content
from quincy_studio.content.models import ContentProject, LessonSpec, QuizSpec, StepSpec, StoryBranch
from quincy_studio.packaging.quincy_pkg import pack, unpack

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QTreeWidget,
)
from PySide6.QtTest import QTest


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def project_archive(tmp_path, request):
    from quincy_formats import serialize_ias, serialize_pmd

    shared = getattr(request, "param", False)
    segments = (PmdSegment((PmdPoint(60, 120), PmdPoint(70, 130))),)
    if shared:
        segments += (PmdSegment((PmdPoint(62, 122), PmdPoint(72, 132))),)
    drawing = PmdDrawing(None, segments)
    lesson = LessonSpec(
        "Úvod.", (StepSpec("Kresli.", drawing),),
        (QuizSpec("a", "Otázka?", "Správne.", "Tip.", None if shared else "Chyba."),),
        (StoryBranch("a", "Ďalej", "Next", 1),), drawing,
    )
    cards = (
        ContentProject("sk", "drawing", "mac0001", "Mačka", "Cat", (lesson,)),
        ContentProject("sk", "drawing", "pes0001", "Pes", "Dog", (lesson,)),
    )
    stage = tmp_path / "stage"

    def write(path, data):
        target = stage / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    for card in cards:
        plan = plan_content(card)
        write(f"{card.card_folder}/01.ias", serialize_ias(plan.program).encode())
        for path, drawing in plan.drawings.items():
            write(path, serialize_pmd(drawing))
        for path in plan.audio_texts:
            write(path, b"\x05\x00" * 10)
    write("Version.txt", b"117\n")
    write("mac0001/list.pdf", b"%PDF-1.7 worksheet")
    license = {"license": "test terms", "provenance": "original"}
    path = pack(stage, tmp_path / "cards.quincy", title="Zvieratá", license=license, projects=cards)
    return path, cards, license


class Speech:
    replacements = {"Nová otázka?": b"\x11\x00" * 12, "Nový tip.": b"\x16\x00" * 12}

    def synthesize(self, text, *, voice, language):
        assert language == "sk"
        return AudioBuffer(self.replacements[text], 16000, sample_width=2)


def _wait_for_save(editor):
    deadline = monotonic() + 5
    while not editor.isEnabled() and monotonic() < deadline:
        sleep(0.01)
        QApplication.processEvents()
    assert editor.isEnabled()


def test_project_editor_saves_edited_quiz_and_preserves_package_assets(application, project_archive, tmp_path):
    from quincy_studio.gui.project_editor import build_project_editor

    original, projects, license = project_archive
    editor = build_project_editor(synthesizer=Speech())
    try:
        assert editor.load_package(original)
        cards = editor.findChild(QComboBox, "projectCard")
        tree = editor.findChild(QTreeWidget, "projectTree")
        assert [cards.itemData(index) for index in range(cards.count())] == ["mac0001", "pes0001"]
        lesson = tree.topLevelItem(0).child(0)
        tree.setCurrentItem(lesson.child(1))
        editor.findChild(QPlainTextEdit, "projectQuizPrompt").setPlainText("Nová otázka?")
        editor.findChild(QLineEdit, "projectQuizAnswer").setText("b")
        cards.setCurrentIndex(1)
        assert editor.findChild(QLineEdit, "projectTitleSlovak").text() == "Pes"

        path = tmp_path / "updated.quincy"
        assert editor.save_package(path)
        updated = unpack(path)
        assert updated.license == license
        assert updated.verify_integrity()
        first, second = updated.projects()
        assert second == projects[1]
        assert first.lesson_specs[0].branches == projects[0].lesson_specs[0].branches
        assert first.lesson_specs[0].steps == projects[0].lesson_specs[0].steps
        assert first.lesson_specs[0].quizzes[0].prompt_sk == "Nová otázka?"
        with ZipFile(path) as archive, ZipFile(original) as before:
            program = parse_ias(archive.read("mac0001/01.ias"))
            assert [op.arg for line in program.lines for op in line.instructions if op.op == "C"] == ["b"]
            assert archive.read("mac0001/L0Q0P.snd") == pcm16_to_snd(Speech.replacements["Nová otázka?"])
            for name in ("mac0001/list.pdf", "mac0001/S00.snd", "mac0001/L0D0.pmd", "pes0001/01.ias", "Version.txt"):
                assert archive.read(name) == before.read(name)
    finally:
        editor.close()


def test_project_editor_opens_legacy_for_replay_and_rejects_corruption(application, project_archive, tmp_path):
    from quincy_studio.gui.project_editor import build_project_editor

    valid, _, _ = project_archive
    legacy = pack(tmp_path / "stage", tmp_path / "legacy.quincy", title="Bez zdroja")
    invalid = tmp_path / "invalid.quincy"
    with ZipFile(valid) as source, ZipFile(invalid, "w") as target:
        for name in source.namelist():
            target.writestr(name, source.read(name) if name != "Version.txt" else b"broken")

    played = []
    loaded = []
    editor = build_project_editor(
        on_simulate=lambda path, folder: played.append((path, folder)), on_loaded=lambda: loaded.append(True),
    )
    try:
        assert editor.load_package(legacy)
        assert not editor.findChild(QPushButton, "saveProject").isEnabled()
        assert not editor.load_package(invalid)
        assert loaded == [True]
        assert "integrity" in editor.findChild(QLabel, "projectStatus").text()
        editor.findChild(QComboBox, "projectCard").setCurrentIndex(1)
        editor.findChild(QPushButton, "simulateProject").click()
        assert played == [(legacy, "pes0001")]
    finally:
        editor.close()


@pytest.mark.parametrize("project_archive", [True], indirect=True)
@pytest.mark.parametrize("answer", ["a", "b"])
def test_project_editor_keeps_shared_recordings_when_quiz_hint_is_edited(application, project_archive, tmp_path, answer):
    from quincy_studio.gui.project_editor import build_project_editor

    original, _, _ = project_archive
    editor = build_project_editor(synthesizer=Speech())
    try:
        assert editor.load_package(original)
        tree = editor.findChild(QTreeWidget, "projectTree")
        tree.setCurrentItem(tree.topLevelItem(0).child(0).child(1))
        editor.findChild(QPlainTextEdit, "projectQuizTip").setPlainText("Nový tip.")
        editor.findChild(QLineEdit, "projectQuizAnswer").setText(answer)
        updated = tmp_path / "updated.quincy"
        assert editor.save_package(updated)
        with ZipFile(updated) as archive, ZipFile(original) as before:
            assert archive.read("Effects/Tips/TipA.snd") == before.read("Effects/Tips/TipA.snd")
            assert archive.read("Effects/WS.snd") == before.read("Effects/WS.snd")
            assert archive.read("mac0001/L0Q0C.pmd") == before.read("mac0001/L0Q0C.pmd")
            assert archive.read("mac0001/L0Q0T.snd") == pcm16_to_snd(Speech.replacements["Nový tip."])
            assert "[b:/Effects/WS.snd]" in archive.read("mac0001/01.ias").decode()
        first, second = unpack(updated).projects()
        assert first.lesson_specs[0].quizzes[0].tip_sk == "Nový tip."
        assert first.lesson_specs[0].quizzes[0].answer == answer
        assert second.lesson_specs[0].quizzes[0].tip_sk == "Tip."
    finally:
        editor.close()


def test_project_editor_applies_geometry_to_selected_step_and_checks_discard(application, project_archive, tmp_path, monkeypatch):
    from quincy_studio.gui.project_editor import build_project_editor

    original, projects, _ = project_archive
    callbacks = []
    editor = build_project_editor(on_edit_drawing=lambda drawing, apply: callbacks.append((drawing, apply)))
    try:
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(original), ""))
        assert editor.choose_package()
        assert editor.confirm_discard()
        tree = editor.findChild(QTreeWidget, "projectTree")
        tree.setCurrentItem(tree.topLevelItem(0).child(0).child(0))
        editor.findChild(QPushButton, "editProjectDrawing").click()
        before, apply = callbacks[0]
        assert before == projects[0].lesson_specs[0].steps[0].drawing
        after = PmdDrawing(None, (PmdSegment((PmdPoint(60, 120), PmdPoint(75, 135))),))
        assert apply(after)

        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
        assert not editor.confirm_discard()
        assert not editor.choose_package()
        target = tmp_path / "drawing-edit"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
        assert editor.choose_save()
        _wait_for_save(editor)
        first, second = unpack(target.with_suffix(".quincy")).projects()
        assert first.lesson_specs[0].steps[0].drawing == after
        assert first.lesson_specs[0].drawing == before
        assert second == projects[1]
        assert editor.confirm_discard()
        assert apply(before)
        assert editor.load_package(original)
        assert not apply(after)
    finally:
        editor.close()


def test_project_editor_keeps_existing_file_when_speech_fails(application, project_archive, tmp_path):
    from quincy_studio.gui.project_editor import build_project_editor

    class BrokenVoice:
        def synthesize(self, text, *, voice, language):
            raise OSError("no voice")

    original, _, _ = project_archive
    target = tmp_path / "existing.quincy"
    target.write_bytes(b"previous copy")
    editor = build_project_editor(synthesizer=BrokenVoice())
    try:
        assert editor.load_package(original)
        title = editor.findChild(QLineEdit, "projectTitleSlovak")
        title.setText("Nový názov")
        assert not editor.save_package(target)
        assert "no voice" in editor.findChild(QLabel, "projectStatus").text()
        assert target.read_bytes() == b"previous copy"
        assert title.text() == "Nový názov"
    finally:
        editor.close()


def test_project_editor_removes_unreferenced_narration_and_can_add_it_back(application, project_archive, tmp_path):
    from quincy_studio.gui.project_editor import build_project_editor

    original, _, _ = project_archive
    editor = build_project_editor(synthesizer=Speech())
    try:
        assert editor.load_package(original)
        tree = editor.findChild(QTreeWidget, "projectTree")
        tree.setCurrentItem(tree.topLevelItem(0).child(0))
        editor.findChild(QPlainTextEdit, "projectNarration").clear()
        removed = tmp_path / "removed.quincy"
        assert editor.save_package(removed)
        assert "mac0001/L0I.snd" not in unpack(removed).names()
        assert "pes0001/L0I.snd" in unpack(removed).names()
        tree.setCurrentItem(tree.topLevelItem(0).child(0))
        editor.findChild(QPlainTextEdit, "projectNarration").setPlainText("Nový tip.")
        restored = tmp_path / "restored.quincy"
        assert editor.save_package(restored)
        with ZipFile(restored) as archive:
            assert archive.read("mac0001/L0I.snd") == pcm16_to_snd(Speech.replacements["Nový tip."])
    finally:
        editor.close()


def test_choose_save_during_synthesis_keeps_event_loop_available(application, project_archive, tmp_path, monkeypatch):
    from PySide6.QtCore import QTimer
    from quincy_studio.gui.project_editor import build_project_editor

    started, release = Event(), Event()

    class BlockingSpeech(Speech):
        def synthesize(self, text, *, voice, language):
            started.set()
            assert release.wait(5)
            return super().synthesize(text, voice=voice, language=language)

    original, _, _ = project_archive
    target = tmp_path / "copy.quincy"
    editor = build_project_editor(synthesizer=BlockingSpeech())
    try:
        assert editor.load_package(original)
        editor.findChild(QLineEdit, "projectTitleSlovak").setText("Nový tip.")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
        assert editor.choose_save()
        assert started.wait(1)
        assert not editor.isEnabled()
        assert not editor.confirm_discard()
        event_loop_is_running = []
        QTimer.singleShot(0, lambda: event_loop_is_running.append(True))
        QTest.qWait(30)
        assert event_loop_is_running
        release.set()
        _wait_for_save(editor)
        assert unpack(target).projects()[0].title_sk == "Nový tip."
        assert editor.confirm_discard()
    finally:
        release.set()
        editor.close()


def test_choose_save_confirms_existing_suffixed_target_before_releasing_it(application, project_archive, tmp_path, monkeypatch):
    from quincy_studio.gui.project_editor import build_project_editor

    original, _, _ = project_archive
    target = tmp_path / "copy.quincy"
    target.write_bytes(b"old copy")
    released = []
    editor = build_project_editor(before_save=released.append)
    try:
        assert editor.load_package(original)
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target.with_suffix("")), ""))
        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
        assert not editor.choose_save()
        assert target.read_bytes() == b"old copy"
        assert not released
        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
        assert editor.choose_save()
        _wait_for_save(editor)
        assert released == [target]
        assert unpack(target).verify_integrity()
    finally:
        editor.close()
