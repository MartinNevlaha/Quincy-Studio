"""QR payload formatting/parsing and Slovak answer romanization.

Payloads are the observed ``!A<7-char-folder>`` and ``!B<ASCII>000000``
texts (``README.md:23-32``). Parsing and formatting are pure stdlib operations.

HARDWARE_VALIDATION_PENDING: the robot's acceptance of generated 7-char folder
IDs and of ``!B`` tokens produced by SK diacritic romanization is unverified;
test printed cards on the physical device before publishing a content set.
"""

from __future__ import annotations

from quincy_formats import QrPayload, QrPayloadError, UnromanizableAnswerError

FOLDER_LENGTH = 7
ANSWER_SUFFIX = "000000"

# SK diacritics -> the single ASCII token observed in quiz C: answers.
# Uppercase letters fold to lowercase because the observed vocabulary is
# lowercase ASCII (HARDWARE_VALIDATION_PENDING for uppercase cards).
_SK_TO_ASCII = {
    "á": "a", "ä": "a", "č": "c", "ď": "d", "é": "e", "í": "i",
    "ĺ": "l", "ľ": "l", "ň": "n", "ó": "o", "ô": "o", "ŕ": "r",
    "š": "s", "ť": "t", "ú": "u", "ý": "y", "ž": "z",
    "Á": "a", "Ä": "a", "Č": "c", "Ď": "d", "É": "e", "Í": "i",
    "Ĺ": "l", "Ľ": "l", "Ň": "n", "Ó": "o", "Ô": "o", "Ŕ": "r",
    "Š": "s", "Ť": "t", "Ú": "u", "Ý": "y", "Ž": "z",
}


def _require_folder(value: str, raw: str) -> None:
    if len(value) != FOLDER_LENGTH or not all(
        char.isascii() and char.isalnum() for char in value
    ):
        raise QrPayloadError(
            raw, f"folder must be exactly {FOLDER_LENGTH} ASCII letters or digits"
        )


def _require_answer(value: str, raw: str) -> None:
    if len(value) != 1 or not 0x20 <= ord(value) <= 0x7E:
        raise QrPayloadError(raw, "answer must be one printable ASCII character")


def format_payload(kind: str, value: str) -> QrPayload:
    """Format a QR payload from a card folder (``A``) or answer token (``B``)."""
    if kind == "A":
        raw = f"!A{value}"
        _require_folder(value, raw)
        return QrPayload(kind="A", value=value, suffix="", raw=raw)
    if kind == "B":
        raw = f"!B{value}{ANSWER_SUFFIX}"
        _require_answer(value, raw)
        return QrPayload(kind="B", value=value, suffix=ANSWER_SUFFIX, raw=raw)
    raise QrPayloadError(f"!{kind}{value}", f"unknown QR payload kind {kind!r}")


def parse_payload(raw: str) -> QrPayload:
    """Parse an observed ``!A``/``!B`` decoded QR string into a QrPayload."""
    if not isinstance(raw, str) or not raw:
        raise QrPayloadError(str(raw), "empty QR payload")
    if raw.startswith("!A"):
        value = raw[2:]
        _require_folder(value, raw)
        return QrPayload(kind="A", value=value, suffix="", raw=raw)
    if raw.startswith("!B"):
        body = raw[2:]
        if len(body) != 1 + len(ANSWER_SUFFIX) or not body.endswith(ANSWER_SUFFIX):
            raise QrPayloadError(
                raw, f"B payload must be one ASCII character followed by {ANSWER_SUFFIX!r}"
            )
        value = body[0]
        _require_answer(value, raw)
        return QrPayload(kind="B", value=value, suffix=ANSWER_SUFFIX, raw=raw)
    raise QrPayloadError(raw, "unknown QR payload prefix (expected '!A' or '!B')")


def sk_answer_to_ascii(answer: str) -> str:
    """Romanize a single Slovak quiz answer to the robot's ASCII token.

    HARDWARE_VALIDATION_PENDING: the ``!B`` vocabulary of romanized tokens
    (e.g. ``Š -> s``) must be confirmed by scanning a printed card on hardware.
    """
    if not isinstance(answer, str) or not answer:
        raise UnromanizableAnswerError(str(answer))
    if len(answer) == 1 and 0x20 <= ord(answer) <= 0x7E:
        return answer
    mapped = "".join(_SK_TO_ASCII.get(char, char) for char in answer)
    if len(mapped) != 1 or not 0x20 <= ord(mapped) <= 0x7E:
        raise UnromanizableAnswerError(answer)
    return mapped
