"""Small terminal helpers on top of rich: theme, prompts, key choices, layout."""
from __future__ import annotations

import contextlib
import os
import sys
import time
import unicodedata
from collections.abc import Callable
from contextlib import contextmanager

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from . import clipboard
from .answers import ALMOST, CORRECT, WRONG
from .foul import is_foul, is_gibberish

# Named styles that stay readable on dark AND light terminal backgrounds (no yellow, no dim).
THEME = Theme({
    "de": "cyan",
    "de.word": "bold cyan",
    "en": "green",
    "note": "magenta",
    "hint": "grey50",
    "key": "bold blue",
    "good": "bold green",
    "almost": "bold dark_orange",
    "bad": "bold red",
    "rec": "bold red",
    "warn": "dark_orange",
})
# Output sent to a file or `more` on Windows uses an old code page: show "?" for symbols it lacks instead of crashing.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
console = Console(highlight=False, theme=THEME)

QUIT_WORDS = {"q", ":q", ":quit", ":exit"}
QUIT_HINT = "[hint](q = stop)[/]"

# Emoji and symbols only where the terminal can show them (Windows Terminal, VS Code, most Linux/macOS terminals).
FANCY = bool(os.environ.get("WT_SESSION") or os.environ.get("TERM_PROGRAM")) or (
    os.name != "nt" and os.environ.get("TERM", "") not in ("linux", "dumb", ""))
_ICONS = {"fire": ("🔥", "*"), "mic": ("🎤", "(mic)"), "ok": ("✔", "OK"), "almost": ("≈", "~"),
          "bad": ("✘", "X"), "play": ("▶", ">"), "rec": ("●", "(rec)"), "party": ("🎉", "!"),
          "book": ("📖", "*"), "done": ("✓", "done"), "day": ("■", "#"), "no_day": ("·", "."),
          "current": ("◀", "<"), "news": ("📣", ">>")}


def icon(name: str) -> str:
    fancy, plain = _ICONS[name]
    return fancy if FANCY else plain


def umlaut_tip() -> str:
    return "[hint]No ä ö ü ß on your keyboard? Type ae oe ue ss.[/]"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


class QuitSession(Exception):
    """The user typed q (or pressed Ctrl+C / closed input) to leave the current activity."""


@contextmanager
def graded(outcome: str):
    """Around the screen shown after an answer is graded: a stop there carries the grade (stop.outcome),
    so the caller can save it before stopping."""
    try:
        yield
    except QuitSession as stop:
        stop.outcome = outcome
        raise


def verdict(outcome: str) -> tuple[str, str]:
    """(colour, label) for a graded answer: ("good", "✓ Correct!")."""
    return {CORRECT: ("good", f"{icon('ok')} Correct!"), ALMOST: ("almost", f"{icon('almost')} Almost"),
            WRONG: ("bad", f"{icon('bad')} Not quite")}[outcome]


def ask_graded(ask: Callable[[], str]) -> tuple[str, QuitSession | None]:
    """ask() one question. A stop after it was graded (see graded()) is handed back instead of raised, so the
    caller saves the grade first and then raises it: (outcome, stop or None)."""
    try:
        return ask(), None
    except QuitSession as stop:
        if not hasattr(stop, "outcome"):
            raise  # stopped before answering
        return stop.outcome, stop


NEWS = [None]  # main.py sets this: news from the others on the Wi-Fi, shown at the top of the next screen


def clear() -> None:
    """Clear the screen AND the scroll-back, so earlier answers can't be scrolled up to.
    News from the others on the Wi-Fi ("Anna just finished a warm-up") goes at the top: between
    screens, never in the middle of a question."""
    console.clear()
    if console.is_terminal:
        console.file.write("\x1b[3J")
        console.file.flush()
    for line in NEWS[0]() if NEWS[0] else []:
        console.print(f"[bold magenta]{icon('news')} {escape(line)}[/]")


def flush_input() -> None:
    """Throw away keys pressed while audio was playing, so an impatient Enter doesn't skip the next step."""
    if not sys.stdin or not sys.stdin.isatty():
        return
    try:
        if os.name == "nt":
            import msvcrt
            while msvcrt.kbhit():
                msvcrt.getwch()
        else:
            import termios
            termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:
        pass


@contextlib.contextmanager
def echo_off():
    """On Linux and macOS the terminal prints keys typed while audio plays (and they are thrown away after): switch
    the echo off for the moment. Windows doesn't echo, so nothing to do there."""
    saved = None
    if os.name != "nt" and sys.stdin and sys.stdin.isatty():
        try:
            import termios
            saved = termios.tcgetattr(sys.stdin)
            quiet = termios.tcgetattr(sys.stdin)
            quiet[3] &= ~termios.ECHO
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, quiet)
        except Exception:
            saved = None
    try:
        yield
    finally:
        if saved is not None:
            try:
                import termios
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, saved)
            except Exception:
                pass


def key_pressed() -> bool:
    """True if a key (Enter on Linux/macOS) is waiting; used to skip audio."""
    if not sys.stdin or not sys.stdin.isatty():
        return False
    try:
        if os.name == "nt":
            import msvcrt
            return msvcrt.kbhit()
        import select
        return bool(select.select([sys.stdin], [], [], 0)[0])
    except Exception:
        return False


# Practice time: the time between answers, with one long pause counted as at most IDLE_LIMIT
# (so walking away from the screen doesn't add an hour).
IDLE_LIMIT = 5 * 60
_clock = {"since": time.monotonic(), "seconds": 0.0}


def start_clock() -> None:
    _clock.update(since=time.monotonic(), seconds=0.0)


def _tick() -> None:
    now = time.monotonic()
    _clock["seconds"] += min(now - _clock["since"], IDLE_LIMIT)
    _clock["since"] = now


def clock_seconds() -> int:
    """Active seconds since start_clock()."""
    _tick()
    return round(_clock["seconds"])


# Held-down Enter: Windows repeats the key about 30 times a second, which used to answer and skip
# several questions at once. Every prompt first waits until Enter is let go, then ignores keys for a
# moment after the last one, so one press = one step.
# Seconds. Windows sees a held key directly, so the mute only has to catch a quick double press;
# elsewhere it must outlast the delay before a held key starts repeating (about half a second).
MUTE_AFTER_KEY = 0.25 if os.name == "nt" else 0.7
REPEAT_GAP = 0.15  # keys closer together than this are a held or mashed key
_last_key = [0.0]  # when the last key reached us (read or thrown away)


def _enter_held() -> bool:
    """True while the Enter key is physically down (Windows only; elsewhere the timing does the job)."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x0D) & 0x8000)
    except Exception:
        return False


_RECORD = []


def _input_record():
    """The Windows console INPUT_RECORD (only its key-event part), made once."""
    if not _RECORD:
        import ctypes
        from ctypes import wintypes

        class KeyEvent(ctypes.Structure):
            _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD), ("vkey", wintypes.WORD),
                        ("scan", wintypes.WORD), ("char", wintypes.WCHAR), ("state", wintypes.DWORD)]

        class InputRecord(ctypes.Structure):
            _fields_ = [("type", wintypes.WORD), ("key", KeyEvent)]

        _RECORD.append(InputRecord)
    return _RECORD[0]


def lock_console():
    """Windows' classic console: switch off selecting and right-click pasting with the mouse (QuickEdit).
    Returns a function that switches it back. Windows Terminal ignores this: there, pasting is caught
    by the answer prompts (see PASTE_BURST)."""
    if os.name != "nt" or not sys.stdin or not sys.stdin.isatty():
        return lambda: None
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.windll.kernel32
        hin, mode = kernel32.GetStdHandle(-10), wintypes.DWORD()
        if not kernel32.GetConsoleMode(hin, ctypes.byref(mode)):
            return lambda: None
        old = mode.value
        kernel32.SetConsoleMode(hin, (old | 0x0080) & ~0x0040)  # extended flags on, QuickEdit off
        return lambda: kernel32.SetConsoleMode(hin, old)
    except Exception:
        return lambda: None


def waiting_text() -> str:
    """Windows: the characters typed but not read yet. It only looks, so the prompt still gets every key.
    Elsewhere keys only arrive with Enter: ''."""
    if os.name != "nt" or not sys.stdin or not sys.stdin.isatty():
        return ""
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.windll.kernel32
        records, count = (_input_record() * 256)(), wintypes.DWORD()
        if not kernel32.PeekConsoleInputW(kernel32.GetStdHandle(-10), records, 256, ctypes.byref(count)):
            return ""
        return "".join(r.key.char for r in records[: count.value] if r.type == 1 and r.key.down and r.key.char != "\x00")
    except Exception:
        return ""


def typing_waiting() -> bool:
    """Windows: True if the next waiting key is a letter (the kid has started typing an answer), not Enter."""
    text = waiting_text()
    return bool(text) and text[0] not in "\r\n"


def drop_enters() -> None:
    """After audio: throw away Enter presses, but keep an answer the kid has already started typing."""
    if not typing_waiting():
        flush_input()


BUZZ = [None]  # main.py sets this to the "not so fast" sound effect


class _Drain:
    """Throws away keys pressed too early. Buzzes once if Enter is held down or mashed;
    one early press is ignored quietly."""

    def __init__(self) -> None:
        self.buzzed = False
        self.held_since: float | None = None
        self.last_typed = 0.0
        self.typing = False  # the kid started typing an answer: leave the keys for the prompt

    def keys_waiting(self) -> bool:
        """True if keys were waiting (now thrown away) or Enter is still held down."""
        now = time.monotonic()
        typed, held = key_pressed(), _enter_held()
        if typed and typing_waiting():
            self.typing = True
            return False
        self.held_since = (self.held_since or now) if held else None
        held_long = held and now - self.held_since > 0.1  # a new press shows as "held" just before its key arrives
        if typed:
            flush_input()
            repeating = now - max(self.last_typed, _last_key[0]) < REPEAT_GAP
            self.last_typed = now
            if (repeating or held_long) and not self.buzzed and BUZZ[0]:
                self.buzzed = True
                BUZZ[0]()
        if typed or held_long:
            _last_key[0] = now
        return typed or held


def settle() -> None:
    """Before a prompt: drop keys pressed too early, and wait until a held-down Enter is let go."""
    if not console.is_terminal or not sys.stdin or not sys.stdin.isatty():
        return
    drain = _Drain()
    try:
        while True:
            waiting = drain.keys_waiting()
            if drain.typing or (not waiting and time.monotonic() - _last_key[0] >= MUTE_AFTER_KEY):
                return
            time.sleep(0.02)
    except KeyboardInterrupt:
        console.print()
        raise QuitSession from None


def pause(seconds: float, skippable: bool = False) -> None:
    """A moment to read the screen. With skippable, a fresh Enter press goes on straight away.
    Ctrl+C here stops the activity like q (not the whole app)."""
    if not console.is_terminal:
        return
    end = time.monotonic() + seconds
    drain = _Drain()
    try:
        while (now := time.monotonic()) < end:
            # A fresh press: quiet long enough before it, and not a key that's been held down all along.
            held_all_along = drain.held_since is not None and now - drain.held_since > 0.1
            if skippable and key_pressed() and now - _last_key[0] >= MUTE_AFTER_KEY and not held_all_along:
                drop_enters()
                _last_key[0] = now
                return
            drain.keys_waiting()
            time.sleep(0.02)
    except KeyboardInterrupt:
        console.print()
        raise QuitSession from None


# No pasting: a terminal can't switch paste off, but pasted text arrives all at once and typing doesn't,
# so answers are read key by key and a burst of keys is thrown away.
PASTE_BURST = 10    # keys arriving together: more than anyone can type at once
PASTE_QUIET = 0.3   # seconds without keys that end a paste (a long one arrives in pieces)
PASTE_START = 0.15  # keys typed this shortly before a paste belong to it
_pastes = [0]       # paste attempts so far (callers compare before and after a question)


def paste_count() -> int:
    return _pastes[0]


def refuse_paste(what: str = "Pasted text is thrown away. Type it yourself.") -> None:
    """Count, show and buzz a paste."""
    _pastes[0] += 1
    console.print(f"[bad]{icon('bad')} No pasting![/] [warn]{what}[/]")
    if BUZZ[0]:
        BUZZ[0]()


class _LineEditor:
    """Echoes typed keys after the prompt and can take the last one back, also across a wrapped line.
    The cursor is always right after the text, never in the pending-wrap spot at the end of a row."""

    def __init__(self, prompt: str):
        self.prompt = Text.from_markup(f"[bold]{prompt}[/] " if prompt else "")
        self.chars: list[str] = []
        self.times: list[float] = []
        self.can_redraw = True  # the rows above the prompt are still the ones printed before it

    def _width(self) -> int:
        try:
            return os.get_terminal_size(console.file.fileno()).columns
        except (OSError, ValueError, AttributeError):
            return console.width

    def _pos(self) -> int:
        return self.prompt.cell_len + len(self.chars)

    def _write(self, text: str) -> None:
        console.file.write(text)
        if self._pos() and self._pos() % self._width() == 0:
            console.file.write(" \r")  # a row just filled up: go to the start of the next one
        console.file.flush()

    def start(self) -> None:
        console.print(self.prompt, end="", soft_wrap=True)
        self._write("".join(self.chars))

    def add(self, ch: str) -> None:
        self.chars.append(ch)
        self.times.append(time.monotonic())
        self._write(ch)

    def backspace(self) -> None:
        if not self.chars:
            return
        at_row_start = self._pos() % self._width() == 0
        self.chars.pop()
        self.times.pop()
        if at_row_start:  # the last key is at the end of the row above
            console.file.write(f"\x1b[A\x1b[{self._width()}G\x1b[K")
        else:
            console.file.write("\b \b")
        console.file.flush()

    def redraw_above(self, lines: list[str]) -> None:
        """Rewrite the rows just above the prompt (e.g. a live scoreboard) and put the cursor back.
        Each line must fit on one row."""
        if not self.can_redraw or not lines:
            return
        up = len(lines) + self._pos() // self._width()
        console.file.write(f"\x1b7\x1b[{up}A\r" + "".join(f"{line}\x1b[K\x1b[B\r" for line in lines) + "\x1b8")
        console.file.flush()

    def pasted(self, since: float) -> None:
        """Throw away a paste (and the keys just before it that belong to it) and say so."""
        self.can_redraw = False  # the warning now sits between the prompt and what was above it
        cutoff = since - PASTE_START
        while self.times and self.times[-1] >= cutoff:
            self.chars.pop()
            self.times.pop()
        console.file.write("\r\n")
        refuse_paste("Pasted text is thrown away and counts as skipping. Type it yourself.")
        self.start()

    def finish(self) -> str:
        console.file.write("\r\n")
        console.file.flush()
        return "".join(self.chars)


def _is_paste(chars: list[str]) -> bool:
    return sum(1 for c in chars if c >= " " and c != "\x7f") > PASTE_BURST


def _typed_keys(chars: list[str], editor: _LineEditor) -> str | None:
    """Apply one batch of typed characters. Returns the line once Enter is pressed."""
    for c in chars:
        if c in "\r\n":
            return editor.finish()
        if c == "\x03":
            raise KeyboardInterrupt
        if c == "\x04" and not editor.chars:
            raise EOFError
        if c in "\b\x7f":
            editor.backspace()
        elif c >= " ":
            editor.add(c)
    return None


IDLE_EVERY = 0.25  # seconds: how often on_idle runs while nothing is typed


def _read_typed_windows(editor: _LineEditor, on_idle=None) -> str:
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.windll.kernel32
    hin, hout = kernel32.GetStdHandle(-10), kernel32.GetStdHandle(-11)
    in_mode, out_mode = wintypes.DWORD(), wintypes.DWORD()
    kernel32.GetConsoleMode(hin, ctypes.byref(in_mode))
    if kernel32.GetConsoleMode(hout, ctypes.byref(out_mode)):
        kernel32.SetConsoleMode(hout, out_mode.value | 0x0004)  # understand cursor moves (\x1b[A)
    records, count = (_input_record() * 256)(), wintypes.DWORD()

    def batch() -> list[str]:
        if not kernel32.ReadConsoleInputW(hin, records, 256, ctypes.byref(count)):
            raise EOFError
        return list("".join(r.key.char * max(1, r.key.repeat) for r in records[: count.value]
                            if r.type == 1 and r.key.down and r.key.char != "\x00"))

    # Keys one by one, no echo; Ctrl+C arrives as a key (processed, line, echo and VT input off).
    kernel32.SetConsoleMode(hin, in_mode.value & ~(0x0001 | 0x0002 | 0x0004 | 0x0200))
    try:
        editor.start()
        while True:
            while on_idle and kernel32.WaitForSingleObject(hin, int(IDLE_EVERY * 1000)) != 0:
                on_idle(editor)
            chars = batch()
            if _is_paste(chars):
                since = time.monotonic()
                while kernel32.WaitForSingleObject(hin, int(PASTE_QUIET * 1000)) == 0:
                    batch()  # the rest of the paste
                editor.pasted(since)
                continue
            line = _typed_keys(chars, editor)
            if line is not None:
                return line
    finally:
        kernel32.SetConsoleMode(hin, in_mode.value)


def _read_typed_posix(editor: _LineEditor, on_idle=None) -> str:
    import codecs
    import re
    import select
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    escapes = re.compile(r"\x1b(\[[0-9;?]*[ -/]*[@-~]|O.|.)?")  # arrow keys and the like

    def batch() -> str:
        data = os.read(fd, 4096)
        if not data:
            raise EOFError
        return decoder.decode(data)

    try:
        tty.setcbreak(fd)  # keys one by one, no echo; Ctrl+C still stops
        console.file.write("\x1b[?2004h")  # bracketed paste: the terminal marks pasted text
        editor.start()
        while True:
            while on_idle and not select.select([fd], [], [], IDLE_EVERY)[0]:
                on_idle(editor)
            text = batch()
            if "\x1b[200~" in text or _is_paste(list(escapes.sub("", text))):
                since = time.monotonic()
                while select.select([fd], [], [], PASTE_QUIET)[0]:
                    batch()  # the rest of the paste
                editor.pasted(since)
                continue
            line = _typed_keys(list(escapes.sub("", text)), editor)
            if line is not None:
                return line
    finally:
        console.file.write("\x1b[?2004l")
        console.file.flush()
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _read_typed(prompt: str, on_idle=None) -> str:
    """Like input(), but pasted text is thrown away (see PASTE_BURST), and on Windows the clipboard is locked
    while the line is typed, so that a short paste can't get through either. on_idle(editor) runs every
    IDLE_EVERY seconds while nothing is typed (e.g. to redraw a live scoreboard with editor.redraw_above)."""
    if not console.is_terminal or not sys.stdin or not sys.stdin.isatty():
        return console.input(f"[bold]{prompt}[/] " if prompt else "")
    editor = _LineEditor(prompt)
    reader = _read_typed_windows if os.name == "nt" else _read_typed_posix
    copied = clipboard.text().strip()  # read before the lock
    with clipboard.locked_clipboard():
        # pasted before the lock, while a sound was playing: those keys are still waiting
        if len(copied) >= 2 and copied in waiting_text():
            flush_input()
            refuse_paste()
        return reader(editor, on_idle)


def _read(prompt: str, wait_for_quiet: bool = True, typed: bool = False, on_idle=None) -> str:
    if wait_for_quiet:
        settle()
    try:
        if typed:
            return _read_typed(prompt, on_idle)
        return console.input(f"[bold]{prompt}[/] " if prompt else "")
    except (EOFError, KeyboardInterrupt):
        console.print()
        raise QuitSession from None
    finally:
        _last_key[0] = time.monotonic()
        _tick()


def ask(prompt: str, wait_for_quiet: bool = True, typed: bool = False, on_idle=None, lang: str = "en") -> str:
    """One line. With typed, pasting is caught (for answers; see paste_count()), and an answer with foul
    language or obvious keyboard mashing in it gets a gentle reminder page from the mascot (in `lang`: "en",
    or "id" for OSN) before it's graded as usual."""
    value = _read(prompt, wait_for_quiet, typed, on_idle).strip()
    if value.lower() in QUIT_WORDS:
        raise QuitSession
    if typed and is_foul(value):
        gentle_reminder(lang, "foul")
    elif typed and is_gibberish(value):
        gentle_reminder(lang, "gibberish")
    return value


GENTLE = {  # (lang, why) -> (heading, what Fritz and Pip say)
    ("en", "foul"): ("Let's take a breath",
                     "That answer had some strong words in it. Getting things wrong is part of learning, and "
                     "it's OK to feel frustrated."),
    ("en", "gibberish"): ("Let's take a breath",
                          "That looked like random keys. It's OK not to know something: that's why you're "
                          "learning it."),
    ("id", "foul"): ("Tarik napas dulu",
                     "Jawabanmu tadi memakai kata-kata kasar. Salah itu bagian dari belajar, dan wajar kalau "
                     "merasa kesal."),
    ("id", "gibberish"): ("Tarik napas dulu",
                          "Sepertinya tadi tombolnya ditekan asal. Tidak apa-apa kalau belum tahu: justru itu "
                          "yang sedang kamu pelajari."),
}
GENTLE_END = {
    "en": ("If you don't know an answer, type {dont_know} and you'll see it. Take a deep breath, then let's go on.",
           "go on"),
    "id": ("Kalau tidak tahu jawabannya, ketik {dont_know} dan jawabannya akan ditunjukkan. Tarik napas "
           "dalam-dalam, lalu kita lanjut.", "lanjut"),
}


def gentle_reminder(lang: str = "en", why: str = "foul") -> None:
    """A calm page from Fritz and Pip after foul language or keyboard mashing: no punishment, no report, just
    a reminder that '?' is always OK. The drawing is left out in narrow windows."""
    from rich.align import Align
    from rich.console import Group
    from . import mascot
    lang = lang if lang in GENTLE_END else "en"
    heading, said = GENTLE.get((lang, why), GENTLE[(lang, "foul")])
    end, go_on = GENTLE_END[lang]
    text = Text(f"{said}\n\n{end.format(dont_know=DONT_KNOW)}")
    parts = [text]
    if console.width >= 75:
        art = Text("\n", justify="left").join(Text.assemble(*line) for line in mascot.ART)
        parts = [Align.center(art), Text(), text]
    console.print(Panel(Group(*parts), title=heading, border_style=mascot.DOG, padding=(1, 2), expand=False))
    if lang == "id":  # the OSN screens' Indonesian stop hint
        keys({"": go_on}, quit_hint="[hint](q = berhenti)[/]", not_option="Pilihan itu tidak ada di sini.")
    else:
        keys({"": go_on})


DONT_KNOW = "?"


def ask_answer(prompt: str, on_idle=None) -> str:
    """An answer to a question. Enter on its own does nothing (so a held Enter can't skip the question);
    '?' means "I don't know" and returns ''. Pasted text is thrown away. on_idle: see _read_typed."""
    while True:
        value = ask(prompt, typed=True, on_idle=on_idle)
        if value == DONT_KNOW:
            return ""
        if value:
            return value
        console.print(f"[hint]Type your answer first, or {DONT_KNOW} if you don't know.[/]")


def ask_multiline(prompt: str) -> str:
    """Several lines of text. A single empty line is kept; two in a row finish.
    Empty lines before any text are ignored; '?' as the first line means "I don't know" and returns ''."""
    console.print(f"[bold]{prompt}[/] [hint](press Enter twice when you're done; {DONT_KNOW} if you don't know)[/]")
    first = ask_answer(">")
    if not first:
        return ""
    lines = [first]
    empty_in_a_row = 0
    while True:
        try:
            line = ask("…", wait_for_quiet=False, typed=True)  # no pause between lines: keep typing
        except QuitSession:  # "q" in the middle of a text: don't throw the text away by accident
            console.print("[warn]Stop now? What you've written so far is lost.[/]")
            if keys({"": "keep writing", "s": "stop (lose the text)"}) == "s":
                raise
            continue
        if line:
            lines.append(line)
            empty_in_a_row = 0
            continue
        empty_in_a_row += 1
        if empty_in_a_row >= 2:
            break
    return "\n".join(lines).strip()


def key_within(seconds: float) -> bool:
    """Wait up to `seconds`; True as soon as a fresh key is pressed (it stays waiting, to be read).
    Like pause(): an Enter still held from the answer, or mashed, is thrown away and doesn't count."""
    if not console.is_terminal:
        return False
    end = time.monotonic() + seconds
    drain = _Drain()
    try:
        while (now := time.monotonic()) < end:
            held_all_along = drain.held_since is not None and now - drain.held_since > 0.1
            if key_pressed() and now - _last_key[0] >= MUTE_AFTER_KEY and not held_all_along:
                return True
            drain.keys_waiting()
            time.sleep(0.02)
    except KeyboardInterrupt:
        console.print()
        raise QuitSession from None
    return False


def timed_keys(options: dict[str, str], seconds: float) -> str:
    """Like keys(), but goes on by itself ('' = Enter) after `seconds`: no key press needed to continue.
    Enter goes on at once; any other key stops the clock and the options are asked as usual."""
    others = " · ".join(f"{k} = {label}" for k, label in options.items() if k)
    console.print("[hint]Enter = go on now · any other key = stay on this screen"
                  + (f" · {escape(others)}" if others else "") + "[/]")
    if not console.is_terminal:
        return ""
    with console.status(f"[hint]Next in {seconds:g} s…[/]") as status:
        left = float(seconds)
        while left > 0:
            if key_within(min(1.0, left)):
                break
            left -= 1.0
            status.update(f"[hint]Next in {max(0, round(left))} s…[/]")
        else:
            return ""
    console.print("[hint]Stopped: take your time. Enter when you're ready.[/]")
    return keys(options)


def keys(options: dict[str, str], hint: str | None = None, quit_hint: str = QUIT_HINT,
         not_option: str | None = None) -> str:
    """Show e.g. '[Enter] next  [r] hear again' (or `hint`, as markup) and return the chosen key ('' is Enter).
    Many options that would wrap at the window's edge are shown one per line.
    quit_hint (markup) and not_option (plain text, shown for any key that isn't offered) let another language
    replace the English texts."""
    long = False
    if hint is None:
        parts = [f"[key]{escape('[' + ('Enter' if k == '' else k) + ']')}[/] {escape(label)}" for k, label in options.items()]
        plain = "   ".join(f"[{'Enter' if k == '' else k}] {label}" for k, label in options.items())
        long = len(plain) + (len(quit_hint) if "q" not in options else 0) > console.width - 4  # it would wrap mid-option
        hint = ("\n" if long else "   ").join(parts)
    if "q" not in options:
        hint += ("\n" if long else "   ") + quit_hint
    while True:
        console.print(hint)
        raw = unicodedata.normalize("NFKC", _read(">")).strip().lower()  # a Chinese keyboard's wide keys
        if raw in options:
            return raw
        if raw in QUIT_WORDS:
            raise QuitSession
        if not_option is not None:
            console.print(f"[warn]{escape(not_option)}[/]")
        else:
            console.print(f"[warn]'{escape(raw)}' isn't an option here.[/]" if raw else "[warn]Pick one of the options above.[/]")


CLAIM_KEY = "o"
CLAIM_LABEL = "my answer was right too"


def claim_line(then: str = "then it counts; the word comes back once more to be sure") -> None:
    """The "my answer was right too" option on its own bright line, so nobody misses it (the timed hint line
    below it is long and grey)."""
    console.print(f"[key]{escape('[' + CLAIM_KEY + ']')}[/] [bold]My answer was right too[/] "
                  f"[hint]({then})[/]")


def title(heading: str, sub: str = "") -> None:
    """A rule line; the subtitle is dropped rather than letting the heading get cut off."""
    from rich.cells import cell_len  # Chinese characters take two columns each
    room = console.width - 8
    if cell_len(heading) + cell_len(sub) + 2 > room:
        sub = ""
    if cell_len(heading) > room:
        while cell_len(heading) > room - 1:
            heading = heading[:-1]
        heading += "…"
    console.rule(f"[bold]{escape(heading)}[/]" + (f"  [hint]{escape(sub)}[/]" if sub else ""))


# What to do on a screen, as coloured tags under the title, so it's never unclear whether to memorise,
# type, say, listen or read. White on a colour stays readable on dark and light backgrounds.
TODO = {"memorise": "magenta", "type": "blue", "say": "red", "listen": "dark_cyan", "read": "green"}


def todo(*kinds: str, what: str) -> None:
    """E.g. todo("listen", "type", what="Type what you hear.") shows  LISTEN → TYPE  Type what you hear."""
    line = Text()
    for i, kind in enumerate(kinds):
        if i:
            line.append(" → " if FANCY else " > ", style="bold")
        line.append(f" {kind.upper()} ", style=f"bold white on {TODO[kind]}")
    line.append("  " + what, style="bold")
    console.print(line)


def german(text: str, heading: str = "Deutsch", subtitle: str | None = None, word: bool = False) -> Panel:
    return Panel(Text(text, style="de.word" if word else "de"), title=heading, subtitle=subtitle,
                 border_style="cyan", padding=(1, 2))


def english(text: str, heading: str = "English") -> Panel:
    return Panel(Text(text, style="en"), title=heading, border_style="green", padding=(1, 2))


def side_by_side(left_title: str, left: str, right_title: str, right: str) -> None:
    left = left or "(nothing written)"
    if console.width < 80:
        console.print(Panel(Text(left), title=left_title, border_style="magenta"))
        console.print(Panel(Text(right, style="de"), title=right_title, border_style="cyan"))
        return
    table = Table(box=box.ROUNDED, expand=True, show_lines=False, padding=(1, 2))
    table.add_column(left_title, ratio=1)
    table.add_column(right_title, ratio=1)
    table.add_row(Text(left, style="magenta"), Text(right, style="cyan"))
    console.print(table)


def key_words(words: list[dict]) -> Table | Text:
    """Key-word list: a table on wide screens, simple 'de – en (note)' lines on narrow ones."""
    if console.width < 70:
        out = Text("Key words\n", style="bold")
        for w in words:
            out.append(w.get("de", ""), style="de.word")
            out.append(f" – {w.get('en', '')}", style="en")
            if w.get("note"):
                out.append(f" ({w['note']})", style="note")
            out.append("\n")
        return out
    table = Table(title="Key words", title_justify="left", show_header=False, box=None, padding=(0, 2))
    table.add_column(style="de.word", no_wrap=True)
    table.add_column(style="en")
    table.add_column(style="note")
    for w in words:
        table.add_row(w.get("de", ""), w.get("en", ""), w.get("note", ""))
    return table
