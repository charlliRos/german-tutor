"""Pinyin as a learner types it: tone numbers (ni3 hao3) or tone marks (nǐ hǎo)."""
from __future__ import annotations

import unicodedata

from ..answers import ALMOST, CORRECT, WRONG

MARKS = {"1": "̄", "2": "́", "3": "̌", "4": "̀"}
_DIAERESIS = "̈"


def _split(syllable: str) -> tuple[str, str]:
    return syllable[:-1], syllable[-1]


def _read(typed: str) -> tuple[str, list[tuple[int, str]], bool]:
    """(letters, [(number of letters before it, tone)], whether the tones were typed as numbers)."""
    letters, tones, numbers = [], [], False
    for char in unicodedata.normalize("NFD", typed.strip().lower().replace("u:", "v")):
        mark = next((t for t, m in MARKS.items() if m == char), None)
        if mark:
            tones.append((len(letters), mark))
        elif char == _DIAERESIS and letters and letters[-1] == "u":
            letters[-1] = "v"
        elif "a" <= char <= "z":
            letters.append(char)
        elif char in "12345":
            numbers = True
            if char != "5":
                tones.append((len(letters), char))
        elif char not in " '0-.":
            return "", [], False
    return "".join(letters), tones, numbers


def check(typed: str, expected: str) -> str:
    """CORRECT, ALMOST (right letters, a tone wrong or missing) or WRONG."""
    letters, tones, numbers = _read(typed)
    want, want_tones, erhua = "", [], False
    for part in expected.split():
        text, tone = _split(part)
        erhua = erhua or (text == "r" and tone == "5")
        want += text
        if tone != "5":
            want_tones.append((len(want), tone))
    if not letters or letters != want:
        return WRONG
    # A number stands after its syllable, so its place is checked; a mark sits inside it, so only the order is.
    if numbers and not erhua:
        return CORRECT if tones == want_tones else ALMOST
    return CORRECT if [t for _, t in tones] == [t for _, t in want_tones] else ALMOST


def marks(numbered: str) -> str:
    """"ni3 hao3" -> "nǐ hǎo"."""
    out = []
    for part in numbered.split():
        text, tone = _split(part)
        if tone in MARKS:
            # the mark goes on a or e, on the o of ou, otherwise on the last vowel
            at = next((text.index(v) for v in ("a", "e", "ou") if v in text),
                      max((i for i, c in enumerate(text) if c in "iouv"), default=None))
            if at is not None:
                text = text[:at + 1] + MARKS[tone] + text[at + 1:]
        out.append(unicodedata.normalize("NFC", text.replace("v", "u" + _DIAERESIS)))
    return " ".join(out)


def tones(numbered: str) -> str:
    return "".join(part[-1] for part in numbered.split())


def tone_answers(numbered: str, hanzi: str) -> set[str]:
    """The accepted tone numbers for a word: the dictionary's, and how it is said when tones change
    (third before third; 不 before a fourth; 一 before other tones)."""
    base = list(tones(numbered))
    said = list(base)
    for i in range(len(base) - 1):
        nxt = base[i + 1]
        if base[i] == "3" and nxt == "3":
            said[i] = "2"
        elif hanzi[i:i + 1] == "不" and nxt == "4":
            said[i] = "2"
        elif hanzi[i:i + 1] == "一":
            said[i] = "2" if nxt == "4" else "4" if nxt in "123" else said[i]
    return {"".join(base), "".join(said)}
