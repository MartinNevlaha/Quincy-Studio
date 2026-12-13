"""Generate the successive C/a/b/c/e letter turns used on drawing cards."""
from __future__ import annotations

from functools import lru_cache
from unicodedata import normalize

from quincy_studio.authoring.lettering import LETTER_NAMES, draw_letter
from quincy_studio.content.models import QuizSpec
from quincy_studio.qr.payload import sk_answer_to_ascii


def _rows(title):
    text = " ".join(normalize("NFC", title).upper().split())
    if not text or any(c != " " and c not in LETTER_NAMES for c in text):
        raise ValueError(f"Názov na hláskovanie musí obsahovať písmená slovenskej abecedy. Zadané «{title}».")
    if len(text) <= 10:
        return (text,)
    middle = len(text) // 2
    cuts = [i for i, c in enumerate(text) if c == " " and max(i, len(text)-i-1) <= 12]
    split = min(cuts, key=lambda i: abs(i-middle), default=middle)
    rows = (text[:split].strip(), text[split:].strip())
    if max(map(len, rows)) > 12:
        raise ValueError("Na hláskovanie zvoľte kratší názov, ktorý sa zmestí do dvoch riadkov.")
    return rows


def letter_cards(titles):
    """Offer one reusable physical card per ASCII key, including accented variants."""
    labels = {}
    for title in titles:
        for row in _rows(title):
            for letter in row.replace(" ", ""):
                token = sk_answer_to_ascii(letter).lower()
                labels.setdefault(token, [token.upper()])
                if letter not in labels[token]:
                    labels[token].append(letter)
    return [(token, " / ".join(values)) for token, values in labels.items()]


@lru_cache(maxsize=256)
def _glyph(letter, right, top, width, height):
    return draw_letter(letter, right, top, width, height, refine=True)


def spelling_quiz(title: str, clue: str) -> tuple[QuizSpec, ...]:
    rows = _rows(title)
    # The picture ends at y=17 cm. Leave space above the baseline for accents.
    # Motor-space x decreases to the right as seen from the child's side.
    stride = min(1.0, 5.7 / max(map(len, rows)))
    width = stride * 0.76
    height = min(1.04 if len(rows) == 1 else 0.56, width * 1.65)
    letters = []
    for line, row in enumerate(rows):
        top = 17.82 if len(rows) == 1 else 17.36 + line * 0.93
        right = 3.0 + ((len(row) - 1) * stride + width) / 2
        for column, letter in enumerate(row):
            if letter != " ":
                letters.append((letter, _glyph(letter, right - column * stride, top, width, height)))

    intro = f"{clue} Vyhláskujme názov {title}. Prilož prvé písmeno."
    if not title.isascii():
        intro += " Použi kartičky bez dĺžňov a mäkčeňov."
    quizzes = []
    for index, (letter, drawing) in enumerate(letters):
        token = sk_answer_to_ascii(letter).lower()
        spoken = LETTER_NAMES[letter]
        hint = f"Nájdi kartičku s písmenom {spoken}."
        if not letter.isascii():
            hint = f"Hľadáme {spoken}. Prilož kartičku {LETTER_NAMES[token.upper()]}."
        next_step = ("Ktoré písmeno nasleduje?" if index + 1 < len(letters)
                     else f"Výborne! Napísali sme {title}.")
        quizzes.append(QuizSpec(
            token, intro if index == 0 else "", f"Správne. Napíšem {spoken}. {next_step}",
            hint, "Skús ešte raz. Hľadáme iné písmeno.", drawing=drawing,
        ))
    return tuple(quizzes)
