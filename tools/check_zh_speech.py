"""Check that the Chinese speech checker works on this computer: it must hear some of the class's own word recordings.

  python tools/check_zh_speech.py        (after tools/download_speech_model.py)"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.zh import heard, recordings, words  # noqa: E402

WORDS = ("喜欢", "妈妈", "买", "学校", "朋友", "不但", "睡觉", "便宜", "音乐")


def main() -> int:
    listener, problem = heard.load()
    if listener is None:
        print("FAIL " + problem)
        return 1
    failed = 0
    for word in (w for w in words.load() if w.hanzi in WORDS):
        got = listener.transcribe(*recordings.load(word), word.hanzi)
        ok = heard.said_it(got, word.hanzi, word.pinyin)
        failed += not ok
        print(("PASS " if ok else "FAIL ") + word.id + " heard " + ascii(got))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
