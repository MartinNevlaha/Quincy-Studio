"""QR payload, SK romanization and printable card-sheet tests.

Payload/romanization tests are pure and always run. Render tests use a tiny
in-memory ``qrcode`` stub so the layout code is exercised even when the
optional ``[gui]`` extra is absent; a real-qrcode smoke test skips in that case.
"""
from __future__ import annotations

import sys
import types

import pytest

from quincy_formats import Card, QrPayload, QrPayloadError, UnromanizableAnswerError
from quincy_studio.qr.payload import (
    format_payload,
    parse_payload,
    sk_answer_to_ascii,
)
from quincy_studio.qr.render import CardRenderError, render_card_sheet


# --------------------------------------------------------------------------- #
# payload.py — pure, always runs
# --------------------------------------------------------------------------- #
def test_format_payload_a_folder_returns_seven_character_raw():
    payload = format_payload("A", "zebra00")

    assert payload == QrPayload(kind="A", value="zebra00", suffix="", raw="!Azebra00")


def test_format_payload_b_answer_appends_six_zero_suffix():
    payload = format_payload("B", "s")

    assert payload == QrPayload(kind="B", value="s", suffix="000000", raw="!Bs000000")


@pytest.mark.parametrize("folder", ["strawbe", "zebra00", "monkey0", "cup0000"])
def test_parse_payload_a_roundtrips_observed_folder(folder):
    expected = format_payload("A", folder)

    assert parse_payload(expected.raw) == expected


@pytest.mark.parametrize(
    "token", ["s", "t", '"', "#", "%", "&", "(", "*", "+", ",", "-", ".", "[", "^", "$", "2", "3", "4", "5", "6"]
)
def test_parse_payload_b_roundtrips_observed_symbol_and_digit_tokens(token):
    expected = format_payload("B", token)

    assert parse_payload(expected.raw) == expected


def test_parse_payload_unknown_prefix_raises_qr_payload_error_with_context():
    with pytest.raises(QrPayloadError) as exc:
        parse_payload("!Czebra00")

    assert "!Czebra00" in str(exc.value)


def test_parse_payload_wrong_folder_length_raises_qr_payload_error():
    with pytest.raises(QrPayloadError):
        parse_payload("!Azebra0")


def test_parse_payload_b_wrong_suffix_raises_qr_payload_error():
    with pytest.raises(QrPayloadError):
        parse_payload("!Bs00000")


def test_format_payload_unknown_kind_raises_qr_payload_error():
    with pytest.raises(QrPayloadError):
        format_payload("C", "zebra00")


@pytest.mark.parametrize(
    "answer,expected",
    [
        ("ľ", "l"), ("š", "s"), ("č", "c"), ("ž", "z"), ("ť", "t"), ("ď", "d"),
        ("ň", "n"), ("ý", "y"), ("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"),
        ("ú", "u"), ("ä", "a"), ("ô", "o"), ("ŕ", "r"), ("ĺ", "l"),
        ("Ľ", "l"), ("Š", "s"), ("Č", "c"), ("Ž", "z"), ("Ť", "t"), ("Ď", "d"),
        ("Ň", "n"), ("Ý", "y"), ("Á", "a"), ("É", "e"), ("Í", "i"), ("Ó", "o"),
        ("Ú", "u"), ("Ä", "a"), ("Ô", "o"), ("Ŕ", "r"), ("Ĺ", "l"),
    ],
)
def test_sk_answer_to_ascii_diacritic_maps_to_lowercase_ascii(answer, expected):
    assert sk_answer_to_ascii(answer) == expected


@pytest.mark.parametrize("token", ["s", "#", "2", "[", ","])
def test_sk_answer_to_ascii_printable_ascii_is_unchanged(token):
    assert sk_answer_to_ascii(token) == token


def test_sk_answer_to_ascii_unmappable_raises_with_answer_in_context():
    with pytest.raises(UnromanizableAnswerError) as exc:
        sk_answer_to_ascii("Ω")

    assert "Ω" in str(exc.value)
    assert exc.value.answer == "Ω"


def test_sk_answer_to_ascii_empty_raises_unromanizable_answer_error():
    with pytest.raises(UnromanizableAnswerError):
        sk_answer_to_ascii("")


def test_sk_answer_to_ascii_multi_character_answer_raises():
    with pytest.raises(UnromanizableAnswerError):
        sk_answer_to_ascii("ab")


# --------------------------------------------------------------------------- #
# render.py — lazy qrcode, tiny stub keeps these runnable without the extra
# --------------------------------------------------------------------------- #
class _TinyQrCode:
    """Minimal stand-in for ``qrcode.QRCode`` returning a 3x3 matrix."""

    def __init__(self, **_kwargs):
        self.data = None

    def add_data(self, data):
        self.data = data

    def make(self, fit=True):
        assert fit is True

    def get_matrix(self):
        return [
            [True, False, True],
            [False, True, False],
            [True, True, True],
        ]


def _stub_qrcode(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "qrcode",
        types.SimpleNamespace(QRCode=_TinyQrCode),
    )


def _card(folder: str) -> Card:
    return Card(
        folder=folder,
        payload=format_payload("A", folder),
        program=f"/{folder}/01.ias",
        lessons=(),
        assets=(),
    )


def test_render_card_sheet_svg_contains_payload_label_and_slovak_header(tmp_path, monkeypatch):
    _stub_qrcode(monkeypatch)
    out_path = tmp_path / "karty.svg"

    render_card_sheet(
        [_card("strawbe")],
        out_path=out_path,
        labels={"!Astrawbe": "Slovenské písmeno Š"},
    )

    text = out_path.read_text(encoding="utf-8")
    assert "<svg" in text
    assert "JAZYK: SK" in text
    assert "Slovenské písmeno Š" in text
    assert "!Astrawbe" in text
    assert text.count("<rect") > 3, "QR modules should be drawn as rectangles"


def test_render_card_sheet_svg_english_header(tmp_path, monkeypatch):
    _stub_qrcode(monkeypatch)
    out_path = tmp_path / "cards_en.svg"

    render_card_sheet([_card("zebra00")], out_path=out_path, language="EN")

    assert "LANGUAGE: EN" in out_path.read_text(encoding="utf-8")


def test_render_card_sheet_svg_accepts_raw_payload_strings_and_sequence_labels(tmp_path, monkeypatch):
    _stub_qrcode(monkeypatch)
    out_path = tmp_path / "answers.svg"

    render_card_sheet(
        [format_payload("B", "s").raw, format_payload("B", "2").raw],
        out_path=out_path,
        labels=["Písmeno Š", "Číslo 2"],
    )

    text = out_path.read_text(encoding="utf-8")
    assert "Písmeno Š" in text
    assert "Číslo 2" in text


def test_render_card_sheet_unsupported_suffix_raises_card_render_error(tmp_path):
    with pytest.raises(CardRenderError):
        render_card_sheet([_card("strawbe")], out_path=tmp_path / "cards.txt")


def test_render_card_sheet_empty_cards_raises_card_render_error(tmp_path):
    with pytest.raises(CardRenderError):
        render_card_sheet([], out_path=tmp_path / "empty.svg")


def test_render_card_sheet_png_without_pillow_raises_card_render_error(tmp_path, monkeypatch):
    _stub_qrcode(monkeypatch)
    monkeypatch.setitem(sys.modules, "PIL", None)

    with pytest.raises(CardRenderError) as exc:
        render_card_sheet([_card("strawbe")], out_path=tmp_path / "cards.png")

    assert "Pillow" in str(exc.value)


def test_render_card_sheet_real_qrcode_writes_readable_svg(tmp_path):
    pytest.importorskip("qrcode", reason="qrcode is an optional [gui] extra")
    out_path = tmp_path / "real.svg"

    render_card_sheet([_card("strawbe")], out_path=out_path, dpi=96)

    assert "<svg" in out_path.read_text(encoding="utf-8")
