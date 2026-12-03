"""Loads an OSN subject from content/osn/<subject>/ (see CONTENT_FORMAT.md, "OSN classes").

Never raises: a broken file or item is left out and described in `Subject.problems`, so one bad
question can't stop a lesson. Content-quality rules (true versions, misconceptions, counts, reviews)
are checked by tools/validate_osn.py, not here.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..config import OSN_DIR

KINDS = ("bs", "mc", "calc")
LEVELS = ("K", "P")
ATOM_KINDS = ("fact", "concept", "skill")
LETTERS = "ABCDEFGHIJ"


@dataclass
class Atom:
    id: str
    topic: str
    title: str
    prereqs: list[str]
    level: str    # "K" (OSN-K) or "P" (OSN-P stretch)
    weight: int   # how often OSN-K tests its topic, 1-3
    kind: str     # "fact", "concept" or "skill"


@dataclass
class Topic:
    id: str
    title: str
    atoms: list[str]


@dataclass
class Card:
    atom: str
    title: str
    body: str
    picture: str | None = None


@dataclass
class Statement:
    text: str
    truth: bool
    atom: str
    why: str
    true_version: str | None = None
    misconception: str | None = None


@dataclass
class Item:
    id: str
    kind: str                     # "bs", "mc" or "calc"
    topic: str
    atoms: list[str]
    stem: str
    statements: list[Statement]   # bs only
    options: list[dict]           # mc only: [{"text", "misconception"?}], letters A, B, ... by position
    answer: str | None            # bs: "BSSB"; mc: the letter; calc: None (the template holds it)
    template: dict | None         # calc only
    explanation: str
    exam_only: bool = False


@dataclass
class ExamFormat:
    questions: int = 0
    minutes: int = 0
    kinds: list[str] = field(default_factory=list)
    source: str = ""
    scoring: dict = field(default_factory=dict)


@dataclass
class Subject:
    name: str
    title: str
    released: bool
    topics: dict[str, Topic]
    atoms: dict[str, Atom]
    cards: dict[str, Card]
    items: dict[str, Item]
    exams: list[dict]
    exam_format: ExamFormat
    problems: list[str]


class _Bad(ValueError):
    """One entry can't be used; the message says why."""


def _read(path: Path):
    with path.open(encoding="utf-8") as f:
        try:
            return json.load(f)
        except RecursionError:  # absurdly deep nesting: treat like any other broken JSON
            raise ValueError("nested too deeply") from None


def is_released(name: str, root: Path = OSN_DIR) -> bool:
    """True only when content/osn/<name>/syllabus.json says "released": true. Never raises."""
    try:
        data = _read(Path(root) / name / "syllabus.json")
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("released") is True


def _text(d: dict, key: str, optional: bool = False) -> str | None:
    value = d.get(key)
    if optional and value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise _Bad(f"{key} missing or not text")
    return value


def _list_of(d: dict, key: str, kind: type) -> list:
    value = d.get(key)
    if not isinstance(value, list) or not all(isinstance(v, kind) for v in value):
        raise _Bad(f"{key} must be a list of {kind.__name__}")
    return value


def _atom(d, topic: str) -> Atom:
    if not isinstance(d, dict):
        raise _Bad("atom is not an object")
    weight = d.get("weight")
    if type(weight) is not int:
        raise _Bad("weight must be a whole number")
    if d.get("level") not in LEVELS:
        raise _Bad("level must be K or P")
    if d.get("kind") not in ATOM_KINDS:
        raise _Bad("kind must be fact, concept or skill")
    return Atom(_text(d, "id"), topic, _text(d, "title"), list(_list_of(d, "prereqs", str)),
                d["level"], weight, d["kind"])


def _exam_format(d) -> ExamFormat:
    if not isinstance(d, dict):
        raise _Bad("exam_format missing")
    questions, minutes = d.get("questions"), d.get("minutes")
    if type(questions) is not int or type(minutes) is not int:
        raise _Bad("exam_format questions/minutes must be whole numbers")
    scoring = d.get("scoring")
    if not isinstance(scoring, dict):
        raise _Bad("exam_format scoring missing")
    return ExamFormat(questions, minutes, list(_list_of(d, "kinds", str)), d.get("source") or "", scoring)


def _card(d, atoms: dict) -> Card:
    if not isinstance(d, dict):
        raise _Bad("card is not an object")
    atom = _text(d, "atom")
    if atom not in atoms:
        raise _Bad(f"card for unknown atom {atom}")
    return Card(atom, _text(d, "title"), _text(d, "body"), _text(d, "picture", optional=True))


def _statement(d, atoms: list[str]) -> Statement:
    if not isinstance(d, dict):
        raise _Bad("statement is not an object")
    if not isinstance(d.get("truth"), bool):
        raise _Bad("statement truth must be true or false")
    atom = _text(d, "atom")
    if atom not in atoms:
        raise _Bad(f"statement atom {atom} is not in the item's atoms")
    return Statement(_text(d, "text"), d["truth"], atom, _text(d, "why"),
                     _text(d, "true_version", optional=True), _text(d, "misconception", optional=True))


def _item(d: dict, topic: str, known_atoms: dict) -> Item:
    kind = d.get("kind")
    if kind not in KINDS:
        raise _Bad(f"unknown kind {kind!r}")
    atoms = _list_of(d, "atoms", str)
    if not atoms:
        raise _Bad("no atoms")
    unknown = [a for a in atoms if a not in known_atoms]
    if unknown:
        raise _Bad(f"unknown atom {unknown[0]}")
    stem, explanation = _text(d, "stem"), _text(d, "explanation")
    if not isinstance(d.get("exam_only", False), bool):
        raise _Bad("exam_only must be true or false")
    statements, options, answer, template = [], [], None, None
    if kind == "bs":
        statements = [_statement(s, atoms) for s in _list_of(d, "statements", dict)]
        if not statements:
            raise _Bad("no statements")
        answer = "".join("B" if s.truth else "S" for s in statements)
    elif kind == "mc":
        options = _list_of(d, "options", dict)
        if len(options) < 2 or len(options) > len(LETTERS):
            raise _Bad("mc needs 2–10 options")
        for o in options:
            _text(o, "text")
        answer = d.get("answer")
        if not isinstance(answer, str) or answer not in LETTERS[:len(options)]:
            raise _Bad(f"answer {answer!r} is not one of the option letters")
    else:
        template = d.get("template")
        if not isinstance(template, dict) or not isinstance(template.get("vars"), dict):
            raise _Bad("calc template needs vars")
        _text(template, "answer")
        if not isinstance(template.get("steps", []), list):
            raise _Bad("calc template steps must be a list")
    return Item(d["id"], kind, topic, list(atoms), stem, statements, options, answer, template, explanation,
                d.get("exam_only", False))


def _entries(path: Path, key: str, problems: list[str], where: str) -> list:
    """The list under `key` in a JSON file; [] and a problem when the file is missing or broken."""
    if not path.exists():
        return []
    try:
        data = _read(path)
    except (OSError, ValueError) as exc:
        problems.append(f"{where}: can't read ({exc})")
        return []
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        problems.append(f"{where}: needs a list \"{key}\"")
        return []
    return data[key]


def load_subject(name: str, root: Path = OSN_DIR) -> Subject:
    base = Path(root) / name
    problems: list[str] = []
    subj = Subject(name, name, False, {}, {}, {}, {}, [], ExamFormat(), problems)
    try:
        syl = _read(base / "syllabus.json")
        if not isinstance(syl, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as exc:
        problems.append(f"{name}/syllabus.json: can't read ({exc})")
        return subj
    subj.title = syl.get("title") if isinstance(syl.get("title"), str) else name
    subj.released = syl.get("released") is True
    try:
        subj.exam_format = _exam_format(syl.get("exam_format"))
    except _Bad as exc:
        problems.append(f"{name}/syllabus.json: {exc}")

    topics = syl.get("topics")
    if not isinstance(topics, list):
        problems.append(f"{name}/syllabus.json: needs a list \"topics\"")
        topics = []
    for t in topics:
        if not isinstance(t, dict) or not isinstance(t.get("id"), str) or not isinstance(t.get("atoms"), list):
            problems.append(f"{name}/syllabus.json: a topic needs an id and a list of atoms")
            continue
        tid = t["id"]
        if tid in subj.topics:
            problems.append(f"{name}/syllabus.json: topic {tid} twice")
            continue
        topic = Topic(tid, t.get("title") if isinstance(t.get("title"), str) else tid, [])
        subj.topics[tid] = topic
        for n, a in enumerate(t["atoms"], 1):
            try:
                atom = _atom(a, tid)
            except _Bad as exc:
                problems.append(f"{name}/syllabus.json: topic {tid}, atom {n}: {exc}")
                continue
            if atom.id in subj.atoms:
                problems.append(f"{name}/syllabus.json: atom {atom.id} twice")
                continue
            subj.atoms[atom.id] = atom
            topic.atoms.append(atom.id)
    for atom in subj.atoms.values():  # an unknown prereq would keep its atom closed forever
        missing = [p for p in atom.prereqs if p not in subj.atoms]
        if missing:
            problems.append(f"{name}/syllabus.json: atom {atom.id}: unknown prereq {', '.join(missing)}")
            atom.prereqs = [p for p in atom.prereqs if p in subj.atoms]

    for tid in subj.topics:
        where = f"{name}/cards/{tid}.json"
        for n, c in enumerate(_entries(base / "cards" / f"{tid}.json", "cards", problems, where), 1):
            try:
                card = _card(c, subj.atoms)
            except _Bad as exc:
                problems.append(f"{where}: card {n}: {exc}")
                continue
            if card.atom in subj.cards:
                problems.append(f"{where}: second card for {card.atom}")
                continue
            subj.cards[card.atom] = card

        where = f"{name}/items/{tid}.json"
        for n, d in enumerate(_entries(base / "items" / f"{tid}.json", "items", problems, where), 1):
            iid = d.get("id") if isinstance(d, dict) else None
            if not isinstance(iid, str) or not iid:
                problems.append(f"{where}: item {n}: no id")
                continue
            if iid in subj.items:
                problems.append(f"{where}: item {iid} twice")
                continue
            try:
                subj.items[iid] = _item(d, tid, subj.atoms)
            except _Bad as exc:
                problems.append(f"{where}: item {iid}: {exc}")

    exam_dir = base / "exams"
    for path in sorted(exam_dir.glob("*.json")) if exam_dir.is_dir() else []:
        where = f"{name}/exams/{path.name}"
        try:
            exam = _read(path)
        except (OSError, ValueError) as exc:
            problems.append(f"{where}: can't read ({exc})")
            continue
        if not isinstance(exam, dict) or not isinstance(exam.get("items"), list):
            problems.append(f"{where}: needs a list \"items\"")
            continue
        missing = [i for i in exam["items"] if not (isinstance(i, str) and i in subj.items)]
        if missing:
            problems.append(f"{where}: unknown items {', '.join(map(str, missing))}")
            exam["items"] = [i for i in exam["items"] if isinstance(i, str) and i in subj.items]
        exam.setdefault("id", path.stem)
        subj.exams.append(exam)
    return subj


# ---- progressive release (spec 3: a class goes live topic by topic) --------------------------------------------

def topic_ids(subj: Subject, tid: str) -> list[str]:
    """The ids a topic's review must cover: its cards (by atom id), then its items."""
    topic = subj.topics.get(tid)
    cards = [a for a in topic.atoms if a in subj.cards] if topic else []
    return cards + [iid for iid, item in subj.items.items() if item.topic == tid]


def has_material(subj: Subject, tid: str) -> bool:
    """The topic has at least one card or item (a topic not written yet has none)."""
    return bool(topic_ids(subj, tid))


def read_reviews(name: str, tid: str, root: Path = OSN_DIR) -> dict[str, list[dict]]:
    """review/<topic>.json as {id: [its review entries]}; {} when the file is missing or broken."""
    try:
        data = _read(Path(root) / name / "review" / f"{tid}.json")
    except (OSError, ValueError):
        return {}
    verdicts: dict[str, list[dict]] = {}
    if isinstance(data, dict) and isinstance(data.get("reviews"), list):
        for r in data["reviews"]:
            if isinstance(r, dict) and isinstance(r.get("id"), str):
                verdicts.setdefault(r["id"], []).append(r)
    return verdicts


def content_hash(subj: Subject, rid: str) -> str | None:
    """A short hash of a card (by atom id) or item as loaded: a review verdict stores it, and the verdict counts
    only while the content still has the same hash (an edit after the review makes it unreviewed). None when
    there is no such card or item."""
    obj = subj.items.get(rid) or subj.cards.get(rid)
    if obj is None:
        return None
    raw = json.dumps(asdict(obj), ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def verdict(subj: Subject, rid: str, entries: list[dict] | None) -> str:
    """The review state of one card or item: "missing" (no review), "fix" (a verdict that is not ok), "stale"
    (ok, but for other content: edited after the review, or no hash recorded) or "ok"."""
    if not entries:
        return "missing"
    if any(r.get("verdict") != "ok" for r in entries):
        return "fix"
    current = content_hash(subj, rid)
    if any(r.get("hash") != current for r in entries):
        return "stale"
    return "ok"


def reviewed_topics(subj: Subject, root: Path = OSN_DIR) -> set[str]:
    """Topics with material whose every card and item has an "ok" review for its current content."""
    done = set()
    for tid in subj.topics:
        ids = topic_ids(subj, tid)
        if not ids:
            continue
        verdicts = read_reviews(subj.name, tid, root)
        if all(verdict(subj, i, verdicts.get(i)) == "ok" for i in ids):
            done.add(tid)
    return done


def for_kids(subj: Subject, root: Path = OSN_DIR, preview: bool = False) -> Subject:
    """The subject as a kid may see it: the cards and items of a topic without an "ok" review on every one of
    them are left out, and so is any practice exam using a left-out item. Topics and atoms all stay (coverage
    counts every K atom of the syllabus map). preview (teacher preview): everything, unchanged.
    Changes `subj` in place and returns it (callers load a fresh Subject for this)."""
    if preview:
        return subj
    ok = reviewed_topics(subj, root)
    held = {tid for tid in subj.topics if tid not in ok}
    held_atoms = {a for tid in held for a in subj.topics[tid].atoms}
    subj.cards = {a: c for a, c in subj.cards.items() if a not in held_atoms}
    subj.items = {iid: it for iid, it in subj.items.items() if it.topic not in held}
    subj.exams = [e for e in subj.exams if all(i in subj.items for i in e.get("items", []))]
    return subj
