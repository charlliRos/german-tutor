"""Build content/zh/words.json from the HSK word list and the CC-CEDICT dictionary.

Sources (download both into one folder, then: python tools/build_zh.py <folder>):
  hsk30.csv   https://raw.githubusercontent.com/ivankra/hsk30/master/hsk30.csv  (MIT; levels of GF0025-2021)
  cedict.txt  https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz  (CC BY-SA 4.0)
content/zh/overrides.json fixes meanings the dictionary words badly for a learner.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ZH = Path(__file__).resolve().parent.parent / "content" / "zh"
LEVELS = ("1", "2", "3", "4", "5", "6")
ENTRY = re.compile(r"^(\S+) (\S+) \[([^\]]*)\] /(.*)/\s*$")
SKIP = re.compile(r"^(surname |variant of|old variant|erhua (variant|form) of|CL:|see |\(archaic\)|\(old\)|abbr\. for|also pr\.|used in )", re.I)


def numbered(pinyin: str) -> str:
    """CEDICT pinyin as a learner types it: lower case, ü as v, neutral tone 5."""
    return " ".join(pinyin.lower().replace("u:", "v").split())


def plain(text: str) -> str:
    """The dictionary's "sb" and "sth" are written out."""
    return re.sub(r"\bsth\b", "something", re.sub(r"\bsb\b", "someone", text))


def meaning(senses: list[str], pos: str) -> str:
    good = [s.replace("(bound form) ", "").replace("(coll.) ", "") for s in senses if not SKIP.search(s)]
    good = [re.sub(r"\s*\([^()]*\)\s*$", "", s).strip() or s for s in good]
    good = [re.sub(r"[一-鿿]+\|?[一-鿿]*\[[^\]]*\]", "", s).strip(" ,;") for s in good]
    if pos.startswith("V"):
        good.sort(key=lambda s: not s.startswith("to "))  # verb senses first
    out: list[str] = []
    for s in good:
        if s and s not in out and (not out or len("; ".join(out + [s])) <= 60):
            out.append(s)
        if len(out) == 3:
            break
    return plain("; ".join(out))


def measures(senses: list[str]) -> list[str]:
    for s in senses:
        if s.startswith("CL:"):
            return [c.split("[")[0].split("|")[-1] for c in s[3:].split(",")]
    return []


def build(source: Path, overrides: dict) -> list[dict]:
    entries: dict[str, list[str]] = {}
    for line in (source / "cedict.txt").read_text(encoding="utf-8").splitlines():
        m = ENTRY.match(line)
        if m and not line.startswith("#"):
            trad, simp, pin, defs = m.groups()
            entries.setdefault(f"{trad}|{simp}[{pin}]", []).extend(defs.split("/"))
    words, seen, lost = [], set(), []
    with (source / "hsk30.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["Level"] not in LEVELS:
                continue
            hanzi = re.sub(r"[（(].*?[）)]|[0-9…]", "", row["Simplified"].split("|")[0])
            key = row["CEDICT"].split("/")[0]
            senses = entries.get(key)
            if not senses:
                lost.append(row["Simplified"])
                continue
            pinyin = numbered(key[key.index("[") + 1:-1])
            wid = f"zh:{hanzi}:{pinyin.replace(' ', '')}"
            # an override written for a character is about its first reading; another reading needs one for its id
            first = not any(w.startswith(f"zh:{hanzi}:") for w in seen)
            en = plain(overrides.get(wid) or (first and overrides.get(hanzi)) or meaning(senses, row["POS"]))
            if wid in seen or not en:
                if not en:
                    lost.append(hanzi)
                continue
            seen.add(wid)
            words.append({"id": wid, "hanzi": hanzi, "pinyin": pinyin, "en": en, "level": int(row["Level"]),
                          "pos": row["POS"], "measure": measures(senses)})
    print(f"{len(words)} words; left out ({len(lost)}): {' '.join(lost)}")
    return words


if __name__ == "__main__":
    path = ZH / "overrides.json"
    result = build(Path(sys.argv[1]), json.loads(path.read_text(encoding="utf-8")) if path.exists() else {})
    (ZH / "words.json").write_text("[\n" + ",\n".join(json.dumps(w, ensure_ascii=False) for w in result) + "\n]\n",
                                   encoding="utf-8")
