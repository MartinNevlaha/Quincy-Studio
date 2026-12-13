"""Plan an offline Slovak lesson and export its robot cards and printables."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from sys import platform
from tempfile import TemporaryDirectory

from quincy_formats import PmdDrawing, backup_sd_image, validate_content_set
from quincy_studio.authoring.drawing_steps import drawing_steps
from quincy_studio.authoring.lettering import draw_letter
from quincy_studio.authoring.spelling import spelling_quiz
from quincy_studio.authoring.nlp import match_category, normalize_input
from quincy_studio.authoring.projects import build_card_project
from quincy_studio.authoring.quincydraw import DrawingModel
from quincy_studio.authoring.service import approve_project_audio
from quincy_studio.authoring.text_gen import build_card_text
from quincy_studio.content.build import build_content
from quincy_studio.content.models import ContentCategory, ContentProject, LessonSpec, QuizSpec, StepSpec
from quincy_studio.packaging.builder import ContentValidationError, build_complete_sd_image, combine_content_sets
from quincy_studio.packaging.quincy_pkg import pack
from quincy_studio.qr.payload import format_payload

LESSON_TOPICS = {
    "Lesné zvieratá": ("veverica", "sova", "ježko", "medveď", "zajac"),
    "Domáce zvieratá": ("mačka", "pes", "krava", "kačica"),
    "Doprava": ("bicykel", "autobus", "vlak", "auto"),
    "Ovocie": ("jablko", "banán", "hrozno", "jahoda", "hruška"),
    "Mesto": ("dom", "kostol", "mrakodrap", "veterný mlyn"),
    "Počasie": ("slnko", "oblak", "dážď", "snehová vločka"),
    "Život vo vode": ("ryba", "chobotnica", "veľryba", "žralok"),
}


@dataclass(frozen=True, slots=True)
class Activity:
    title: str
    card: ContentProject
    drawing: PmdDrawing
    question: str
    exercise: str
    answer: str


@dataclass(frozen=True, slots=True)
class GeneratedLesson:
    project: ContentProject
    age: int
    minutes: int
    activities: tuple[Activity, ...]
    final_question: str


@dataclass(frozen=True, slots=True)
class LessonExport:
    root: Path
    package: Path
    worksheet: Path
    coloring: Path
    sd_root: Path | None


def generate_lesson(topic: str, *, age: int, minutes: int, model: DrawingModel, folder: str | None = None) -> GeneratedLesson:
    """Use the requested topic or named motifs and the selected local drawing model."""
    if not 3 <= age <= 10 or not 5 <= minutes <= 30:
        raise ValueError("choose an age from 3 to 10 and a duration from 5 to 30 minutes")
    topic = topic.strip()
    if not topic or len(topic) > 85:
        raise ValueError("the topic must have between 1 and 85 characters")
    themes = {normalize_input(name): words for name, words in LESSON_TOPICS.items()}
    words = themes.get(normalize_input(topic), tuple(word.strip() for word in topic.split(",")))
    categories = []
    for word in words:
        match = match_category(word)
        if match is None:
            raise ValueError(f"unknown lesson topic or drawing motif: {word!r}")
        if not any(item.category.key == match.category.key for item in categories):
            categories.append(match)
    count = min(len(categories), min(5, max(1, minutes // 5)))
    namespace = hashlib.blake2s(f"{normalize_input(topic)}:{age}:{minutes}".encode(), digest_size=4).hexdigest()
    folder = folder if folder is not None else f"ls{namespace[:5]}"
    format_payload("A", folder)
    activities = []
    lessons = []
    for index, match in enumerate(categories[:count]):
        category = match.category
        text = build_card_text(category)
        card_folder = f"lc{namespace[:3]}{index:02d}"
        generated = build_card_project(
            category.name_sk, model=model, folder=card_folder, variants=1,
            seed=int(namespace, 16) + index, match=match,
        )
        drawing = generated.lesson_specs[0].steps[0].drawing
        if not isinstance(drawing, PmdDrawing):
            raise ValueError(f"no complete drawing for {category.name_sk}")
        token = chr(ord("a") + index)
        exercise = ("Ukáž dve časti obrázka. Potom skús obrázok nakresliť." if age <= 5 else
                    "Pomenuj dve časti obrázka. Nakresli ho a pridaj jeden vlastný detail.")
        practice = (StepSpec(text.description_sk), *drawing_steps(drawing, text.name_sk, category.key))
        steps = (*practice, StepSpec(exercise))
        quiz = QuizSpec(token, text.riddle_sk, text.answer_sk, f"Hľadaj obrázok s názvom {category.name_sk}.",
                        "Pozri si kresbu ešte raz a skús inú kartičku.")
        answer_mark = draw_letter(token.upper(), 3.4, 17.85, 0.8, 1.05, refine=True)
        lessons.append(LessonSpec(None, steps, (quiz,), drawing=answer_mark))
        standalone = ContentProject("sk", ContentCategory.DRAWING, card_folder, text.name_sk, category.key,
                                    (LessonSpec(None, practice, spelling_quiz(text.name_sk, text.riddle_sk)),))
        activities.append(Activity(text.name_sk, standalone, drawing, text.riddle_sk, exercise, token))

    first = activities[0]
    final_question = "Ktorý motív sme kreslili ako prvý? Prilož odpoveď k robotovi."
    final_quiz = QuizSpec(first.answer, final_question, f"Správne. Prvý motív bol {first.title}.",
                          "Spomeň si na prvý obrázok v pracovnom liste.", "Skús si spomenúť na začiatok lekcie.")
    lessons.append(LessonSpec(None, (StepSpec("Na záver si zopakujeme kresby z tejto lekcie."),),
                              (final_quiz,), drawing=lessons[0].drawing))
    project = ContentProject("sk", ContentCategory.DRAWING, folder, topic, topic, tuple(lessons))
    return GeneratedLesson(project, age, minutes, tuple(activities), final_question)


def export_lesson(lesson: GeneratedLesson, destination: Path, *, synth, base_card: Path | None = None) -> LessonExport:
    """Export generated assets, printable PDFs, and optionally a complete SD image."""
    from quincy_studio.packaging.lesson_pdf import write_lesson_pdfs

    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"lesson export already exists: {destination}")
    if base_card is not None and not (base_card / "Effects").is_dir():
        raise ValueError(f"missing Effects folder on the original card: {base_card}")
    worksheet_name, coloring_name = "pracovny-list.pdf", "omalovanky.pdf"
    with TemporaryDirectory(prefix=".quincy-lesson-", dir=destination.parent) as temp:
        root = Path(temp)
        bundle = root / "bundle"
        bundle.mkdir()
        projects = (lesson.project, *(activity.card for activity in lesson.activities))
        contents = [build_content(project, approved_clips=approve_project_audio(project, synth),
                                  staging_root=root / f"card-{index}")
                    for index, project in enumerate(projects)]
        combined = combine_content_sets(contents, staging_root=root / "generated")
        report = validate_content_set(combined)
        if not report.ok:
            raise ContentValidationError(report.issues)

        if base_card is not None:
            sd = bundle / "sd"
            sd.mkdir()
            backup = root / "backup"
            backup_sd_image(sd, backup)
            write_report = build_complete_sd_image(combined, base_card, sd, dry_run=False, backup_path=backup)
            if not write_report.manifest_ok:
                raise ContentValidationError(write_report.issues)

        generated = combined.staging_root
        worksheets = generated / "tlac"
        worksheets.mkdir()
        write_lesson_pdfs(lesson, bundle / worksheet_name, bundle / coloring_name)
        for name in (worksheet_name, coloring_name):
            (worksheets / name).write_bytes((bundle / name).read_bytes())
        pack(generated, bundle / "lekcia.quincy", title=lesson.project.title_sk, projects=projects)

        if platform == "win32":
            # Windows rename already fails if another export created the target.
            bundle.rename(destination)
        else:
            destination.mkdir()
            try:
                bundle.replace(destination)
            except OSError:
                destination.rmdir()
                raise

    return LessonExport(
        destination, destination / "lekcia.quincy", destination / worksheet_name,
        destination / coloring_name, destination / "sd" if base_card is not None else None,
    )
