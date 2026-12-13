"""Single-stroke block-letter paths for the localized SD spelling exercises."""

from math import ceil, dist
from string import ascii_uppercase
from unicodedata import normalize

from quincy_formats import PmdDrawing
from quincy_studio.importers.trace_to_pmd import paths_to_pmd


LETTER_NAMES = dict(zip(
    ascii_uppercase,
    ("a", "bé", "cé", "dé", "e", "ef", "gé", "há", "i", "jé", "ká", "el", "em",
     "en", "o", "pé", "kvé", "er", "es", "té", "u", "vé", "dvojité vé", "iks",
     "ypsilon", "zet"),
    strict=True,
))
LETTER_NAMES.update({
    "Á": "dlhé á", "Ä": "a s dvoma bodkami", "Č": "cé s mäkčeňom", "Ď": "dé s mäkčeňom",
    "É": "dlhé é", "Í": "dlhé í", "Ĺ": "dlhé el", "Ľ": "el s mäkčeňom",
    "Ň": "en s mäkčeňom", "Ó": "dlhé ó", "Ô": "o s vokáňom", "Ŕ": "dlhé er",
    "Š": "es s mäkčeňom", "Ť": "té s mäkčeňom", "Ú": "dlhé ú", "Ý": "dlhé ypsilon",
    "Ž": "zet s mäkčeňom",
})


# Digit pairs are x/y coordinates on a 4 by 6 grid. Separate paths lift the pen.
GLYPHS = {
    "A": "06 20 46/14 34", "B": "06 00 30 41 42 33 03/33 44 45 36 06",
    "C": "41 30 10 01 05 16 36 45", "D": "06 00 30 41 45 36 06",
    "E": "40 00 06 46/03 33", "F": "40 00 06/03 33",
    "G": "41 30 10 01 05 16 36 45 43 23", "H": "00 06/40 46/03 43",
    "I": "10 30/20 26/16 36", "J": "20 40 45 36 16 05",
    "K": "00 06/40 03 46", "L": "00 06 46",
    "M": "06 00 23 40 46", "N": "06 00 46 40",
    "O": "10 30 41 45 36 16 05 01 10", "P": "06 00 30 41 42 33 03",
    "Q": "10 30 41 45 36 16 05 01 10/34 46", "R": "06 00 30 41 42 33 03/23 46",
    "S": "41 30 10 01 02 13 33 44 45 36 16 05", "T": "00 40/20 26",
    "U": "00 05 16 36 45 40", "V": "00 26 40", "W": "00 16 23 36 40",
    "X": "00 46/40 06", "Y": "00 23 40/23 26", "Z": "00 40 06 46",
}

ACCENTS = {
    "\u0301": (((1.8, -1.1), (3.2, -2.6)),),            # acute
    "\u030c": (((0.9, -2.6), (2, -1.1), (3.1, -2.6)),), # caron
    "\u0302": (((0.9, -1.1), (2, -2.6), (3.1, -1.1)),), # circumflex
    "\u0308": (((1, -2), (1.35, -2)), ((2.65, -2), (3, -2))),
}


def draw_letter(letter: str, right: float, top: float, width: float, height: float, *, refine=False) -> PmdDrawing:
    """Write from the paper view where increasing motor-space x moves left."""
    base, *marks = normalize("NFD", letter)
    paths = [
        tuple((int(pair[0]), int(pair[1])) for pair in stroke.split())
        for stroke in GLYPHS[base].split("/")
    ]
    for mark in marks:
        paths.extend(ACCENTS[mark])
    strokes = []
    for path in paths:
        points = [(right - x * width / 4, top + y * height / 6) for x, y in path]
        dense = [points[0]]
        for start, end in zip(points, points[1:]):
            count = max(1, ceil(dist(start, end) / (0.10 if refine else 0.12)))
            for index in range(1, count + 1):
                share = index / count
                dense.append(tuple(a + (b - a) * share for a, b in zip(start, end)))
        strokes.append(dense)
    drawing = paths_to_pmd(strokes, refine=refine)
    if [len(segment.points) for segment in drawing.segments] != [len(stroke) for stroke in strokes]:
        raise ValueError(f"Unreachable motor coordinates for {letter!r}")
    return drawing
