"""Writing in Chinese characters, typed with the computer's own Chinese keyboard.

The line is read the normal way (not key by key like German answers): a Chinese keyboard sends a whole phrase at
once, which the German paste guard would take for a paste. Pasting is stopped another way: on Linux and macOS the
terminal marks pasted text; on Windows the clipboard is locked while the line is typed, so there is nothing to paste
(and if another program is holding it, the answer is compared with what it holds instead)."""
from __future__ import annotations

import os
import unicodedata

from .. import ui
from ..answers import ALMOST, CORRECT, WRONG
from ..clipboard import locked_clipboard
from ..clipboard import text as clipboard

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


PASTE_MARK = "\x1b[20"  # a terminal wraps pasted text in ESC[200~ ... ESC[201~


def _guarded(prompt: str, **how) -> tuple[str, list[str]]:
    """One typed line with pasting shut off, and what could still have been pasted from (when not locked)."""
    with locked_clipboard() as held:
        ui.flush_input()  # keys, or a paste, sent while the sound was still playing
        before = "" if held else clipboard()
        typed = ui.ask(prompt, **how)
        return typed, [] if held else [before, clipboard()]


def _from_clipboard(typed: str, copied: str) -> bool:
    """The answer is in the copied text, or a copied phrase is in the answer."""
    typed, copied = strip(typed), strip(copied)
    return bool(typed) and has_characters(copied) and (typed in copied or (len(copied) >= 3 and copied in typed))


def ask(prompt: str) -> str | None:
    """One typed line, or None if it was pasted."""
    marking = os.name != "nt" and ui.console.is_terminal
    if marking:
        ui.console.file.write("\x1b[?2004h")
        ui.console.file.flush()
    try:
        typed, copied = _guarded(prompt)
    finally:
        if marking:
            ui.console.file.write("\x1b[?2004l")
            ui.console.file.flush()
    if PASTE_MARK not in typed and not any(_from_clipboard(typed, c) for c in copied):
        return typed
    ui.flush_input()  # the other lines of a long paste
    ui.refuse_paste("Type it with the Chinese keyboard. (If you did, copy some English word and type again.)"
                    if os.name == "nt" else "Type it with the Chinese keyboard.")
    return None


def ask_pinyin(prompt: str) -> str:
    """A typed pinyin or tone answer, '' if it was pasted. Read key by key, which catches long pastes and the
    terminal's paste marks; on Windows the clipboard is locked."""
    typed, could = _guarded(prompt, typed=True)
    plain = strip(typed).lower()
    for copied in (strip(c).lower() for c in could):
        if plain and copied and (plain == copied or len(plain) >= 4 and plain in copied):
            ui.refuse_paste()
            return ""
    return typed


def read(replay=None) -> str:
    """The typed characters, or '' for "don't know". With `replay`, r plays the sound again as everywhere else, and
    so does Enter on its own (easier on a Chinese keyboard). Pinyin letters are not graded, only pointed out."""
    while True:
        line = ask("Characters:")
        if line is None:
            continue
        typed = unicodedata.normalize("NFKC", line).strip()
        if typed.lower() in ui.QUIT_WORDS:  # full-width ｑ: ui.ask only knows the plain one
            raise ui.QuitSession
        if typed == ui.DONT_KNOW:
            return ""
        if replay and typed.lower() in ("", "r"):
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
