"""Printable A4 QR card sheets with Slovak/English labels.

``qrcode`` is imported lazily; SVG needs nothing else, PNG needs Pillow. No
network access. HARDWARE_VALIDATION_PENDING: printed !A/!B codes and romanized
answer tokens must be scanned on the physical robot before publishing a set.
"""

from __future__ import annotations

import xml.sax.saxutils as sax
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from quincy_formats import Card, QrPayload

from .payload import parse_payload

A4_MM = (210, 297)
MARGIN_MM = 3
COLUMNS = 4
MAX_ROWS = 6
Entry = tuple[QrPayload, str, list[list[bool]]]


class CardRenderError(Exception):
    """Invalid option or missing optional dependency while rendering a sheet."""


def _card_entry(
    card: object, labels: Mapping[str, str] | Sequence[str] | None, index: int
) -> tuple[QrPayload, str]:
    if isinstance(card, Card):
        raw, fallback = card.payload.raw, card.folder
    elif isinstance(card, QrPayload):
        raw, fallback = card.raw, card.value
    elif isinstance(card, str):
        raw, fallback = card, parse_payload(card).value
    else:
        raise CardRenderError(f"unsupported card entry type {type(card).__name__}")
    payload = parse_payload(raw)
    if labels is None:
        return payload, fallback
    if isinstance(labels, Mapping):
        return payload, labels.get(raw, labels.get(payload.value, fallback))
    return payload, labels[index] if index < len(labels) else fallback

def qr_matrix(raw: str) -> list[list[bool]]:
    """Return the scannable matrix including a four-module quiet zone."""
    import qrcode  # lazy optional [gui] dependency

    qr = qrcode.QRCode(border=4)
    qr.add_data(raw)
    qr.make(fit=True)
    return qr.get_matrix()

def _layout(entries: list[Entry], dpi: int):
    scale = dpi / 25.4
    sheet_w, sheet_h = round(A4_MM[0] * scale), round(A4_MM[1] * scale)
    margin, header_h = round(MARGIN_MM * scale), round(10 * scale)
    rows = min(MAX_ROWS, max(1, (len(entries) + COLUMNS - 1) // COLUMNS))
    cell_w = (sheet_w - 2 * margin) // COLUMNS
    cell_h = (sheet_h - 2 * margin - header_h) // rows
    label_h = round(6 * scale)
    placements = []
    for index, (_payload, _label, matrix) in enumerate(entries):
        count = len(matrix)
        module = max(1, int(min(cell_w * 0.6, (cell_h - label_h) * 0.6) // max(1, count)))
        size = count * module
        x = margin + (index % COLUMNS) * cell_w + (cell_w - size) // 2
        y = margin + header_h + (index // COLUMNS) * cell_h + max(0, (cell_h - size - label_h) // 3)
        placements.append((x, y, module, y + size + round(2 * scale)))
    return sheet_w, sheet_h, margin, placements

def _dark_modules(matrix, x: int, y: int, module: int):
    for row_index, bits in enumerate(matrix):
        for col_index, dark in enumerate(bits):
            if dark:
                yield x + col_index * module, y + row_index * module

def _write_svg(entries, out_path: Path, language: str, dpi: int) -> None:
    sheet_w, sheet_h, margin, placements = _layout(entries, dpi)
    font = max(11, round(4 * dpi / 25.4))
    header = "JAZYK: SK" if language == "SK" else "LANGUAGE: EN"
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{A4_MM[0]}mm" '
        f'height="{A4_MM[1]}mm" viewBox="0 0 {sheet_w} {sheet_h}">',
        '<rect width="100%" height="100%" fill="#FFFFFF"/>',
        f'<text x="{margin}" y="{margin + font}" font-size="{font}" fill="#20262E">{header}</text>',
    ]
    text_style = (
        (0, "#20262E", "sans-serif"),
        (font, "#5A626B", "monospace"),
    )
    for (payload, label, matrix), (x, y, module, label_y) in zip(entries, placements):
        lines.append(f'<g aria-label="{sax.escape(payload.raw)}">')
        lines.extend(f'<rect x="{px}" y="{py}" width="{module}" height="{module}" fill="#000000"/>' for px, py in _dark_modules(matrix, x, y, module))
        lines.extend(
            f'<text x="{x}" y="{label_y + font + dy}" font-family="{family}" font-size="{font}" fill="{color}">{sax.escape(text)}</text>'
            for text, (dy, color, family) in zip((label, payload.raw), text_style)
        )
        lines.append("</g>")
    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")

def _write_png(entries, out_path: Path, language: str, dpi: int) -> None:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise CardRenderError("PNG needs Pillow ([gui] extra); export .svg instead") from exc
    sheet_w, sheet_h, margin, placements = _layout(entries, dpi)
    image = Image.new("RGB", (sheet_w, sheet_h), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", max(11, round(4 * dpi / 25.4)))
    except OSError:
        font = ImageFont.load_default()
    draw.text((margin, margin), "JAZYK: SK" if language == "SK" else "LANGUAGE: EN", fill="#20262E", font=font)
    for (payload, label, matrix), (x, y, module, label_y) in zip(entries, placements):
        for px, py in _dark_modules(matrix, x, y, module):
            draw.rectangle((px, py, px + module, py + module), fill="black")
        draw.text((x, label_y), label, fill="#20262E", font=font)
        draw.text((x, label_y + getattr(font, "size", 12)), payload.raw, fill="#5A626B", font=font)
    image.save(out_path, format="PNG")

def render_card_sheet(
    cards: Iterable[Card | QrPayload | str], *, out_path: str | Path,
    labels: Mapping[str, str] | Sequence[str] | None = None,
    language: str = "SK", dpi: int = 300,
) -> None:
    """Write a printable A4 QR sheet (SVG or PNG); SK/EN sheets stay separate.

    ``labels`` maps payload raw text (or card value) to visible text, or is a
    sequence parallel to ``cards``. ``language`` selects the SK/EN header.
    """
    out = Path(out_path)
    suffix = out.suffix.lower()
    if suffix not in {".svg", ".png"}:
        raise CardRenderError(f"unsupported sheet format {suffix!r}: expected '.svg' or '.png'")
    lang = language.upper()
    if lang not in {"SK", "EN"}:
        raise CardRenderError(f"unsupported sheet language {language!r}: expected 'SK' or 'EN'")
    entries: list[Entry] = []
    for index, card in enumerate(cards):
        payload, label = _card_entry(card, labels, index)
        entries.append((payload, label, qr_matrix(payload.raw)))
    if not entries:
        raise CardRenderError("card sheet is empty: at least one card is required")
    (_write_svg if suffix == ".svg" else _write_png)(entries, out, lang, dpi)
