"""Streaming parser and serializer for the ASCII robot command language."""

from __future__ import annotations

import io
import os
from contextlib import ExitStack
from pathlib import Path
from typing import Iterator, TextIO

from .errors import IasPathError, IasSyntaxError, IasTooLargeError
from .models import IasInstruction, IasLine, IasProgram, Op

OPS = frozenset("PDBCabcde")
PATH_OPS = frozenset("PDabcde")


def normalize_ias_path(raw: str, *, card_folder: str | None = None) -> str:
    """Return a canonical SD-root-absolute path, preserving case."""
    if not isinstance(raw, str):
        raise TypeError(f"IAS path must be text, got {type(raw).__name__}")
    if "\\" in raw:
        _path_error(raw, "backslashes are not allowed")
    if "//" in raw:
        _path_error(raw, "UNC/empty path components are not allowed")
    if len(raw) >= 2 and raw[0].isalpha() and raw[1] == ":":
        _path_error(raw, "drive-qualified paths are not allowed")

    parts = raw.lstrip("/").split("/")
    extra_parts = card_folder.strip("/").split("/") if card_folder else []
    for part in parts + extra_parts:
        if part in ("", ".", ".."):
            _path_error(raw, "empty, '.' or '..' path components are not allowed")
        if any(ord(char) < 0x20 or ord(char) == 0x7F for char in part):
            _path_error(raw, "control characters are not allowed")
    if len(parts) == 1 and not extra_parts:
        _path_error(raw, "path must contain a folder or supply card_folder")
    return "/" + "/".join(extra_parts + parts)


def _path_error(raw: str, reason: str) -> None:
    raise IasPathError(None, f"invalid IAS path {raw!r}: {reason}", 0, raw)


def iter_ias_lines(
    stream: TextIO | Path | str, *, source_name: str | None = None
) -> Iterator[IasLine]:
    """Yield parsed physical lines one at a time; never materializes the file."""
    name = source_name or (str(stream) if isinstance(stream, (Path, str)) else None)
    if isinstance(stream, (Path, str)):
        with Path(stream).open("r", encoding="utf-8", newline="") as handle:
            yield from _parse_lines(handle, name)
    else:
        yield from _parse_lines(stream, name)


def _parse_lines(stream: TextIO, name: str | None) -> Iterator[IasLine]:
    for line_no, line in enumerate(stream, start=1):
        text = line.rstrip("\r\n")
        body = text.strip()
        if not body:
            yield IasLine(line_no, ())
            continue
        leading = len(text) - len(text.lstrip())
        if not body.startswith("{"):
            raise IasSyntaxError(name, "expected an opening '{' token", line_no, body, leading + 1)
        if not body.endswith("}"):
            raise IasSyntaxError(name, "unterminated command line: missing closing '}' brace", line_no, body, leading + 1)
        yield IasLine(line_no, tuple(_parse_blocks(body, name, line_no, text, leading)))


def _parse_blocks(
    body: str, name: str | None, line_no: int, text: str, leading: int
) -> Iterator[IasInstruction]:
    ops: set[str] = set()
    pos = 1
    while pos < len(body) - 1:
        if body[pos] != "[":
            _syntax(name, "expected '[' token", line_no, body[pos], text, leading, pos)
        open_pos = pos
        colon = body.find(":", open_pos + 1)
        if colon < 0 or colon >= len(body) - 1:
            _syntax(name, "missing ':' after command", line_no, body[open_pos:], text, leading, pos)
        next_open = body.find("[", open_pos + 1)
        close = body.find("]", colon + 1)
        if close < 0 or close >= len(body) or (0 <= next_open < close):
            _syntax(name, "missing ']' after command", line_no, body[open_pos:], text, leading, pos)

        op = body[open_pos + 1 : colon]
        if len(op) != 1 or op not in OPS:
            _syntax(name, f"unknown command op {op!r}", line_no, op, text, leading, open_pos + 1)
        arg = body[colon + 1 : close]
        column = _byte_column(text, leading + open_pos)
        if op == "C" and (len(arg) != 1 or not 0x20 <= ord(arg[0]) <= 0x7E):
            _syntax(name, "C: answer must be one printable ASCII character", line_no, arg, text, leading, open_pos)
        if op == "B" and arg:
            _syntax(name, "B: command must have an empty argument", line_no, arg, text, leading, colon + 1)

        path: str | None = None
        if op in PATH_OPS:
            try:
                path = normalize_ias_path(arg)
            except IasPathError as exc:
                raise IasPathError(name, exc.detail, line_no, arg, column) from exc
        yield IasInstruction(op, arg, path, line_no, column)  # type: ignore[arg-type]
        ops.add(op)
        pos = close + 1

    if "C" in ops and not {"a", "b", "c", "e"} <= ops:
        _syntax(name, "C: quiz line missing a/b/c/e branch", line_no, "C:", text, leading, 1)


def _byte_column(text: str, index: int) -> int:
    return len(text[:index].encode("utf-8")) + 1


def _syntax(
    name: str | None, detail: str, line_no: int, token: str,
    text: str, leading: int, index: int,
) -> None:
    raise IasSyntaxError(name, detail, line_no, token, _byte_column(text, leading + index))


def parse_ias(
    source: str | bytes | Path | TextIO, *,
    source_name: str | None = None, max_lines: int = 100_000,
) -> IasProgram:
    """Materialize an .ias program, refusing files above ``max_lines``."""
    with ExitStack() as stack:
        stream, name, trailing_newline = _as_stream(source, source_name, stack)
        lines: list[IasLine] = []
        for line in iter_ias_lines(stream, source_name=name):
            if len(lines) >= max_lines:
                raise IasTooLargeError(len(lines) + 1, max_lines)
            lines.append(line)
    return IasProgram(name, tuple(lines), trailing_newline)


def _as_stream(
    source: str | bytes | Path | TextIO, source_name: str | None, stack: ExitStack
) -> tuple[TextIO, str | None, bool]:
    if isinstance(source, bytes):
        try:
            text = source.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise IasSyntaxError(source_name, f"invalid UTF-8 input: {exc}") from exc
        return io.StringIO(text), source_name, text.endswith("\n")
    if isinstance(source, (str, Path)) and not _looks_like_text(source):
        path = Path(source)
        handle = stack.enter_context(path.open("r", encoding="utf-8", newline=""))
        return handle, source_name or str(path), _ends_with_newline(path)
    if isinstance(source, str):
        return io.StringIO(source), source_name, source.endswith("\n")
    return source, source_name or getattr(source, "name", None), False


def _looks_like_text(source: str | Path) -> bool:
    return isinstance(source, str) and ("\n" in source or "{" in source or not source.strip())


def _ends_with_newline(path: Path) -> bool:
    with path.open("rb") as handle:
        if handle.seek(0, os.SEEK_END) == 0:
            return False
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) == b"\n"


def serialize_ias(program: IasProgram) -> str:
    """Render LF-separated lines with no trailing newline unless the source had one."""
    lines = []
    for line in program.lines:
        blocks = "".join(
            f"[{instruction.op}:{instruction.path or instruction.arg}]"
            for instruction in line.instructions
        )
        lines.append("{" + blocks + "}" if blocks else "")
    text = "\n".join(lines)
    return text + "\n" if program.trailing_newline else text


def write_ias(path: Path | str, program: IasProgram) -> None:
    """Write an .ias program; the caller owns backup and verification safety."""
    Path(path).write_text(serialize_ias(program), encoding="ascii", newline="")
