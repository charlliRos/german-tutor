"""Add stories, grammar points and practice exams from a short draft; the pinyin is filled in from the word list.

  python tools/zh_content.py <level> <draft> <cedict.txt>

Draft:
  == stories            (or: == reader <name>)
  # <id> | <Chinese title> | <English title>
  <Chinese> || <English>
  ? <question> | <right answer> | <wrong> | <wrong>
  == grammar
  # <id> | <title> | <explanation>
  ex: <Chinese> || <English>
  gap: <Chinese with ___> || <English> || <right>|<wrong>|<wrong> || <why>
  ord: <chunk>/<chunk> || <English> || <another good order, if any>
  == exam <number>
  L: <line>/<line> || <question> | <right> | <wrong> | <wrong>
  R: (the same, read instead of heard)
  O: <chunk>/<chunk> || <English> || <another good order>

{好|hao4} forces a reading. An entry whose id is already there is replaced. Words above the level are listed in the
entry's "names" (with their reading) and printed, so that they can be checked."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.validate_zh import EXTRA, PUNCTUATION, ZH, lexicon  # noqa: E402

# characters with several readings: the one meant unless a word says otherwise
USUAL = {"了": "le5", "的": "de5", "得": "de5", "地": "de5", "着": "zhe5", "过": "guo4", "还": "hai2", "长": "chang2",
         "都": "dou1", "只": "zhi3", "行": "xing2", "为": "wei4", "种": "zhong3", "重": "zhong4", "发": "fa1",
         "要": "yao4", "看": "kan4", "好": "hao3", "和": "he2", "个": "ge4", "啊": "a5", "吧": "ba5", "呢": "ne5",
         "吗": "ma5", "谁": "shei2", "那": "na4", "哪": "na3", "这": "zhe4", "大": "da4", "少": "shao3",
         "教": "jiao1", "觉": "jue2", "便": "bian4", "处": "chu4", "相": "xiang1", "难": "nan2", "应": "ying1",
         "当": "dang1", "将": "jiang1", "更": "geng4", "只有": "zhi3 you3", "倒": "dao4", "场": "chang3",
         "假": "jia4", "间": "jian1", "空": "kong4", "差": "cha4", "转": "zhuan3", "数": "shu4", "背": "bei4",
         "干": "gan4", "分": "fen1", "兴": "xing4", "几": "ji3", "没": "mei2", "上": "shang4", "给": "gei3",
         "便宜": "pian2 yi5", "长大": "zhang3 da4", "长得": "zhang3 de5", "睡着": "shui4 zhao2", "着急": "zhao2 ji2"}
# phrases in which one character has a reading of its own: (phrase, the character, its reading)
FIXED = [("社长", "长", "zhang3"), ("为人所", "为", "wei2"), ("为大家所", "为", "wei2"), ("为人们所", "为", "wei2"),
         ("为表面现象所", "为", "wei2"), ("为广大读者所", "为", "wei2"), ("为目的", "为", "wei2"), ("为单位", "为", "wei2"),
         ("他为榜样", "为", "wei2"), ("人为乐", "为", "wei2"), ("得给家里", "得", "dei3"), ("快去还", "还", "huan2"),
         ("还钱", "还", "huan2"), ("随地扔", "地", "di4"), ("他得负责", "得", "dei3"), ("那得看", "得", "dei3"),
         ("钱还给", "还", "huan2"), ("款还清", "还", "huan2"), ("馆还书", "还", "huan2"), ("通借通还", "还", "huan2"),
         ("应大家", "应", "ying4"), ("在地里", "地", "di4"), ("睡不着", "着", "zhao2"), ("出差", "差", "chai1")]
MEASURE = re.compile(r"[一两二三四五六七八九十几这那每]只(?![是有要好能会想不见])")


def cedict(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"\S+ (\S+) \[([^\]]+)\]", line)
        if m:
            said = m[2].lower().replace("u:", "v")
            if not m[2][0].isupper() or m[1] not in out:
                out[m[1]] = said
    return out


class Reader:
    """Pinyin for the sentences of one entry, collecting the words the level doesn't list."""

    def __init__(self, level: int, extra: int, dictionary: dict[str, str]):
        listed = lexicon(level + extra, EXTRA)
        self.words = {w: self._choose(w, [" ".join(r) for r in readings], dictionary) for w, readings in listed.items()}
        self.dictionary = dictionary
        self.names: dict[str, str] = {}
        self.forced: dict[str, str] = {}

    @staticmethod
    def _choose(word: str, readings: list[str], dictionary: dict[str, str]) -> str:
        for want in (USUAL.get(word), dictionary.get(word)):
            if want in readings:
                return want
        return readings[0]

    def read(self, marked: str) -> tuple[str, str]:
        """(the text without {…|…} marks, its pinyin)."""
        forced: dict[int, str] = {}
        plain = ""
        for part in re.split(r"(\{[^}]*\})", marked):
            if part.startswith("{"):
                text, said = part[1:-1].split("|")
                for i, syllable in enumerate(said.split()):
                    forced[len(plain) + i] = syllable
                plain += text
            else:
                plain += part
        chars = [i for i, c in enumerate(plain) if c not in PUNCTUATION and c != "_"]
        text = "".join(plain[i] for i in chars)
        best: list = [None] * (len(text) + 1)  # (cost, words) for the rest of the text from i
        best[len(text)] = (0, [])
        for i in range(len(text) - 1, -1, -1):
            for n in range(1, min(8, len(text) - i) + 1):
                word = text[i:i + n]
                if best[i + n] is None:
                    continue
                if word in self.words:
                    cost = 10
                elif word in self.dictionary:
                    cost = 21 if n > 1 else 40  # two listed words beat a dictionary compound
                else:
                    continue
                if best[i] is None or cost + best[i + n][0] < best[i][0]:
                    best[i] = (cost + best[i + n][0], [word, *best[i + n][1]])
        if best[0] is None:
            raise ValueError(f"cannot read {plain}")
        said: list[str] = []
        for word in best[0][1]:
            if word in self.words:
                said += self.words[word].split()
                if word in EXTRA:
                    self.names[word] = EXTRA[word]
            else:
                reading = USUAL.get(word) or self.dictionary[word]
                self.names[word] = reading
                said += reading.split()
        for m in MEASURE.finditer(text):
            said[m.end() - 1] = "zhi1"
        for phrase, char, said_as in FIXED:
            for m in re.finditer(phrase, text):
                said[m.start() + phrase.index(char)] = said_as
                if phrase not in self.words and phrase in self.dictionary:  # the checker needs to know it too
                    self.names[phrase] = " ".join(said[m.start():m.end()])
        for i, position in enumerate(chars):
            if position in forced:
                said[i] = forced[position]
                if len(text[i]) == 1 and text[i] not in self.words:
                    self.names[text[i]] = forced[position]
        return plain, " ".join(said)


def blocks(draft: str):
    """(section, header line or None, lines) for every entry."""
    section, head, lines = "", None, []
    for raw in draft.splitlines() + ["== end"]:
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("==", "#")):
            if head is not None or lines:
                yield section, head, lines
            head, lines = None, []
            if line.startswith("=="):
                section = line[2:].strip()
            else:
                head = line[1:].strip()
        else:
            lines.append(line)


def _split(text: str) -> list[str]:
    return [p.strip() for p in text.split("||")]


def _order(reader: Reader, rest: str) -> dict:
    chunks, english, *others = _split(rest)
    chunks = chunks.split("/")
    first, pinyin = reader.read("".join(chunks))
    pieces = [re.sub(r"\{([^|}]*)\|[^}]*\}", r"\1", c) for c in chunks]
    return {"chunks": pieces, "answers": [first, *others], "py": pinyin, "en": english}


def _choice(spec: str) -> dict:
    question, right, *wrong = [p.strip() for p in spec.split("|")]
    return {"q": question, "options": [right, *wrong], "answer": right}


def build(level: int, draft: str, dictionary: dict[str, str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {"stories": [], "grammar": [], "exams": []}
    for section, head, lines in blocks(draft):
        kind, _, arg = section.partition(" ")
        reader = Reader(level, 1 if kind == "reader" else 0, dictionary)
        if kind in ("stories", "reader"):
            ident, zh, en = [p.strip() for p in head.split("|")]
            title, pinyin = reader.read(zh)
            entry = {"id": ident, "level": level}
            if kind == "reader":
                entry["reader"] = arg
            sentences, questions = [], []
            for line in lines:
                if line.startswith("?"):
                    questions.append(_choice(line[1:]))
                    continue
                zh, en_line = _split(line)
                text, said = reader.read(zh)
                sentences.append({"zh": text, "py": said, "en": en_line})
            entry |= {"names": reader.names, "title": {"zh": title, "py": pinyin, "en": en},
                      "sentences": sentences, "questions": questions}
            out["stories"].append(entry)
        elif kind == "grammar":
            ident, title, explain = [p.strip() for p in head.split("|", 2)]
            examples, items = [], []
            for line in lines:
                tag, rest = line.split(":", 1)
                if tag == "ex":
                    zh, en = _split(rest)
                    text, said = reader.read(zh)
                    examples.append({"zh": text, "py": said, "en": en})
                elif tag == "gap":
                    zh, en, options, why = _split(rest)
                    options = [o.strip() for o in options.split("|")]
                    full, said = reader.read(zh.replace("___", options[0]))
                    for option in options[1:]:
                        reader.read(option)
                    items.append({"kind": "gap", "zh": re.sub(r"\{([^|}]*)\|[^}]*\}", r"\1", zh), "options": options,
                                  "answer": options[0], "py": said, "en": en, "why": why})
                else:
                    items.append({"kind": "order", **_order(reader, rest)})
            out["grammar"].append({"id": ident, "level": level, "title": title, "explain": explain,
                                   "names": reader.names, "examples": examples, "items": items})
        else:
            number = int(arg)
            entry = {"id": f"e{level}-mock{'' if number == 1 else number}", "level": level,
                     "title": f"HSK {level} practice exam {number}"}
            parts: dict[str, list] = {"listening": [], "reading": [], "order": []}
            for line in lines:
                tag, rest = line.split(":", 1)
                if tag == "O":
                    parts["order"].append(_order(reader, rest))
                    continue
                spoken, question = _split(rest)
                said = []
                for part in spoken.split("/"):
                    text, pinyin = reader.read(part.strip())
                    said.append({"zh": text, "py": pinyin, "en": ""})
                parts["listening" if tag == "L" else "reading"].append({"lines": said, **_choice(question)})
            out["exams"].append(entry | {"names": reader.names} | parts)
    return out


def main(argv: list[str]) -> int:
    level, draft, dictionary = int(argv[0]), Path(argv[1]).read_text(encoding="utf-8"), cedict(argv[2])
    above: dict[str, str] = {}
    for name, entries in build(level, draft, dictionary).items():
        if not entries:
            continue
        path = ZH / f"{name}.json"
        old = json.loads(path.read_text(encoding="utf-8"))
        new = {e["id"]: e for e in entries}
        merged = [new.pop(e["id"], e) for e in old] + list(new.values())
        path.write_text(json.dumps(merged, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{name}: {len(entries)} written")
        for entry in entries:
            above |= entry["names"]
    print(f"above the level ({len(above)}):", " ".join(f"{w}={p}" for w, p in above.items() if w not in EXTRA))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
