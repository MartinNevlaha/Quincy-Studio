"""Validation of SD images, content sets and individual format objects."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from io import StringIO
from pathlib import Path, PurePosixPath
from typing import Iterable

from .errors import IasPathError, IasSyntaxError, PmdStructureError
from .ias import iter_ias_lines
from .manifest import SD_HOST_METADATA_DIRS, _walk_files
from .models import (
    ContentSet, IasInstruction, IasProgram, Manifest, PmdDrawing, SdImage,
    SndClip, ValidationIssue, ValidationReport,
)
from .pmd import parse_pmd
from .snd import DEFAULT_CHANNELS, DEFAULT_SAMPLE_RATE, DEFAULT_SAMPLE_WIDTH_BYTES, is_robot_snd

ERROR = "error"
WARNING = "warning"
DEFAULT_MAX_IAS_LINES = 100_000
FOLDER_EXCEPTIONS = frozenset({"Effects"})


def _issue(
    severity: str, code: str, path: str, message: str, line_no: int | None = None
) -> ValidationIssue:
    return ValidationIssue(severity, code, path, message, line_no)


def validate_sd_image(
    root: Path, *, manifest: Manifest | None = None, reference: SdImage | None = None,
    max_ias_lines: int = DEFAULT_MAX_IAS_LINES,
) -> ValidationReport:
    """Validate every file in an SD image; IAS files are streamed, never materialized."""
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(f"SD image root is not a directory: {root}")
    issues: list[ValidationIssue] = []
    _validate_folders(root, issues)
    _validate_version(root, issues)
    files = sorted(_walk_files(root, SD_HOST_METADATA_DIRS))
    _validate_case_collisions(root, files, issues)
    for path in files:
        relative = path.relative_to(root).as_posix()
        suffix = path.suffix.lower()
        if suffix == ".ias":
            _validate_ias_file(path, relative, root, issues, max_ias_lines)
        elif suffix == ".pmd":
            _validate_pmd_file(path, relative, issues)
        elif suffix == ".snd":
            _validate_snd_file(path, relative, issues)
    if manifest is not None:
        _validate_manifest(root, manifest, files, issues)
    if reference is not None:
        _validate_reference(root, reference, issues)
    return ValidationReport(tuple(issues))


def validate_content_set(content: ContentSet) -> ValidationReport:
    """Validate a staged content set, including authoring-only quiz answers."""
    issues = list(validate_sd_image(content.staging_root, manifest=content.manifest).issues)
    for card in content.cards:
        for lesson in card.lessons:
            for quiz in lesson.quiz:
                if any(ord(char) > 127 for char in quiz.answer):
                    issues.append(_issue(
                        ERROR, "SK_ANSWER_UNMAPPABLE", card.program,
                        f"quiz answer {quiz.answer!r} is not an observed ASCII token; "
                        "romanize it and check the !B mapping on hardware",
                    ))
    return ValidationReport(tuple(issues))


def validate_ias(program: IasProgram, *, root: Path) -> list[ValidationIssue]:
    """Check referenced assets and quiz answers of a materialized IAS program."""
    issues: list[ValidationIssue] = []
    reported: set[tuple[str, str]] = set()
    for line in program.lines:
        _check_instructions(
            line.instructions, Path(root), program.source or "program.ias", issues, reported
        )
    return issues


def validate_pmd(drawing: PmdDrawing, *, path: str) -> list[ValidationIssue]:
    """Report angles outside the observed L 10..110 / R 70..170 domain (warning)."""
    for index, segment in enumerate(drawing.segments):
        for point in segment.points:
            left, right = point.left_angle_deg, point.right_angle_deg
            if 10.0 <= left <= 110.0 and 70.0 <= right <= 170.0:
                continue
            return [_issue(
                WARNING, "PMD_ANGLE_OUT_OF_DOMAIN", path,
                f"segment {index}: angles ({left}, {right}) outside L 10..110 / R 70..170",
            )]
    return []


def _snd_encoding_issue(path: str) -> ValidationIssue:
    return _issue(
        ERROR, "SND_SAMPLE_RANGE", path,
        "Zvuk obsahuje hodnoty mimo rozsahu Quincy 0 až 4095. Pred zápisom preveďte PCM16 na zvuk pre robota.",
    )


def validate_snd(clip: SndClip, *, path: str) -> list[ValidationIssue]:
    """Apply the headerless mono 16-bit invariants to an in-memory clip."""
    issues: list[ValidationIssue] = []
    if not clip.pcm:
        issues.append(_issue(ERROR, "SND_EMPTY", path, "empty PCM data"))
    elif len(clip.pcm) % (clip.channels * clip.sample_width_bytes):
        issues.append(_issue(ERROR, "SND_ODD_LENGTH", path, f"odd byte count {len(clip.pcm)}"))
    elif not is_robot_snd(clip.pcm):
        issues.append(_snd_encoding_issue(path))
    if (clip.sample_rate != DEFAULT_SAMPLE_RATE or clip.channels != DEFAULT_CHANNELS
            or clip.sample_width_bytes != DEFAULT_SAMPLE_WIDTH_BYTES):
        issues.append(_issue(
            ERROR, "SND_FORMAT", path,
            f"expected {DEFAULT_SAMPLE_RATE} Hz mono 16-bit, got "
            f"{clip.sample_rate} Hz / {clip.channels} ch / {clip.sample_width_bytes} byte(s)",
        ))
    return issues


def _validate_folders(root: Path, issues: list[ValidationIssue]) -> None:
    for folder in sorted(path for path in root.iterdir() if path.is_dir()):
        if (folder.name in FOLDER_EXCEPTIONS or folder.name.casefold() in SD_HOST_METADATA_DIRS
                or len(folder.name) == 7):
            continue
        issues.append(_issue(
            WARNING, "QR_FOLDER_LENGTH", folder.name,
            f"folder {folder.name!r} has {len(folder.name)} characters; "
            "the QR !A convention uses 7",
        ))


def _validate_version(root: Path, issues: list[ValidationIssue]) -> None:
    versions = [p for p in root.iterdir() if p.is_file() and p.name.lower() == "version.txt"]
    if not versions:
        issues.append(_issue(
            WARNING, "VERSION_TXT_MISSING", "Version.txt",
            "root Version.txt missing; version semantics HARDWARE_VALIDATION_PENDING",
        ))
    for path in versions:
        data = path.read_bytes()
        for encoding in ("utf-8", "gb18030"):
            try:
                data.decode(encoding)
            except UnicodeDecodeError:
                continue
            break
        else:
            issues.append(_issue(
                WARNING, "VERSION_TXT_ENCODING", path.name,
                "Version.txt is neither UTF-8 nor GB18030; confirm its encoding before editing",
            ))


def _validate_case_collisions(root: Path, files: Iterable[Path], issues: list[ValidationIssue]) -> None:
    groups: dict[tuple[str, str], list[Path]] = defaultdict(list)
    for path in files:
        groups[(str(path.parent), path.name.lower())].append(path)
    for (_, _), paths in sorted(groups.items()):
        if len(paths) < 2:
            continue
        names = ", ".join(path.name for path in paths)
        issues.append(_issue(
            WARNING, "IAS_CASE_MISMATCH", paths[0].relative_to(root).as_posix(),
            f"case-colliding files in one folder: {names}",
        ))


def _validate_ias_file(
    path: Path, relative: str, root: Path, issues: list[ValidationIssue], max_lines: int
) -> None:
    line_no = 0
    hit_cap = False
    reported: set[tuple[str, str]] = set()
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            while True:
                if line_no >= max_lines:
                    hit_cap = True
                    break
                text = handle.readline()
                if not text:
                    break
                line_no += 1
                try:
                    for parsed in iter_ias_lines(StringIO(text), source_name=relative):
                        _check_instructions(parsed.instructions, root, relative, issues, reported, line_no=line_no)
                except (IasSyntaxError, IasPathError) as exc:
                    issues.append(_classify_ias_error(exc, relative, line_no))
    except UnicodeDecodeError as exc:
        issues.append(_issue(
            ERROR, "IAS_SYNTAX", relative, f"invalid UTF-8 at byte {exc.start}", line_no or 1
        ))
    if hit_cap:
        issues.append(_issue(
            WARNING, "IAS_SCAN_TRUNCATED", relative,
            f"scanned only the first {max_lines} lines; streaming cap reached",
        ))


def _classify_ias_error(exc: IasSyntaxError, relative: str, line_no: int) -> ValidationIssue:
    detail = exc.detail.removeprefix(f"line {exc.line_no}: ")
    token = exc.token or ""
    if isinstance(exc, IasPathError):
        code = "IAS_BAD_PATH"
    elif any(ord(char) > 127 for char in token) and "ASCII" in detail:
        code = "SK_ANSWER_UNMAPPABLE"
    elif "ASCII" in detail:
        code = "QUIZ_ANSWER_NON_ASCII"
    elif "unknown command" in detail.lower():
        code = "IAS_UNKNOWN_OP"
    elif "a/b/c/e" in detail:
        code = "IAS_QUIZ_INCOMPLETE"
    else:
        code = "IAS_SYNTAX"
    return _issue(ERROR, code, relative, detail, line_no)


def _check_instructions(
    instructions: Iterable[IasInstruction], root: Path, relative: str,
    issues: list[ValidationIssue], reported: set[tuple[str, str]], *, line_no: int | None = None,
) -> None:
    folder = PurePosixPath(relative.lstrip("/")).parent
    for instruction in instructions:
        source_line = instruction.line_no if line_no is None else line_no
        if instruction.op == "C" and any(ord(char) > 127 for char in instruction.arg):
            key = ("SK_ANSWER_UNMAPPABLE", instruction.arg)
            if key not in reported:
                reported.add(key)
                issues.append(_issue(
                    ERROR, "SK_ANSWER_UNMAPPABLE", relative,
                    f"quiz answer {instruction.arg!r} has no observed ASCII token; "
                    "romanize it and check the !B mapping on hardware",
                    source_line,
                ))
            continue
        if instruction.path is None:
            continue
        asset = PurePosixPath(instruction.path.lstrip("/"))
        target = root / asset
        if target.is_file():
            continue
        key = ("ASSET", instruction.path)
        if key in reported:
            continue
        reported.add(key)
        case_match = _case_insensitive_match(target)
        if case_match is not None:
            issues.append(_issue(
                WARNING, "IAS_CASE_MISMATCH", relative,
                f"{instruction.path} exists as {case_match}; case must match exactly",
                source_line,
            ))
        elif (len(folder.parts) > 1 and ".." not in folder.parts and asset.parts[:1] == (folder.name,)
                and (root / folder / PurePosixPath(*asset.parts[1:])).is_file()):
            group = ("IAS_CARD_MISPLACED", folder.as_posix())
            if group not in reported:
                reported.add(group)
                issues.append(_issue(
                    ERROR, "IAS_CARD_MISPLACED", relative,
                    f"Súbory kartičky sú v {folder.as_posix()}. Program ich očakáva v priečinku "
                    f"{folder.name} priamo na SD karte.", source_line,
                ))
        else:
            issues.append(_issue(
                ERROR, "IAS_MISSING_ASSET", relative,
                f"referenced asset not found: {instruction.path}", source_line,
            ))


def _case_insensitive_match(target: Path) -> str | None:
    parent = target.parent
    if not parent.is_dir():
        return None
    for candidate in parent.iterdir():
        if candidate.is_file() and candidate.name.lower() == target.name.lower():
            return candidate.name
    return None


def _validate_pmd_file(path: Path, relative: str, issues: list[ValidationIssue]) -> None:
    try:
        drawing = parse_pmd(path.read_bytes(), source_name=relative)
    except PmdStructureError as exc:
        issues.append(_issue(ERROR, "PMD_STRUCTURE", relative, str(exc)))
        return
    issues.extend(validate_pmd(drawing, path=relative))


def _validate_snd_file(path: Path, relative: str, issues: list[ValidationIssue]) -> None:
    size = path.stat().st_size
    if size == 0:
        issues.append(_issue(ERROR, "SND_EMPTY", relative, "empty PCM data"))
    elif size % 2:
        issues.append(_issue(ERROR, "SND_ODD_LENGTH", relative, f"odd byte count {size}"))
    else:
        with path.open("rb") as sound:
            while chunk := sound.read(128 * 1024):
                if not is_robot_snd(chunk):
                    issues.append(_snd_encoding_issue(relative))
                    break


def _validate_manifest(
    root: Path, manifest: Manifest, files: Iterable[Path], issues: list[ValidationIssue]
) -> None:
    listed: set[str] = set()
    for relative, entry in sorted(manifest.entries.items()):
        path = root / relative
        listed.add(relative)
        if not path.is_file():
            issues.append(_issue(ERROR, "MANIFEST_MISSING", relative, "manifest entry not on disk"))
            continue
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if digest != entry.sha256:
            issues.append(_issue(ERROR, "MANIFEST_HASH_MISMATCH", relative, "SHA-256 differs from manifest"))
    for path in files:
        if path.relative_to(root).as_posix() not in listed:
            issues.append(_issue(
                WARNING, "MANIFEST_EXTRA", path.relative_to(root).as_posix(),
                "file is not listed in the manifest",
            ))


def _validate_reference(root: Path, reference: SdImage, issues: list[ValidationIssue]) -> None:
    for relative in reference.files:
        if not (root / relative).is_file():
            issues.append(_issue(ERROR, "MANIFEST_MISSING", relative, "reference file missing on disk"))
