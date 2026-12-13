"""Replay robot card programs against the files of an SD tree or a .quincy package."""
from __future__ import annotations

from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal
from zipfile import BadZipFile

from quincy_formats.errors import QrPayloadError
from quincy_formats.ias import normalize_ias_path, parse_ias
from quincy_formats.models import IasInstruction, IasProgram, PmdDrawing, SndClip
from quincy_formats.pmd import parse_pmd
from quincy_formats.snd import parse_snd
from quincy_studio.packaging.quincy_pkg import unpack
from quincy_studio.qr.payload import format_payload, parse_payload

_QUIZ_BRANCHES = frozenset("abce")
_PREVIEW_FEEDBACK = {"a": "correct", "b": "wrong", "c": "correct", "e": "tip"}


class CardPlaybackError(ValueError):
    """The card or its files cannot be replayed."""


@dataclass(frozen=True, slots=True)
class PlaybackEvent:
    kind: Literal["sound", "drawing", "button", "card"]
    line: int
    path: str | None = None
    expected: str | None = None
    feedback: Literal["correct", "wrong", "tip"] | None = None


def _media_event(
    instruction: IasInstruction,
    line: int,
    *,
    feedback: Literal["correct", "wrong", "tip"] | None = None,
) -> PlaybackEvent:
    if instruction.op in {"D", "c"}:
        return PlaybackEvent("drawing", line, instruction.path)
    return PlaybackEvent("sound", line, instruction.path, feedback=feedback)


def _validate_replay(program: IasProgram) -> None:
    for line in program.lines:
        commands = {instruction.op for instruction in line.instructions}
        prefix = f"{program.source or '01.ias'}, riadok {line.number}"
        if "C" in commands and not _QUIZ_BRANCHES.issubset(commands):
            raise CardPlaybackError(f"{prefix}: neúplný kvíz, chýba vetva a/b/c/e.")
        for instruction in line.instructions:
            op = instruction.op
            if op in {"B", "C"}:
                continue
            if op not in {"P", "D"} and (op not in _QUIZ_BRANCHES or "C" not in commands):
                raise CardPlaybackError(f"{prefix}: nepodporovaný príkaz {op}.")
            suffix = ".pmd" if op in {"D", "c"} else ".snd"
            if instruction.path is None or PurePosixPath(instruction.path).suffix.lower() != suffix:
                raise CardPlaybackError(f"{prefix}: {instruction.arg} musí byť súbor {suffix}.")


def _is_answer(payload: str | None) -> bool:
    if payload is None:
        return False
    try:
        return parse_payload(payload).kind == "B"
    except QrPayloadError:
        return False


def replay(program: IasProgram) -> Generator[PlaybackEvent, str | None, None]:
    """Yield media and waits, accepting button, tip or QR input via ``send``.

    Wrong and tip responses return to the same question. This mirrors the
    inferred button and quiz behavior of the offline browser preview.
    """
    _validate_replay(program)
    for line in program.lines:
        commands = {instruction.op: instruction for instruction in line.instructions}
        for instruction in line.instructions:
            if instruction.op in {"P", "D"}:
                yield _media_event(instruction, line.number)
            elif instruction.op == "B":
                while (yield PlaybackEvent("button", line.number)) != "button":
                    pass
            elif instruction.op == "C":
                expected = format_payload("B", instruction.arg).raw
                while (answer := (yield PlaybackEvent("card", line.number, expected=expected))) != expected:
                    if answer == "tip":
                        yield _media_event(commands["e"], line.number, feedback="tip")
                    elif _is_answer(answer):
                        yield _media_event(commands["b"], line.number, feedback="wrong")
                yield _media_event(commands["a"], line.number, feedback="correct")
                yield _media_event(commands["c"], line.number)


def preview_media(program: IasProgram) -> Iterator[PlaybackEvent]:
    """List the actual drawing and sound assets, including alternate quiz responses."""
    seen = set()
    for line in program.lines:
        for instruction in line.instructions:
            if instruction.op not in {"P", "D", "a", "b", "c", "e"} or instruction.path is None:
                continue
            event = _media_event(instruction, line.number, feedback=_PREVIEW_FEEDBACK.get(instruction.op))
            key = event.kind, instruction.path.casefold()
            if key not in seen:
                seen.add(key)
                yield event


class CardSource:
    """The card inventory and read-only files of an open replay source."""

    def __init__(self, names: Iterable[str], read: Callable[[str], bytes], *, title: str = "") -> None:
        self._read = read
        self.title = title
        self._programs = {}
        self._documents = []
        for name in sorted(names):
            folder, _, filename = name.partition("/")
            if folder.casefold() == "tlac" and PurePosixPath(filename).suffix.lower() == ".pdf":
                self._documents.append(name)
            if filename.lower() != "01.ias":
                continue
            try:
                format_payload("A", folder)
            except QrPayloadError:
                continue
            if folder in self._programs:
                raise CardPlaybackError(f"Priečinok {folder} obsahuje viac scenárov 01.ias.")
            self._programs[folder] = name
        if not self._programs:
            raise CardPlaybackError("Zdroj neobsahuje priečinok karty so scenárom 01.ias.")

    @property
    def folders(self) -> tuple[str, ...]:
        return tuple(self._programs)

    @property
    def documents(self) -> tuple[str, ...]:
        return tuple(self._documents)

    def read_document(self, path: str) -> bytes:
        if path not in self._documents:
            raise CardPlaybackError(f"Dokument {path} sa v balíku nenašiel.")
        return self._read_path(path)

    def _read_path(self, path: str) -> bytes:
        relative = normalize_ias_path(path).lstrip("/")
        try:
            return self._read(relative)
        except (BadZipFile, KeyError, OSError, RuntimeError) as exc:
            raise CardPlaybackError(f"Nepodarilo sa prečítať {path}: {exc}") from exc

    def read_program(self, folder: str) -> IasProgram:
        """Parse the selected card's 01.ias from this source."""
        try:
            path = self._programs[folder]
        except KeyError as exc:
            raise CardPlaybackError(f"Karta {folder!r} sa v zdroji nenašla.") from exc
        return parse_ias(self._read_path(path), source_name=path)

    def read_media(self, event: PlaybackEvent) -> PmdDrawing | SndClip:
        """Read and parse a media event with the corresponding format parser."""
        if event.path is None or event.kind not in {"drawing", "sound"}:
            raise CardPlaybackError("Tento krok scenára neobsahuje súbor.")
        data = self._read_path(event.path)
        if event.kind == "sound":
            return parse_snd(data, source_name=event.path)
        return parse_pmd(data, source_name=event.path)


def _read_sd_asset(root: Path, relative: str) -> bytes:
    asset = root
    for part in PurePosixPath(relative).parts:
        candidate = asset / part
        if not candidate.exists():
            # A copied FAT card may refer to a file with different casing.
            matches = [entry for entry in asset.iterdir() if entry.name.casefold() == part.casefold()]
            if not matches:
                raise FileNotFoundError(f"súbor {relative} sa nenašiel")
            if len(matches) > 1:
                raise OSError(f"{relative} má viac zhodných názvov s rôznou veľkosťou písmen")
            candidate = matches[0]
        asset = candidate.resolve(strict=True)
        if not asset.is_relative_to(root):
            raise OSError("súbor odkazuje mimo koreňa SD karty")
    if not asset.is_file():
        raise OSError(f"{relative} nie je bežný súbor")
    return asset.read_bytes()


@contextmanager
def open_card_source(path: Path | str) -> Iterator[CardSource]:
    """Open an SD-root directory or verify and read a .quincy without extracting it."""
    root = Path(path).resolve(strict=True)
    if root.is_dir():
        candidates = (
            entry.relative_to(root).as_posix()
            for entry in root.glob("*/*")
            if (entry.name.lower() == "01.ias" or entry.parent.name.casefold() == "tlac") and entry.is_file()
        )
        yield CardSource(candidates, lambda relative: _read_sd_asset(root, relative))
    elif root.suffix.lower() == ".quincy":
        package = unpack(root)
        title = package.manifest.get("title", "")
        with package.verified_archive() as archive:
            members = {name.casefold(): name for name in archive.namelist()}
            yield CardSource(members.values(), lambda relative: archive.read(members[relative.casefold()]),
                             title=title if isinstance(title, str) else "")
    else:
        raise CardPlaybackError("Vyberte priečinok SD karty alebo balík .quincy.")
