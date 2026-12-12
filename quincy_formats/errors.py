"""Specific, contextual exceptions for the Quincy SD-card formats."""

from __future__ import annotations

from pathlib import Path

PathLike = str | Path | None


class QuincyError(Exception):
    """Base class for all errors raised by the format library."""


class FormatError(QuincyError):
    """A file-level format violation, tagged with its source path."""

    def __init__(self, path: PathLike, detail: str) -> None:
        self.path = str(path) if path is not None else None
        self.detail = detail
        super().__init__(f"{self.path or '<unknown source>'}: {detail}")


class IasSyntaxError(FormatError):
    """Invalid .ias command syntax at a known physical line."""

    def __init__(
        self,
        path: PathLike,
        detail: str,
        line_no: int = 0,
        token: str = "",
        column: int = 0,
    ) -> None:
        self.line_no = line_no
        self.token = token
        self.column = column
        message = f"line {line_no}: {detail}" if line_no else detail
        if token:
            message += f" (token {token!r})"
        super().__init__(path, message)


class IasPathError(IasSyntaxError):
    """An .ias command references a path outside the SD-card namespace."""


class IasTooLargeError(QuincyError):
    """Materialization guard: an .ias program exceeds the allowed line count."""

    def __init__(self, line_count: int, max_lines: int | None = None) -> None:
        self.line_count = line_count
        self.max_lines = max_lines
        message = f"IAS program exceeds line limit: {line_count} lines"
        if max_lines is not None:
            message += f" (limit {max_lines})"
        super().__init__(message)


class PmdStructureError(FormatError):
    """Invalid .pmd binary layout, reported with its byte offset."""

    def __init__(
        self,
        path: PathLike,
        detail: str,
        offset: int = 0,
        segment_index: int | None = None,
    ) -> None:
        self.offset = offset
        self.segment_index = segment_index
        message = f"{detail} at byte offset {offset}"
        if segment_index is not None:
            message += f" in segment {segment_index}"
        super().__init__(path, message)


class SndFormatError(FormatError):
    """Invalid headerless 16-bit PCM audio data."""


class QrPayloadError(QuincyError):
    """A card QR payload is not a recognized !A/!B payload."""

    def __init__(self, raw: str, detail: str = "invalid QR payload") -> None:
        self.raw = raw
        super().__init__(f"{detail}: {raw!r}")


class UnromanizableAnswerError(QrPayloadError):
    """A Slovak answer token has no safe ASCII mapping for the robot."""

    def __init__(self, answer: str, raw: str = "") -> None:
        self.answer = answer
        super().__init__(raw or answer, f"cannot romanize quiz answer {answer!r}")


class UnreachablePointError(QuincyError):
    """A canvas coordinate has no achievable motor-angle pair."""

    def __init__(self, x_cm: float, y_cm: float) -> None:
        self.x_cm = x_cm
        self.y_cm = y_cm
        super().__init__(f"unreachable canvas point ({x_cm}, {y_cm}) cm")


class AudioEngineError(QuincyError):
    """A requested optional speech engine is unavailable or misconfigured.

    Both historical call styles are supported::

        AudioEngineError("message", engine="name")   # audio adapters
        AudioEngineError("name", "detail")           # format library
    """

    def __init__(
        self, first: str, second: str | None = None, *, engine: str | None = None
    ) -> None:
        if engine is not None:
            self.engine = engine
            self.detail = first
        else:
            self.engine = first
            self.detail = second or "audio engine unavailable"
        self.message = self.detail
        super().__init__(f"{self.detail}: engine {self.engine!r}")
