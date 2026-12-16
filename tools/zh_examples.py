"""Add example sentences to content/zh/examples/hsk<level>.tsv, with pinyin from the word list.

  python tools/zh_examples.py <level> <draft>     draft lines: word|sentence|English   (word|pinyin|... when the
                                                  word has several readings)
Lines that don't pass (word not in the sentence, a word above the level, ...) are listed and left out.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import validate_zh as check  # noqa: E402

# the usual reading of characters that have several
USUAL = {"的": "de5", "了": "le5", "得": "de5", "地": "de5", "着": "zhe5", "过": "guo4", "还": "hai2", "长": "chang2",
         "行": "xing2", "重": "zhong4", "好": "hao3", "看": "kan4", "为": "wei4", "只": "zhi3", "都": "dou1",
         "要": "yao4", "会": "hui4", "没": "mei2", "不": "bu4", "一": "yi1", "大": "da4", "少": "shao3",
         "分": "fen1", "觉": "jue2", "教": "jiao4", "乐": "le4", "相": "xiang1", "难": "nan2", "干": "gan1",
         "空": "kong1", "假": "jia4", "便": "bian4", "差": "cha4", "间": "jian1", "倒": "dao4", "呢": "ne5",
         "吧": "ba5", "吗": "ma5", "啊": "a5", "个": "ge4", "上": "shang4", "下": "xia4", "里": "li3",
         "场": "chang3", "把": "ba3", "被": "bei4", "比": "bi3", "才": "cai2", "就": "jiu4", "对": "dui4",
         "给": "gei3", "跟": "gen1", "和": "he2", "在": "zai4", "种": "zhong3", "数": "shu4", "处": "chu4",
         "发": "fa1", "张": "zhang1", "什": "shen2", "么": "me5", "当": "dang1", "应": "ying1", "更": "geng4",
         "正": "zheng4", "结": "jie2", "系": "xi4", "便宜": "pian2 yi5"}


def pinyin_for(sentence: str, words: dict, word: str, said: str) -> str | None:
    """The reading of each character: the fewest known words, with `word` read as `said`."""
    text = "".join(c for c in sentence if c not in check.PUNCTUATION)
    best: list = [(0, [])] + [None] * len(text)
    for i in range(len(text)):
        if best[i] is None:
            continue
        for n in range(1, 8):
            part = text[i:i + n]
            if len(part) == n and part in words:
                reading = said.split() if part == word else [USUAL[part]] if part in USUAL else words[part][0]
                cost = best[i][0] + (0.9 if part == word else 1)
                if best[i + n] is None or cost < best[i + n][0]:
                    best[i + n] = (cost, best[i][1] + reading)
    return " ".join(best[-1][1]) if best[-1] else None


def main(level: int, draft: Path) -> int:
    out = check.EXAMPLES / f"hsk{level}.tsv"
    have = check.read_examples(level)
    words = check.lexicon(level + 1, check.EXTRA)
    listed = [w for w in check.read("words.json") if w["level"] == level]
    problems = []
    for line in draft.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split("|")
        word, sentence, english = parts[0], parts[-2], parts[-1]
        matches = [w for w in listed if w["hanzi"] == word and (len(parts) < 4 or w["pinyin"] == parts[1])]
        if len(matches) != 1:
            problems.append(f"{word}: {len(matches)} words of this level match")
            continue
        said = pinyin_for(sentence, words, word, matches[0]["pinyin"])
        row = (matches[0]["id"], sentence, said or "", english)
        found = check.check_example(row, {w["id"]: w for w in listed}, words)
        if said is None or found:
            problems += found or [f"{word}: {sentence}: no reading"]
        else:
            have[row[0]] = row[1:]
    order = [w["id"] for w in listed]
    out.parent.mkdir(exist_ok=True)
    out.write_text("".join("\t".join((i, *have[i])) + "\n" for i in order if i in have), encoding="utf-8")
    print("\n".join(problems))
    missing = [w["hanzi"] for w in listed if w["id"] not in have]
    print(f"{len(problems)} left out; {len(have)} of {len(listed)} words have a sentence; next missing: "
          + " ".join(missing[:20]))
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), Path(sys.argv[2])))
