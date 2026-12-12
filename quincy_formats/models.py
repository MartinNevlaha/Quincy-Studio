"""Frozen data contracts for the SD-card formats and authoring layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Op = Literal["P", "D", "B", "C", "a", "b", "c", "e"]


@dataclass(frozen=True, slots=True)
class IasInstruction:
    op: Op
    arg: str
    path: str | None
    line_no: int
    column: int


@dataclass(frozen=True, slots=True)
class IasLine:
    number: int
    instructions: tuple[IasInstruction, ...]


@dataclass(frozen=True, slots=True)
class IasProgram:
    source: str | None
    lines: tuple[IasLine, ...]
    trailing_newline: bool = False


@dataclass(frozen=True, slots=True)
class PmdPoint:
    left_angle_deg: float
    right_angle_deg: float


@dataclass(frozen=True, slots=True)
class PmdSegment:
    points: tuple[PmdPoint, ...]


@dataclass(frozen=True, slots=True)
class PmdDrawing:
    source: str | None
    segments: tuple[PmdSegment, ...]


@dataclass(frozen=True, slots=True)
class SndClip:
    source: str | None
    pcm: bytes
    sample_rate: int = 16000
    channels: int = 1
    sample_width_bytes: int = 2

    @property
    def sample_count(self) -> int:
        return len(self.pcm) // self.sample_width_bytes

    @property
    def duration_ms(self) -> int:
        return round(1000 * len(self.pcm) / (self.sample_rate * self.channels * self.sample_width_bytes))


@dataclass(frozen=True, slots=True)
class QrPayload:
    kind: Literal["A", "B"]
    value: str
    suffix: str = ""
    raw: str = ""


@dataclass(frozen=True, slots=True)
class QuizItem:
    answer: str
    correct_snd: str
    wrong_snd: str
    correct_drawing_pmd: str
    tip_snd: str


@dataclass(frozen=True, slots=True)
class Lesson:
    card_folder: str
    index: int
    prompt_snd: str | None
    drawing_pmd: str | None
    quiz: tuple[QuizItem, ...]


@dataclass(frozen=True, slots=True)
class Card:
    folder: str
    payload: QrPayload
    program: str
    lessons: tuple[Lesson, ...]
    assets: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ManifestEntry:
    path: str
    size: int
    sha256: str
    kind: Literal["ias", "pmd", "snd", "txt", "json", "other"]
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Manifest:
    schema_version: int = 1
    language: str = "sk"
    generated_by: str = "quincy-studio"
    entries: dict[str, ManifestEntry] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ContentSet:
    language: str
    staging_root: Path
    cards: tuple[Card, ...]
    manifest: Manifest


@dataclass(frozen=True, slots=True)
class SdImage:
    root: Path
    language: str | None
    files: dict[str, ManifestEntry]


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    severity: Literal["error", "warning"]
    code: str
    path: str
    message: str
    line_no: int | None = None


@dataclass(frozen=True, slots=True)
class ValidationReport:
    issues: tuple[ValidationIssue, ...]

    @property
    def ok(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)


@dataclass(frozen=True, slots=True)
class WriteReport:
    copied: tuple[str, ...]
    skipped: tuple[str, ...]
    backup_path: Path | None
    manifest_ok: bool
    issues: tuple[ValidationIssue, ...]


@dataclass(frozen=True, slots=True)
class AngleLut:
    grid: dict[tuple[float, float], tuple[float, float]]
    l_range: tuple[float, float]
    r_range: tuple[float, float]
    step: float
    margin_cm: float
