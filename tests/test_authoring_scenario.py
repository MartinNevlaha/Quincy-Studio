import pytest

from quincy_formats import parse_ias


def test_scenario_compiles_repeat_and_question_using_native_commands():
    from quincy_studio.authoring.scenario import Ask, Draw, End, Narrate, Repeat, compile_scenario, preview_scenario

    drawing = [[(2.0, 13.0), (3.0, 13.0)], [(3.5, 14.0), (4.0, 15.0)]]
    question = Ask("Ktoré písmeno vidíš?", "Š", "Správne.", "Skús znova.", "Počúvaj prvú hlásku.")
    project = compile_scenario("Cvičenie", "cvic001", (
        Narrate("Na úvod."), Repeat(2, (Draw(drawing),)), question, Narrate("Na záver."), End(),
    ))
    plan = preview_scenario(project)
    program = parse_ias(plan)
    operations = [[command.op for command in line.instructions] for line in program.lines if line.instructions]
    assert operations == [["P", "B"], ["P", "B"], ["D"], ["D"], ["P"], ["C", "a", "b", "c", "e"], ["P", "B"]]
    quiz, = project.lesson_specs[0].quizzes
    assert quiz.answer == "s"
    assert len(project.lesson_specs[0].drawing.segments) == 2
    assert "/cvic001/L0Q0B.snd" in plan and "/cvic001/L0Q0T.snd" in plan
    assert "R:" not in plan


def test_scenario_refuses_question_without_drawing_and_blocks_after_end():
    from quincy_studio.authoring.scenario import Ask, End, Narrate, Repeat, compile_scenario

    with pytest.raises(ValueError, match="drawing"):
        compile_scenario("Kvíz", "cvic001", (Ask("Otázka?", "a", "Áno", "Nie", "Tip"),))
    with pytest.raises(ValueError, match="end"):
        compile_scenario("Kvíz", "cvic001", (Narrate("Ahoj"), End(), Narrate("Ešte jedna veta")))
    with pytest.raises(ValueError, match="repeat"):
        compile_scenario("Kvíz", "cvic001", (Repeat(99, (Narrate("Ahoj"),)),))


def test_scenario_package_contains_compiled_ias_and_approved_audio(tmp_path):
    from quincy_studio.authoring.scenario import Narrate, compile_scenario, export_scenario
    from quincy_studio.packaging.quincy_pkg import unpack
    from tests.test_authoring_service import FakeSynth

    project = compile_scenario("Cvičenie", "cvic001", (Narrate("Ahoj"),))
    target = tmp_path / "scenar.quincy"
    package = unpack(export_scenario(project, target, synth=FakeSynth()))
    assert package.verify_integrity()
    assert package.projects() == (project,)
    assert {"cvic001/01.ias", "cvic001/L0S0.snd", "cvic001/S00.snd"} <= set(package.names())
    with pytest.raises(FileExistsError):
        export_scenario(project, target, synth=FakeSynth())
