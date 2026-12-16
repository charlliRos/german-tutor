"""Writing in Chinese characters, typed with the computer's own Chinese keyboard.

The line is read the normal way (not key by key like German answers): a Chinese keyboard sends a whole phrase at
once, which the paste guard would throw away."""
from __future__ import annotations

import os
import unicodedata

from .. import ui
from ..answers import ALMOST, CORRECT, WRONG

SETUP = {
    "nt": "1. Windows Settings → Time & language → Language & region → Add a language → Chinese (Simplified).\n"
          "2. Press the Windows key + Space to switch between English and Chinese.\n"
          "3. With Chinese on, type the pinyin (zhongwen) and pick the characters by number or Space.\n"
          "   Shift switches the Chinese keyboard between 中 and 英.",
    "other": "1. In the computer's keyboard settings, add a Chinese (Simplified, Pinyin) input method.\n"
             "2. Switch to it, type the pinyin (zhongwen) and pick the characters by number or Space.",
}


def setup_steps() -> str:
    return SETUP["nt" if os.name == "nt" else "other"]


def has_characters(text: str) -> bool:
    return any("㐀" <= c <= "鿿" for c in text)


def strip(text: str) -> str:
    """Only the characters and digits: punctuation and spaces don't count."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if c.isalnum())


def read(replay=None) -> str:
    """The typed characters, or '' for "don't know". With `replay`, Enter on its own plays the sound again (a
    letter like r would become a character on a Chinese keyboard). Pinyin letters are not graded, only pointed out."""
    while True:
        typed = unicodedata.normalize("NFKC", ui.ask("Characters:")).strip()
        if typed.lower() in ui.QUIT_WORDS:  # full-width ｑ: ui.ask only knows the plain one
            raise ui.QuitSession
        if typed == ui.DONT_KNOW:
            return ""
        if replay and not typed:
            replay()
        elif has_characters(typed):
            return strip(typed)
        elif typed:
            ui.console.print("[hint]Those are letters. Pick the characters with Space or a number, then press "
                             "Enter. Keyboard still English? Windows key + Space, or Shift for 中/英.[/]")
        else:
            ui.console.print(f"[hint]Type the characters, or {ui.DONT_KNOW} if you don't know.[/]")


def grade_word(words, typed: str, word) -> str:
    """ALMOST: a different word that is said exactly the same way."""
    if typed == strip(word.hanzi):
        return CORRECT
    if any(w.pinyin == word.pinyin and strip(w.hanzi) == typed for w in words):
        return ALMOST
    return WRONG


def grade_sentence(typed: str, sentence: str) -> str:
    return CORRECT if typed == strip(sentence) else WRONG
