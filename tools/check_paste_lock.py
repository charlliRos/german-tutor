"""Windows only: check for real that nothing can be pasted into an answer, Chinese or German.

  python tools/check_paste_lock.py

1. While the clipboard is locked, other programs can't open, read or set it.
2. In a real console window, the console's own Paste command puts the copied text on the line when the clipboard
   is free, and nothing when it is locked.
3. The same for the input German answers are read with, also for a paste made just before the question."""
from __future__ import annotations

import contextlib
import ctypes
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import clipboard, ui  # noqa: E402
from app.zh import hanzi  # noqa: E402

OPEN = "import ctypes; u = ctypes.windll.user32; ok = u.OpenClipboard(None); ok and u.CloseClipboard(); print(ok)"


def powershell(command: str) -> subprocess.CompletedProcess:
    return subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True,
                          timeout=60)


def other_can_open() -> bool:
    return subprocess.run([sys.executable, "-c", OPEN], capture_output=True, text=True,
                          timeout=60).stdout.strip() != "0"


def press_enter() -> None:
    class Key(ctypes.Structure):
        _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD), ("vkey", wintypes.WORD),
                    ("scan", wintypes.WORD), ("char", wintypes.WCHAR), ("state", wintypes.DWORD)]

    class Record(ctypes.Structure):
        _fields_ = [("type", wintypes.WORD), ("key", Key)]

    record, count = Record(1, Key(True, 1, 0x0D, 0x1C, "\r", 0)), wintypes.DWORD()
    kernel32 = ctypes.windll.kernel32
    kernel32.WriteConsoleInputW(kernel32.GetStdHandle(-10), ctypes.byref(record), 1, ctypes.byref(count))


def paste_child(mode: str, out: str) -> None:
    """Runs in its own console window: ask the console to paste, press Enter, write down the line it got."""
    stdin = open("CONIN$", encoding="utf-8")
    kernel32, user32 = ctypes.windll.kernel32, ctypes.windll.user32
    kernel32.GetConsoleWindow.restype = wintypes.HWND
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

    name = ctypes.create_unicode_buffer(80)
    user32.GetClassNameW(kernel32.GetConsoleWindow(), name, 80)
    Path(out + ".window").write_text(name.value, encoding="utf-8")

    def post_paste() -> None:
        user32.PostMessageW(kernel32.GetConsoleWindow(), 0x0111, 0xFFF1, 0)  # WM_COMMAND: the menu's Paste

    def paste_and_read() -> str:
        post_paste()
        time.sleep(2)
        press_enter()
        return stdin.readline().strip()

    def german(during: bool) -> str:
        """The input German answers are read with; the keys arrive while it waits."""
        def keys() -> None:
            time.sleep(1)
            if during:
                post_paste()
                time.sleep(2)
            press_enter()

        sys.stdin = stdin
        thread = threading.Thread(target=keys)
        thread.start()
        line = ui._read_typed("?")
        thread.join()
        return line

    if mode.startswith("german"):
        if mode == "german-unlocked":  # how it was before: a short paste is under the paste guard's limit
            clipboard.locked_clipboard = lambda: contextlib.nullcontext(False)
        if mode == "german-early":
            post_paste()
            time.sleep(2)
            seen = ui.waiting_text()
            line = german(during=False)
            line = f"{seen}|{line}|{ui.paste_count()}"
        else:
            line = german(during=True)
    elif mode == "locked":
        with hanzi.locked_clipboard() as held:
            line = paste_and_read() if held else "could not lock"
    else:
        line = paste_and_read()
    Path(out).write_text(line, encoding="utf-8")


def paste(mode: str) -> str:
    out = Path(tempfile.mkdtemp()) / "line.txt"
    # conhost.exe is the classic console, the one that has the Paste command
    subprocess.run(["conhost.exe", sys.executable, __file__, mode, str(out)],
                   creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=60)
    for _ in range(60):  # conhost may return before the program in it has finished
        if out.exists():
            break
        time.sleep(0.5)
    window = Path(str(out) + ".window")
    print(f"     ({mode}: console window class {window.read_text(encoding='utf-8') if window.exists() else None!r})")
    return out.read_text(encoding="utf-8") if out.exists() else "(the window wrote nothing)"


def main() -> int:
    failures = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
        ok or failures.append(name)

    powershell("Set-Clipboard -Value 'PASTED'")
    check("the clipboard works before", powershell("Get-Clipboard").stdout.strip() == "PASTED")
    with hanzi.locked_clipboard() as held:
        check("the app gets the lock", held)
        check("another program can't open the clipboard", not other_can_open())
        read = powershell("Get-Clipboard").stdout.strip()
        check("another program can't read it", "PASTED" not in read, read)
        powershell("Set-Clipboard -Value 'NEW'")
    check("another program couldn't set it", powershell("Get-Clipboard").stdout.strip() == "PASTED")
    check("it is free again afterwards", other_can_open())

    free = paste("free")
    if free != "PASTED":
        print(f"SKIP the console paste test: a plain paste gave {free!r} here, so it proves nothing")
    else:
        check("the console can paste when not locked", True)
        locked = paste("locked")
        check("the console can't paste while locked", locked == "", repr(locked))
        before = paste("german-unlocked")
        check("without the lock a short paste gets into a German answer", before == "PASTED", repr(before))
        german = paste("german")
        check("a German answer can't be pasted into", german == "", repr(german))
        early = paste("german-early")
        check("a paste made just before a German question is thrown away", early == "PASTED||1", repr(early))
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) == 3:
        paste_child(sys.argv[1], sys.argv[2])
    else:
        sys.exit(main())
