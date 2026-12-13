"""Slovak category knowledge base for the new-card authoring tool.

A tiny, human-editable seed of drawable object categories. Each category
carries its Slovak name, synonyms/diminutives/inflected forms used by the
NLP matcher, a proposed 7-character card folder, and child-appropriate text
(description + riddle) reused by the card-text generator. This module is
stdlib-only: no Qt, torch, numpy, or model is imported here.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path

from quincy_studio.ai.dataset import normalize_label


@dataclass(frozen=True, slots=True)
class Category:
    """One drawable object category, keyed by a stable ascii ``key``."""

    key: str
    name_sk: str
    synonyms_sk: tuple[str, ...]
    folder_hint: str
    description_sk: str
    riddle_sk: str
    riddle_answer_sk: str
    name_en: str | None = None


# Seed set: expand as the vocabulary grows. ``folder_hint`` is a 7-character
# QR !A folder suggestion (the user may override it in the wizard).
CATEGORIES: tuple[Category, ...] = (
    Category(
        key="cat",
        name_sk="mačka",
        synonyms_sk=("mačička", "mačku", "mačky", "mačke", "mačkou"),
        folder_hint="cat0000",
        description_sk=(
            "Mačka je domáce zvieratko. Má mäkkú srsť, výborný sluch "
            "a rada sa hrá."
        ),
        riddle_sk="Mám štyri labky, chvost a rada pradím. Vieš, kto som?",
        riddle_answer_sk="Správne, som mačka!",
    ),
    Category(
        key="apple",
        name_sk="jablko",
        synonyms_sk=("jablka", "jablku", "jablkom", "jablkách"),
        folder_hint="apple00",
        description_sk=(
            "Jablko je ovocie. Má červenú alebo zelenú šupku "
            "a je chutné a zdravé."
        ),
        riddle_sk=(
            "Som okrúhle ovocie, rastie na strome. Červené alebo zelené. "
            "Vieš, ako sa volám?"
        ),
        riddle_answer_sk="Správne, to je jablko!",
    ),
    Category(
        key="snake",
        name_sk="had",
        synonyms_sk=("hada", "hadík", "hadíka"),
        folder_hint="snake00",
        description_sk="Had má dlhé ohybné telo pokryté šupinami.",
        riddle_sk="Nemám nohy a predsa sa plazím. Keď sa zľaknem, zasyčím. Kto som?",
        riddle_answer_sk="Výborne, je to had!",
    ),
    Category(
        key="house",
        name_sk="dom",
        synonyms_sk=("domu", "domov", "dome", "domom"),
        folder_hint="house00",
        description_sk=(
            "Dom je budova, v ktorej ľudia bývajú. Má steny, strechu a dvere."
        ),
        riddle_sk=(
            "Mám steny, strechu a dvere. Ľudia v tom bývajú. Čo to je?"
        ),
        riddle_answer_sk="Správne, to je dom!",
    ),
)


@cache
def quickdraw_categories() -> tuple[Category, ...]:
    """Load the bilingual QuickDraw inventory, reusing the authored seed cards."""
    inventory = Path(__file__).with_name("quickdraw_categories.tsv")
    authored = {category.key: category for category in CATEGORIES}
    entries = [
        row.split("\t") for row in inventory.read_text(encoding="utf-8").splitlines()
        if row and not row.startswith("#")
    ]
    categories = []
    for index, (name_en, name_sk) in enumerate(entries):
        key = normalize_label(name_en)
        if key in authored:
            categories.append(authored[key])
            continue
        categories.append(Category(
            key=key,
            name_sk=name_sk,
            synonyms_sk=(),
            folder_hint=f"qd{index:05d}",
            description_sk=f"Na obrázku je {name_sk}.",
            riddle_sk="Ako sa volá obrázok, ktorý sme nakreslili?",
            riddle_answer_sk=f"Správne. Na obrázku je {name_sk}.",
            name_en=name_en,
        ))
    return tuple(categories)


def flux_categories() -> tuple[Category, ...]:
    """Extra card subjects do not change the 345 recognition labels."""
    return (*quickdraw_categories(), Category(
        key="saint_nicholas", name_sk="Mikuláš", name_en="Saint Nicholas",
        synonyms_sk=("Mikuláša", "svätý Mikuláš", "svätého Mikuláša"),
        folder_hint="mikulas",
        description_sk="Mikuláš má dlhú bielu bradu a vysokú čiapku s krížom.",
        riddle_sk="Každý rok v decembri nosím deťom sladkosti. Vieš, kto som?",
        riddle_answer_sk="Výborne! Je to Mikuláš.",
    ))
