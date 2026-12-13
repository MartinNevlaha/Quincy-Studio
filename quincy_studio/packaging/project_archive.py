"""Load and update the editable source of an existing .quincy package."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory

from quincy_formats import parse_ias, serialize_ias, serialize_pmd
from quincy_formats.snd import pcm16_to_snd
from quincy_studio.audio import AudioEngineError, Synthesizer, to_snd_pcm
from quincy_studio.audio.piper import PiperSynthesizer
from quincy_studio.content.build import ContentPlan, plan_content
from quincy_studio.content.models import ContentProject

from .quincy_pkg import QuincyPackage, pack, unpack
from .quincy_source import SOURCE_MEMBER, decode_projects, validate_staged_projects


@dataclass(frozen=True, slots=True)
class ProjectArchive:
    package: QuincyPackage
    projects: tuple[ContentProject, ...]
    folders: tuple[str, ...]

    @classmethod
    def load(cls, path: Path) -> ProjectArchive:
        """Verify all package members and the editable projects, if present."""
        package = unpack(Path(path).absolute())
        with package.verified_archive() as archive:
            names = archive.namelist()
            projects = ()
            if SOURCE_MEMBER in names:
                projects = decode_projects(archive.read(SOURCE_MEMBER))
                validate_staged_projects(projects, archive.read, language=package.manifest.get("language"))
        folders = list(project.card_folder for project in projects)
        for name in sorted(names):
            parts = name.split("/")
            if len(parts) == 2 and parts[-1].casefold() == "01.ias" and parts[0] not in folders:
                folders.append(parts[0])
        if not folders:
            raise ValueError("V balíku sa nenašla žiadna karta s programom 01.ias.")
        return cls(package, projects, tuple(folders))

    def save(
        self, destination: Path, projects: tuple[ContentProject, ...], *, synthesizer: Synthesizer | None = None,
    ) -> ProjectArchive:
        """Rebuild the edited assets, retain extra files, and publish a verified archive."""
        destination = Path(destination).absolute()
        if not self.projects:
            raise ValueError("Balík nemá editovateľný zdroj.")
        if tuple(project.card_folder for project in self.projects) != tuple(project.card_folder for project in projects):
            raise ValueError("Editované karty musia zodpovedať kartám pôvodného balíka.")
        projects = tuple(_isolate_edited_tips(old, new) for old, new in zip(self.projects, projects))
        language = self.projects[0].language
        old_plans = {project.card_folder: plan_content(project) for project in self.projects}
        new_plans = {project.card_folder: plan_content(project) for project in projects}
        compiled = _compiled_files(new_plans)
        managed = _compiled_files(old_plans).keys()
        before, after = _audio_texts(old_plans.values()), _audio_texts(new_plans.values())
        old_assets = managed | before.keys()
        unused = {name for name in old_assets - compiled.keys() - after.keys() if name.split("/", 1)[0] in new_plans}
        with TemporaryDirectory(prefix=".quincy-editor-", dir=destination.parent) as temp:
            working = Path(temp)
            content = working / "content"
            with self.package.verified_archive() as archive:
                names = set(archive.namelist()) - {"manifest.json", "license.json", "integrity.sha256", SOURCE_MEMBER}
                changes = {name: data for name, data in compiled.items() if name not in names or archive.read(name) != data}
                speech = {name: texts for name, texts in after.items() if not texts <= before.get(name, set())}
                for name, texts in speech.items():
                    if len(texts) != 1:
                        raise ValueError(f"{name}: zdieľaná nahrávka má rôzne texty. Zadajte vlastný text pre nesprávnu odpoveď.")
                replaced = names.intersection(changes.keys() | speech.keys())
                for name in sorted(replaced - old_assets):
                    raise ValueError(f"{name}: súbor už existuje mimo editovateľného zdroja.")
                shared = _shared_references(archive, names, replaced | unused, new_plans)
                for name in sorted(replaced & shared.keys()):
                    raise ValueError(f"{shared[name]}: zdieľa upravovaný súbor {name}.")
                retired = unused - shared.keys()
                for name in sorted(names - changes.keys() - speech.keys() - retired):
                    target = content / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as original, target.open("xb") as output:
                        copyfileobj(original, output)
            if speech:
                if synthesizer is None:
                    if language != "sk":
                        raise AudioEngineError("Na zmenené nahrávky treba miestny anglický hlas.", engine="piper")
                    synthesizer = PiperSynthesizer()
                for name, (spoken,) in speech.items():
                    if not spoken.strip():
                        raise ValueError(f"{name}: text nahrávky nesmie byť prázdny.")
                    audio = synthesizer.synthesize(spoken, voice=f"{language}-female", language=language)
                    changes[name] = pcm16_to_snd(to_snd_pcm(audio))
            for name, data in changes.items():
                target = content / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            title = self.package.manifest.get("title") or self.package.path.stem
            staged = pack(content, working / "edited.quincy", title=title, language=language,
                          license=self.package.license, projects=projects)
            saved = self.load(staged)
            staged.replace(destination)
            return replace(saved, package=replace(saved.package, path=destination))


def _compiled_files(plans: dict[str, ContentPlan]) -> dict[str, bytes]:
    files = {f"{folder}/01.ias": serialize_ias(plan.program).encode("ascii") for folder, plan in plans.items()}
    for plan in plans.values():
        files.update((path.lstrip("/"), serialize_pmd(drawing)) for path, drawing in plan.drawings.items())
    return files


def _audio_texts(plans: Iterable[ContentPlan]) -> dict[str, set[str]]:
    texts = defaultdict(set)
    for plan in plans:
        for path, spoken in plan.audio_texts.items():
            texts[path.lstrip("/")].add(spoken)
    return dict(texts)


def _isolate_edited_tips(old: ContentProject, new: ContentProject) -> ContentProject:
    lessons = list(new.lesson_specs)
    for index, (previous, current) in enumerate(zip(old.lesson_specs, lessons)):
        quizzes = list(current.quizzes)
        for quiz_index, (earlier, edited) in enumerate(zip(previous.quizzes, quizzes)):
            if edited.wrong_sk is None and (
                earlier.wrong_sk is not None or (earlier.answer, earlier.tip_sk) != (edited.answer, edited.tip_sk)
            ):
                quizzes[quiz_index] = replace(edited, private_tip=True)
        lessons[index] = replace(current, quizzes=tuple(quizzes))
    return replace(new, lesson_specs=tuple(lessons))


def _shared_references(archive, names, candidates, plans) -> dict[str, str]:
    references = {}
    if not candidates:
        return references
    paths = {name.casefold(): name for name in candidates}
    editable = {f"{folder}/01.ias" for folder in plans}
    for name in sorted(names - editable):
        if not name.casefold().endswith(".ias"):
            continue
        program = parse_ias(archive.read(name), source_name=name)
        for line in program.lines:
            for instruction in line.instructions:
                if instruction.path and instruction.path.lstrip("/").casefold() in paths:
                    references[paths[instruction.path.lstrip("/").casefold()]] = name
    return references
