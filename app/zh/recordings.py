"""Real recordings of the words (content/zh/audio, built by tools/build_zh_audio.py)."""
from __future__ import annotations

import json
from functools import lru_cache

import numpy as np

from .words import ZH_DIR, Word

GAP = 0.04  # seconds between syllables joined into a word
EDGE = 0.02  # how quiet (of the loudest point) counts as silence at the ends of a recording


@lru_cache(maxsize=1)
def index() -> dict[str, list[str]]:
    try:
        return json.loads((ZH_DIR / "audio.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load(word: Word) -> tuple[np.ndarray, int] | None:
    """The word's recording and its sample rate; None when there is none or this computer can't read it."""
    files = index().get(word.id)
    if not files:
        return None
    try:
        import soundfile
        parts, rate = [], 0
        for name in files:
            sound, rate = soundfile.read(ZH_DIR / "audio" / name, dtype="float32", always_2d=True)
            sound = sound.mean(axis=1)
            loud = np.nonzero(np.abs(sound) > EDGE * np.abs(sound).max())[0]
            sound = sound[loud[0]:loud[-1] + 1] * (0.85 / np.abs(sound).max())
            parts += [sound.astype(np.float32), np.zeros(int(rate * GAP), np.float32)]
        return np.concatenate(parts), rate
    except Exception:  # no decoder (blocked or missing) or a damaged file: the class carries on without it
        return None
