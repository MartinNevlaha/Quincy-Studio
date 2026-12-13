from quincy_formats import PmdDrawing
from quincy_studio.authoring.knowledge import flux_categories
from quincy_studio.authoring.projects import _project
from quincy_studio.authoring.quincydraw import FakeModel
from quincy_studio.authoring.service import standalone_card
from quincy_studio.authoring.lesson import generate_lesson
from quincy_studio.content.build import plan_content
from quincy_studio.importers.trace_to_pmd import paths_to_pmd


def edges(segments):
    return [edge for s in segments for edge in zip(s.points, s.points[1:])]


def test_guided_cards_preserve_ink_and_insert_button_after_every_spoken_part():
    # Long continuous outline, eye, short separate marks, and lots of little strokes.
    line = [(1 + i * .1, 13) for i in range(41)]
    body = line + [(5, 14)] + [(x, 15) for x, _ in reversed(line)]
    for key, paths in [('snake', [body, [(4,14)], line[:5]]),
                       ('cat', [line]), ('saint_nicholas', [line[:3]] * 18)]:
        subject = next(c for c in flux_categories() if c.key == key)
        source = paths_to_pmd(paths, refine=True)
        project = standalone_card(_project(subject, source))
        lesson, = project.lesson_specs
        assert 2 <= len(lesson.steps) <= 10
        assert len({s.prompt for s in lesson.steps}) == len(lesson.steps)
        assert all(s.prompt and isinstance(s.drawing, PmdDrawing) for s in lesson.steps)
        parts = [s for step in lesson.steps for s in step.drawing.segments]
        assert edges(source.segments) == edges(parts)
        assert [s for s in source.segments if len(s.points) == 1] == [s for s in parts if len(s.points) == 1]
        plan = plan_content(project)
        rows = [line.instructions for line in plan.program.lines if any(op.op == 'D' for op in line.instructions)]
        assert len(rows) == len(lesson.steps)
        assert all([op.op for op in row] == ['P', 'D', 'B'] for row in rows)
        assert lesson.drawing != source
        if key == 'snake':
            assert 'plazím' in lesson.quizzes[0].prompt_sk
            assert lesson.quizzes[0].answer == 'h'


def test_lesson_and_its_printable_card_teach_the_same_strokes():
    generated = generate_lesson('Ovocie', age=6, minutes=5, model=FakeModel())
    activity, = generated.activities
    practice = [s for s in activity.card.lesson_specs[0].steps if s.drawing]
    assert len(practice) >= 2
    assert practice == [s for s in generated.project.lesson_specs[0].steps if s.drawing]
    assert edges(activity.drawing.segments) == edges([seg for step in practice for seg in step.drawing.segments])
    assert generated.project.lesson_specs[0].drawing != activity.drawing


def test_spelling_retries_each_letter_and_writes_the_full_word_once():
    import pytest
    from quincy_studio.card_playback import replay
    from quincy_studio.authoring.spelling import letter_cards
    from quincy_formats.kinematics import angles_to_coord

    shape = paths_to_pmd([[(1, 13), (2, 14), (3, 13)]], refine=True)
    for key, word in (("snake", "had"), ("cat", "macka"), ("saint_nicholas", "mikulas")):
        subject = next(c for c in flux_categories() if c.key == key)
        project = standalone_card(_project(subject, shape))
        plan = plan_content(project)
        quiz = project.lesson_specs[0].quizzes
        assert "".join(item.answer for item in quiz) == word
        assert all(not q.prompt_sk for q in quiz[1:])
        assert len({q.drawing for q in quiz}) == len(word)
        flow = replay(plan.program)
        event = next(flow)
        while event.kind != "card":
            event = flow.send("button" if event.kind == "button" else None)
        last_x = 6
        for i, letter in enumerate(word):
            assert event.kind == "card" and event.expected == f"!B{letter}000000"
            for reply, result in [("!Bz000000", "wrong"), ("tip", "tip")]:
                assert flow.send(reply).feedback == result
                assert next(flow) == event
            assert flow.send(event.expected).feedback == "correct"
            draw = next(flow)
            assert draw.kind == "drawing" and plan.drawings[draw.path] == quiz[i].drawing
            coords = [angles_to_coord(p.left_angle_deg, p.right_angle_deg)
                      for s in quiz[i].drawing.segments for p in s.points]
            assert all(0 <= x < last_x and 17 < y <= 19 for x, y in coords)
            last_x = min(x for x, _ in coords)
            if i + 1 < len(word):
                event = next(flow)
        with pytest.raises(StopIteration):
            next(flow)
    assert letter_cards(["mačka"]) == [("m", "M"), ("a", "A"), ("c", "C / Č"), ("k", "K")]


def test_two_line_spelling_keeps_accents_and_never_asks_for_space():
    from quincy_studio.authoring.spelling import spelling_quiz
    from quincy_formats.kinematics import angles_to_coord

    items = spelling_quiz("rýchly motorový čln", "Čo je to?")
    assert "".join(item.answer for item in items) == "rychlymotorovycln"
    assert "dlhé ypsilon" in items[1].correct_sk
    assert "mäkčeňom" in items[-3].tip_sk
    bounds = [[angles_to_coord(p.left_angle_deg, p.right_angle_deg)[1]
               for s in item.drawing.segments for p in s.points] for item in items]
    assert max(map(max, bounds[:6])) < min(map(min, bounds[6:]))
