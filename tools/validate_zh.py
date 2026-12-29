"""Check the written Chinese content (content/zh/grammar.json, stories.json, exams.json):
only words of the item's level or below, pinyin that matches the word list syllable by syllable, and questions
with one answer that is among the options.

  python tools/validate_zh.py
"""
from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZH = ROOT / "content" / "zh"
PUNCTUATION = "，。？！、：；“”‘’（）… ,.?!"
EXAMPLES = ZH / "examples"
# everyday words and names the sentences may use although the list puts them higher or not at all
EXTRA = {"小明": "xiao3 ming2", "小红": "xiao3 hong2", "小王": "xiao3 wang2", "小李": "xiao3 li3", "王": "wang2"}


# phrases whose splitting into listed words would let a wrong reading through: (phrase, place, syllable)
PHRASES = [("睡不着", 2, "zhao2"), ("睡着", 1, "zhao2"), ("着急", 0, "zhao2"), ("出差", 1, "chai1"), ("长大", 0, "zhang3"),
           ("长得", 0, "zhang3"), ("觉得", 0, "jue2"), ("睡觉", 1, "jiao4"), ("银行", 1, "hang2"), ("重新", 0, "chong2")]


def read(name: str):
    return json.loads((ZH / name).read_text(encoding="utf-8"))


def lexicon(level: int, names: dict[str, str]) -> dict[str, list[list[str]]]:
    """word -> its accepted readings, from the word list up to `level` plus the content's own names."""
    out: dict[str, list[list[str]]] = {}
    listed = read("words.json")
    known = {w["hanzi"] for w in listed if w["level"] <= level}
    for w in listed:
        if w["hanzi"] in known:  # any listed reading of a known word: 只 is zhi3 at HSK 2, zhi1 only at HSK 3
            out.setdefault(w["hanzi"], []).append(w["pinyin"].split())
    for hanzi, pinyin in names.items():
        out.setdefault(hanzi, []).append(pinyin.split())
    return out


def _fits(said: list[str], readings: list[list[str]]) -> bool:
    """A syllable may also be written neutral (tone 5) where speech drops the tone."""
    return any(len(r) == len(said) and all(s == want or s == want[:-1] + "5" for s, want in zip(said, r))
               for r in readings)


def check_text(zh: str, pinyin: str | None, words: dict) -> list[str]:
    """Problems with one piece of Chinese: every part must split into known words, and the
    pinyin (when given) must have their readings in order."""
    text = "".join(c for c in zh if c not in PUNCTUATION and c != "_")
    said = pinyin.split() if pinyin is not None else None
    if said is not None and len(said) != len(text):
        return [f"{zh}: {len(said)} pinyin syllables for {len(text)} characters"]
    for phrase, place, syllable in PHRASES if said is not None else ():
        at = text.find(phrase)
        while at >= 0:
            if said[at + place] != syllable:
                return [f"{zh}: {phrase} is read with {syllable}"]
            at = text.find(phrase, at + 1)
    longest = max(map(len, words))

    @lru_cache(maxsize=None)
    def reads(i: int) -> bool:
        """Can the rest of the text be split into known words with these readings?"""
        return i == len(text) or any(
            reads(i + n) for n in range(1, min(longest, len(text) - i) + 1)
            if text[i:i + n] in words and (said is None or _fits(said[i:i + n], words[text[i:i + n]])))

    if reads(0):
        return []
    known = all(any(c in w for w in words) for c in text)
    return [f"{zh}: {'pinyin does not fit' if known else 'word above the level or unknown'}"]


def check_choice(where: str, q: dict) -> list[str]:
    options = q.get("options", [])
    if any(not str(option).strip() for option in options):
        return [f"{where}: an option is empty"]
    if len(options) < 2 or len(set(options)) != len(options) or options.count(q.get("answer")) != 1:
        return [f"{where}: needs different options with the answer among them"]
    return []


def check_order(where: str, q: dict) -> list[str]:
    chunks, answers = q.get("chunks", []), q.get("answers", [])
    if not answers or not all(_built_from(a.rstrip("。？！.?!"), tuple(chunks)) for a in answers):
        return [f"{where}: every accepted order must use exactly the chunks"]
    return []


def _built_from(answer: str, chunks: tuple) -> bool:
    """Whether the answer is the chunks, each once and whole, in some order: the kid can only move whole chunks."""
    if not chunks:
        return not answer
    return any(answer.startswith(c) and _built_from(answer[len(c):], chunks[:i] + chunks[i + 1:])
               for i, c in enumerate(chunks))


def check_grammar(points: list[dict]) -> list[str]:
    problems = []
    for point in points:
        names, level = point.get("names", {}), point["level"]
        words = lexicon(level, names)
        for ex in point["examples"]:
            problems += check_text(ex["zh"], ex["py"], words)
        for n, item in enumerate(point["items"]):
            where = f"{point['id']} item {n + 1}"
            if item["kind"] == "gap":
                problems += check_choice(where, item) + check_text(item["zh"].replace("___", item["answer"]),
                                                                  item["py"], words)
                for option in item["options"]:
                    problems += check_text(option, None, words)
            else:
                problems += check_order(where, item) + check_text(item["answers"][0], item["py"], words)
    return problems


def check_stories(stories: list[dict]) -> list[str]:
    problems = []
    for story in stories:
        # a serial reader's chapter may lean one level up, like the example sentences
        words = lexicon(story["level"] + ("reader" in story), story.get("names", {}))
        for s in [story["title"], *story["sentences"]]:
            problems += check_text(s["zh"], s["py"], words)
        for n, q in enumerate(story["questions"]):
            problems += check_choice(f"{story['id']} question {n + 1}", q)
    return problems


def check_exams(exams: list[dict]) -> list[str]:
    problems = []
    for exam in exams:
        words = lexicon(exam["level"], exam.get("names", {}))
        for part in ("listening", "reading", "order"):
            for n, q in enumerate(exam.get(part, [])):
                where = f"{exam['id']} {part} {n + 1}"
                if part == "order":
                    problems += check_order(where, q) + check_text(q["answers"][0], q["py"], words)
                    continue
                problems += check_choice(where, q)
                for line in q.get("lines", []):
                    problems += check_text(line["zh"], line["py"], words)
    return problems


LONGEST_SHARE = 45  # percent of a level's comprehension questions whose right answer is strictly the longest option


def check_answer_length(stories: list[dict], exams: list[dict]) -> list[str]:
    """A right answer that is usually the longest option can be guessed without reading. Chance with three
    options is about 33%."""
    asked: dict[int, list[bool]] = {}
    for story in stories:
        asked.setdefault(story["level"], []).extend(_longest(q) for q in story["questions"])
    for exam in exams:
        asked.setdefault(exam["level"], []).extend(_longest(q) for part in ("listening", "reading")
                                                   for q in exam.get(part, []))
    return [f"HSK {level}: the right answer is the longest option in {round(100 * sum(flags) / len(flags))}% of "
            f"{len(flags)} questions (at most {LONGEST_SHARE}%): lengthen the wrong options"
            for level, flags in sorted(asked.items()) if 100 * sum(flags) / len(flags) > LONGEST_SHARE]


def _longest(q: dict) -> bool:
    lengths = sorted(len(o) for o in q["options"])
    return len(q["answer"]) == lengths[-1] > lengths[-2]


def read_examples(level: int) -> dict[str, tuple[str, str, str]]:
    """word id -> (sentence, pinyin, English)."""
    path = EXAMPLES / f"hsk{level}.tsv"
    if not path.exists():
        return {}
    return {r[0]: (r[1], r[2], r[3]) for r in (line.split("\t") for line in path.read_text(encoding="utf-8").splitlines())}


def check_example(row: tuple, by_id: dict, words: dict) -> list[str]:
    word_id, sentence, pinyin, english = row
    word = by_id.get(word_id)
    if word is None:
        return [f"{word_id}: not a word of this level"]
    if word["hanzi"] not in sentence:
        return [f"{word['hanzi']}: not in its sentence {sentence}"]
    if not english.strip():
        return [f"{word['hanzi']}: no English"]
    return check_text(sentence, pinyin, words)


def check_examples() -> list[str]:
    problems = []
    for level in sorted({w["level"] for w in read("words.json")}):
        by_id = {w["id"]: w for w in read("words.json") if w["level"] == level}
        words = lexicon(level + 1, EXTRA)  # an example may lean one level up: its pinyin and English are shown
        for word_id, rest in read_examples(level).items():
            problems += check_example((word_id, *rest), by_id, words)
    return problems


def check_all() -> list[str]:
    return (check_grammar(read("grammar.json")) + check_stories(read("stories.json"))
            + check_exams(read("exams.json")) + check_examples()
            + check_answer_length(read("stories.json"), read("exams.json")))


if __name__ == "__main__":
    found = check_all()
    print("\n".join(found) if found else "Chinese content: OK")
    sys.exit(1 if found else 0)
