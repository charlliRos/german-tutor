"""Foul language (English, German or Indonesian) or obvious keyboard mashing in a typed answer: the app
answers it with a gentle reminder page (ui.ask), never with a punishment; the answer is graded as usual.
Kept conservative: real words that look like swear words (dick = thick, Mist, anjing = dog, babi = pig),
short or misspelt tries, and OSN answers (BSBS, a letter, a number) are never caught."""
from __future__ import annotations

import re

# Found anywhere in a word ("motherfucker", "dasarbangsat"), after repeated letters are squeezed ("fuuuck").
_INSIDE = ("fuck", "bitch", "cunt", "ashole", "arschloch", "hurensohn", "wichser", "scheise",
           "ngentot", "kontol", "bangsat", "bajingan")
# Only as a whole word: these letters also turn up inside honest words (shitake, Fichte).
_WHOLE = {"shit", "shity", "bulshit", "shits", "wtf", "stfu", "fck", "fk", "bastard", "fick", "ficken", "fotze",
          "memek", "goblok", "tolol", "bego", "kampret", "brengsek"}


def _squeeze(word: str) -> str:
    return re.sub(r"(.)\1+", r"\1", word)


def is_foul(text: str) -> bool:
    """True when `text` has a swear word in it."""
    text = text.lower().replace("ß", "ss").replace("*", "u")  # f*ck
    for word in re.findall(r"[a-zäöü]+", text):
        word = _squeeze(word)
        if word in _WHOLE or any(stem in word for stem in _INSIDE):
            return True
    return False


KEYBOARD_ROWS = ("qwertzuiop", "qwertyuiop", "asdfghjkl", "yxcvbnm", "zxcvbnm")
MASH_RUN = 5        # this many neighbouring keys in a row ("asdfg", "lkjhg"); "asdf" alone is too short to be sure
SAME_KEY = 4        # one letter this many times in a row ("jjjj")
NO_VOWEL = 6        # a word this long without a vowel ("bcdfgh"); "rhythm" has its y


def is_gibberish(text: str) -> bool:
    """True when `text` is obvious keyboard mashing."""
    for word in re.findall(r"[a-zäöü]+", text.lower()):
        if re.search(r"(.)\1{%d}" % (SAME_KEY - 1), word):
            return True
        if len(word) >= NO_VOWEL and not re.search(r"[aeiouyäöü]", word):
            return True
        if len(word) >= MASH_RUN and any(word in row or word[::-1] in row for row in KEYBOARD_ROWS):
            return True
    return False
