"""Copy the recordings the Chinese class needs from audio-cmn into content/zh/audio, with content/zh/audio.json
saying which files make each word.

  git clone https://github.com/hugolpz/audio-cmn      (its 64k/ folder is used)
  python tools/build_zh_audio.py <that folder>

A one-syllable word uses the syllable recording of its exact pinyin (a written word can have two readings; the
syllable can't be the wrong one). A longer word uses its own recording, else its syllables one after another.
"""
from __future__ import annotations

import json
import shutil
import sys
from collections import Counter
from pathlib import Path

ZH = Path(__file__).resolve().parent.parent / "content" / "zh"


def plan(word: dict, source: Path, shared: Counter) -> list[tuple[str, Path]]:
    """[(name in content/zh/audio, source file)] for one word, or [] when it can't be recorded."""
    syllables = word["pinyin"].split()
    own = source / "64k" / "hsk" / f"cmn-{word['hanzi']}.mp3"
    whole = [("w-" + "-".join(f"{ord(c):x}" for c in word["hanzi"]) + ".mp3", own)]
    one_reading = shared[word["hanzi"]] == 1 and own.exists()
    if len(syllables) > 1 and one_reading:
        return whole
    said = list(syllables)
    for i in range(len(said) - 1):
        if said[i][-1] == "3" and said[i + 1][-1] == "3":  # a third tone before a third is said as a second
            said[i] = said[i][:-1] + "2"
    parts = [(f"{p}.mp3", source / "64k" / "syllabs" / f"cmn-{p}.mp3") for p in said]
    if all(path.exists() for _, path in parts):
        return parts
    return whole if one_reading else []  # e.g. a particle in the neutral tone, which has no syllable recording


def main(source: Path) -> int:
    words = json.loads((ZH / "words.json").read_text(encoding="utf-8"))
    # a word's readings, counted up to its own level (at least 3): adding higher levels must not change the
    # recordings lower words already have
    counts = {top: Counter(w["hanzi"] for w in words if w["level"] <= top) for top in {max(3, w["level"]) for w in words}}
    if not (source / "64k").is_dir():  # before anything is deleted
        print(f"{source} has no 64k/ folder: give the folder where audio-cmn was cloned. Nothing changed.")
        return 1
    target = ZH / "audio"
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir()
    index, without = {}, []
    for word in words:
        parts = plan(word, source, counts[max(3, word["level"])])
        if not parts:
            without.append(word["hanzi"])
            continue
        for name, path in parts:
            shutil.copyfile(path, target / name)
        index[word["id"]] = [name for name, _ in parts]
    (ZH / "audio.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",\n", ":")) + "\n",
                                   encoding="utf-8")
    print(f"{len(index)} of {len(words)} words recorded; without ({len(without)}): {' '.join(without)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
