"""The word list (content/zh/words.json, built by tools/build_zh.py), in the order words are taught."""
from __future__ import annotations

import json
from dataclasses import dataclass

from ..config import ROOT

ZH_DIR = ROOT / "content" / "zh"
_FIRST_POS = ("Pron", "Num", "V", "Adj", "N")  # within a level: the words a sentence is built from first


@dataclass(frozen=True)
class Word:
    id: str
    hanzi: str
    pinyin: str
    en: str
    level: int
    pos: str
    measure: tuple[str, ...] = ()


def starters() -> list[str]:
    return json.loads((ZH_DIR / "starter.json").read_text(encoding="utf-8"))


def load() -> list[Word]:
    """The starter words, then each level: short words first, by kind of word."""
    raw = json.loads((ZH_DIR / "words.json").read_text(encoding="utf-8"))
    first = {hanzi: i for i, hanzi in enumerate(starters())}
    taken: set[str] = set()

    def order(w: dict) -> tuple:
        place = first.get(w["hanzi"])
        if place is not None and w["hanzi"] not in taken:
            taken.add(w["hanzi"])
            return (0, place, 0, 0)
        pos = w["pos"].split("/")[0]
        return (w["level"], len(w["hanzi"]), _FIRST_POS.index(pos) if pos in _FIRST_POS else len(_FIRST_POS), 0)

    keyed = [(order(w), i, w) for i, w in enumerate(raw)]
    return [Word(**{**w, "measure": tuple(w["measure"])}) for _, _, w in sorted(keyed, key=lambda k: k[:2])]
