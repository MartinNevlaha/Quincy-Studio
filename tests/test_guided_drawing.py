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
