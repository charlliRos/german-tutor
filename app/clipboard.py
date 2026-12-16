"""The Windows clipboard: read it, or hold it locked while an answer is typed so nothing can be pasted."""
from __future__ import annotations

import os
import time
from contextlib import contextmanager

_held = [False]


def text() -> str:
    """Windows: the copied text. '' elsewhere, or when there is none."""
    if os.name != "nt":
        return ""
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.GetClipboardData.argtypes, user32.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
        kernel32.GlobalLock.argtypes, kernel32.GlobalLock.restype = [wintypes.HANDLE], ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [wintypes.HANDLE]
        if not user32.OpenClipboard(None):
            return ""
        try:
            handle = user32.GetClipboardData(13)  # CF_UNICODETEXT
            pointer = kernel32.GlobalLock(handle) if handle else None
            if not pointer:
                return ""
            try:
                return ctypes.wstring_at(pointer)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()
    except Exception:
        return ""


@contextmanager
def locked_clipboard():
    """Windows lets one program at a time use the clipboard: while we hold it open, no window can copy or paste.
    Yields False where that isn't possible. Windows frees it by itself if the app is closed."""
    if _held[0]:  # already ours (a pinyin answer locks, then asks through the typed input)
        yield True
        return
    window = None
    held = False
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32")
            user32.CreateWindowExW.restype = wintypes.HWND
            user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                               ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                               wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
            user32.OpenClipboard.argtypes = user32.DestroyWindow.argtypes = [wintypes.HWND]
            # an invisible window of our own to own the lock (-3 = HWND_MESSAGE)
            window = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, wintypes.HWND(-3), None, None, None)
            for _ in range(20):  # another program may be using it for a moment
                held = bool(window and user32.OpenClipboard(window))
                if held:
                    break
                time.sleep(0.05)
        except Exception:
            held = False
    try:
        _held[0] = held
        yield held
    finally:
        _held[0] = False
        if held:
            user32.CloseClipboard()
        if window:
            user32.DestroyWindow(window)
