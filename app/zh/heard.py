"""Did the kid say it in Chinese? Offline speech recognition (Vosk, small Chinese model) on a recording.

It checks the sounds, not the tones: told what to listen for, the recogniser accepts wrong tones about half the time
or more (tested 2026-12-17 on the word recordings), and listening freely it rejects too many right answers. So it
listens for the expected words and compares syllables without their tones."""
from __future__ import annotations

import difflib
import json
import re
from functools import lru_cache

import numpy as np

from ..config import VOICES_DIR
from . import words

MODEL_NAME = "vosk-model-small-cn-0.22"
MODEL_DIR = VOICES_DIR / MODEL_NAME
RATE = 16000
# A sentence counts when this share of its syllables was heard, in order. Tested on 30 sentences in the computer voice
# with noise: 0.7 accepts all, rejects another sentence, and lets "only the first half" through once (0.6: 13 times).
SENTENCE_SHARE = 0.7
FILLERS = ["的", "是", "我", "不", "一"]  # so that something else said isn't forced into the expected words


def syllables(pinyin: str) -> list[str]:
    """The syllables without tones: 'ni3 hao3' -> ['ni', 'hao']."""
    return [s for s in re.sub(r"[1-5]", " ", pinyin.lower().replace("u:", "v")).split() if s.isalpha()]


@lru_cache(maxsize=1)
def _sounds() -> dict[str, str]:
    """One toneless syllable per character, from the words and example sentences."""
    out: dict[str, str] = {}
    pairs = [(w.hanzi, w.pinyin) for w in words.load()] + [(zh, py) for zh, py, _ in words.examples().values()]
    for hanzi, pinyin in pairs:
        chars, said = [c for c in hanzi if c.isalpha()], syllables(pinyin)
        if len(chars) == len(said):
            for c, s in zip(chars, said):
                out.setdefault(c, s)
    return out


def said_it(heard: str, hanzi: str, pinyin: str) -> bool:
    """A word needs all its syllables heard together; a sentence SENTENCE_SHARE of them.

    Many characters have several readings (睡觉 / 觉得), so the expected text's characters are read as its own
    pinyin says; _sounds() is only for other characters, heard in their place."""
    chars, want = [c for c in hanzi if c.isalpha()], syllables(pinyin)
    own: dict[str, str] = {}
    if len(chars) == len(want):
        for c, s in zip(chars, want):
            own.setdefault(c, s)
    read = lambda c: own.get(c) or _sounds().get(c, c)  # noqa: E731
    got = [read(c) for c in heard if c.isalpha()]
    if own:
        want = [read(c) for c in chars]  # the same reading on both sides for a character that comes twice
    if not got or not want:
        return False
    if len(want) <= 4:
        return any(got[i:i + len(want)] == want for i in range(len(got) - len(want) + 1))
    matched = sum(b.size for b in difflib.SequenceMatcher(a=want, b=got, autojunk=False).get_matching_blocks())
    return matched >= SENTENCE_SHARE * len(want)


def split(text: str, known) -> list[str]:
    """The text as words the model knows, longest first (a word it doesn't know goes in as characters:
    Vosk silently drops unknown words, so they could never be heard)."""
    chars = [c for c in text if c.isalpha()]
    out, i = [], 0
    while i < len(chars):
        for n in range(min(8, len(chars) - i), 0, -1):
            word = "".join(chars[i:i + n])
            if n == 1 or known(word):
                out.append(word)
                i += n
                break
    return out


class Listener:
    def __init__(self) -> None:
        import vosk
        vosk.SetLogLevel(-1)
        self._vosk = vosk
        self._model = vosk.Model(str(MODEL_DIR))

    def _known(self, word: str) -> bool:
        return self._model.vosk_model_find_word(word) >= 0

    def transcribe(self, audio: np.ndarray, rate: int, expect: str = "") -> str:
        """The characters heard ('' for nothing). With `expect` it listens only for its words and a few common
        ones."""
        from ..audio import _resample
        pcm = (np.clip(_resample(audio, rate, RATE), -1, 1) * 32767).astype(np.int16).tobytes()
        listen_for = split(expect, self._known)
        if listen_for:
            phrases = list(dict.fromkeys(["".join(listen_for), *listen_for, *FILLERS, "[unk]"]))
            if len(listen_for) > 1:
                phrases[0] = " ".join(listen_for)
            rec = self._vosk.KaldiRecognizer(self._model, RATE, json.dumps(phrases, ensure_ascii=False))
        else:
            rec = self._vosk.KaldiRecognizer(self._model, RATE)
        rec.AcceptWaveform(pcm)
        text = json.loads(rec.FinalResult()).get("text", "")
        return "".join(w for w in text.split() if w != "[unk]")


def load() -> tuple[Listener | None, str]:
    """(listener, problem). The problem is '' when it works, or says why there's no speech check."""
    if not MODEL_DIR.exists():
        return None, "The Chinese speech checker isn't downloaded yet. Run: gtutor update"
    try:
        return Listener(), ""
    except Exception as exc:  # vosk not installed, a damaged model, or blocked by Windows
        return None, f"The Chinese speech checker couldn't start ({exc}). Run: gtutor update"
