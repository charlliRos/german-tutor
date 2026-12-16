"""Check the written Chinese content (content/zh/grammar.json, stories.json, exams.json):
only words of the item's level or below, pinyin that matches the word list syllable by syllable, and questions
with one answer that is among the options.

  python tools/validate_zh.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZH = ROOT / "content" / "zh"
PUNCTUATION = "，。？！、：；“”‘’（）… ,.?!"


def read(name: str):
    return json.loads((ZH / name).read_text(encoding="utf-8"))


def lexicon(level: int, names: dict[str, str]) -> dict[str, list[list[str]]]:
    """word -> its accepted readings, from the word list up to `level` plus the content's own names."""
    out: dict[str, list[list[str]]] = {}
    for w in read("words.json"):
        if w["level"] <= level:
            out.setdefault(w["hanzi"], []).append(w["pinyin"].split())
    for hanzi, pinyin in names.items():
        out.setdefault(hanzi, []).append(pinyin.split())
    return out


def _fits(said: list[str], readings: list[list[str]]) -> bool:
    """A syllable may also be written neutral (tone 5) where speech drops the tone."""
    return any(len(r) == len(said) and all(s == want or s == want[:-1] + "5" for s, want in zip(said, r))
               for r in readings)


def check_text(zh: str, pinyin: str | None, words: dict) -> list[str]:
    """Problems with one piece of Chinese: every part must split into known words (longest first), and the
    pinyin (when given) must have their readings in order."""
    text = "".join(c for c in zh if c not in PUNCTUATION and c != "_")
    said = pinyin.split() if pinyin is not None else None
    if said is not None and len(said) != len(text):
        return [f"{zh}: {len(said)} pinyin syllables for {len(text)} characters"]
    problems, i = [], 0
    longest = max(map(len, words))
    while i < len(text):
        found = None
        for n in range(min(longest, len(text) - i), 0, -1):
            part = text[i:i + n]
            if part in words and (said is None or _fits(said[i:i + n], words[part])):
                found = n
                break
        if not found:
            known = any(text[i:i + n] in words for n in range(1, longest + 1))
            problems.append(f"{zh}: {'pinyin does not fit' if known else 'word above the level or unknown'} "
                            f"at '{text[i]}'" + (f" ({said[i]})" if said else ""))
            found = 1
        i += found
    return problems


def check_choice(where: str, q: dict) -> list[str]:
    options = q.get("options", [])
    if len(options) < 2 or len(set(options)) != len(options) or options.count(q.get("answer")) != 1:
        return [f"{where}: needs different options with the answer among them"]
    return []


def check_order(where: str, q: dict) -> list[str]:
    chunks, answers = q.get("chunks", []), q.get("answers", [])
    if not answers or any(sorted("".join(chunks)) != sorted(a) for a in answers):
        return [f"{where}: every accepted order must use exactly the chunks"]
    return []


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
        words = lexicon(story["level"], story.get("names", {}))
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


def check_all() -> list[str]:
    return (check_grammar(read("grammar.json")) + check_stories(read("stories.json"))
            + check_exams(read("exams.json")))


if __name__ == "__main__":
    found = check_all()
    print("\n".join(found) if found else "Chinese content: OK")
    sys.exit(1 if found else 0)
