"""Format check for OSN content (CONTENT_FORMAT.md, "OSN classes"; spec 6.2 and 6.3 stage 4). No AI.

    python tools/validate_osn.py [subject] [--no-reviews]

With no subject, checks biologi and kimia. Prints one line per problem (file, id, what is wrong) and exits 1 if
there are any. --no-reviews skips the release-only rules (an `ok` fact-check verdict for the current content of
every card and item; a released class has at least one such topic), for content that is still being written.

Progressive release (spec 3, user decision 2026-12-03): a class goes live with its first written and checked
topic. A topic with no material yet (no card, no item) is allowed and needs nothing; a topic with any material
needs all of it (every atom's card and lesson items, and with reviews every verdict `ok`). Practice exams are
optional; any exam present must pass its checks.

Two items are duplicates when their stem and their statements (bs) or options (mc) match after normalising
(case, punctuation, spacing; statements/options in any order): generic bs stems are normal in OSN.
"""
from __future__ import annotations

import argparse
import itertools
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import OSN_DIR  # noqa: E402
from app.osn.content import (KINDS, LETTERS, Atom, Subject, content_hash, has_material, load_subject,  # noqa: E402
                             reviewed_topics, topic_ids, verdict)
from app.osn.evaluate import instantiate  # noqa: E402

SUBJECTS = ("biologi", "kimia")
MIN_LESSON_ITEMS = 3
BS_STATEMENTS = 4
MC_OPTIONS = 5
DRAWS = 20
MAX_END_VARS = 10  # more variables than this: only "all low" and "all high" instead of every combination
LEVEL_RANK = {"K": 0, "P": 1}
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")


def _blank(value) -> bool:
    return not isinstance(value, str) or not value.strip()


def _normalise(text) -> str:
    return re.sub(r"[\W_]+", " ", text.casefold()).strip() if isinstance(text, str) else ""


def _content_key(item) -> tuple:
    """What makes two items the same question: the stem plus the statements (bs) or options (mc), each
    normalised and in any order. Generic bs stems ("Tentukan B atau S ...") are normal, so the stem alone
    is not enough."""
    if item.kind == "bs":
        rest = sorted(_normalise(s.text) for s in item.statements)
    elif item.kind == "mc":
        rest = sorted(_normalise(o.get("text")) for o in item.options)
    else:
        rest = []
    return (item.kind, _normalise(item.stem), *rest)


def _cycles(subj: Subject) -> list[list[str]]:
    """Each prerequisite cycle once, as a path that starts and ends at the same atom."""
    found, seen_sets = [], set()
    state: dict[str, int] = {}  # 1 = on the current path, 2 = done

    def visit(aid: str, path: list[str]):
        state[aid] = 1
        path.append(aid)
        for p in subj.atoms[aid].prereqs:
            if state.get(p) == 1:
                cycle = path[path.index(p):] + [p]
                key = frozenset(cycle)
                if key not in seen_sets:
                    seen_sets.add(key)
                    found.append(cycle)
            elif p not in state:
                visit(p, path)
        path.pop()
        state[aid] = 2

    for aid in subj.atoms:
        if aid not in state:
            visit(aid, [])
    return found


class _RecordingRandom:
    """Stands in for random.Random in instantiate: hands out either real draws or range ends, and remembers them
    so a failure can name the values that broke the template."""

    def __init__(self, rng: random.Random | None = None, ends: tuple[int, ...] = ()):
        self.rng, self.ends, self.given = rng, iter(ends), []

    def uniform(self, lo, hi):
        value = self.rng.uniform(lo, hi) if self.rng else (lo if next(self.ends) == 0 else hi)
        self.given.append(value)
        return value


def _describe(template: dict, given: list) -> str:
    parts = []
    for (name, spec), value in zip(template["vars"].items(), given):
        try:
            value = round(value, int(spec[2]))
        except (TypeError, ValueError, IndexError, OverflowError):
            pass
        parts.append(f"{name}={value:g}" if isinstance(value, (int, float)) else f"{name}={value}")
    return ", ".join(parts)


def _template_problem(item_id: str, template: dict) -> str | None:
    """Why the template can't be used (range ends first, then DRAWS seeded draws), or None."""
    names = list(template["vars"])
    if len(names) <= MAX_END_VARS:
        ends = list(itertools.product((0, 1), repeat=len(names)))
    else:
        ends = [(0,) * len(names), (1,) * len(names)]
    tries = [(_RecordingRandom(ends=e), "at range ends") for e in ends]
    seeded = random.Random(item_id)
    tries += [(_RecordingRandom(rng=seeded), "for drawn values") for _ in range(DRAWS)]
    for rng, when in tries:
        try:
            instantiate(template, rng)
        except (ValueError, ArithmeticError, TypeError) as exc:
            values = _describe(template, rng.given)
            return f"template fails {when}" + (f" ({values})" if values else "") + f": {exc}"
    return None


def _check_item(item, file: str, subj: Subject, errors: list[str]):
    where = f"{file}: item {item.id}"
    primary = item.atoms[0]
    if not re.fullmatch(re.escape(primary) + r"\.\d{2,}", item.id):
        errors.append(f"{where}: id should be its first atom ({primary}) followed by .NN")
    if subj.atoms[primary].topic != item.topic:
        errors.append(f"{where}: its first atom {primary} belongs to topic {subj.atoms[primary].topic}, "
                      f"so the item belongs in items/{subj.atoms[primary].topic}.json")
    if item.kind == "bs":
        if len(item.statements) != BS_STATEMENTS:
            errors.append(f"{where}: needs {BS_STATEMENTS} statements, has {len(item.statements)}")
        for n, s in enumerate(item.statements, 1):
            if not s.truth:
                for key in ("true_version", "misconception"):
                    if _blank(getattr(s, key)):
                        errors.append(f"{where}: statement {n} is false but has no {key}")
    elif item.kind == "mc":
        if len(item.options) != MC_OPTIONS:
            errors.append(f"{where}: needs {MC_OPTIONS} options, has {len(item.options)}")
        for letter, option in zip(LETTERS, item.options):
            if letter == item.answer:
                if not _blank(option.get("misconception")):
                    errors.append(f"{where}: option {letter} is the right answer but has a misconception")
            elif _blank(option.get("misconception")):
                errors.append(f"{where}: option {letter} is wrong but has no misconception")
    else:
        template = item.template
        texts = [item.stem] + [s.get("text", "") for s in template.get("steps", []) if isinstance(s, dict)]
        unknown = sorted({p for t in texts if isinstance(t, str) for p in PLACEHOLDER.findall(t)}
                         - set(template["vars"]))
        if unknown:
            errors.append(f"{where}: {', '.join('{' + u + '}' for u in unknown)} in the stem or steps "
                          f"is not a template variable")
        problem = _template_problem(item.id, template)
        if problem:
            errors.append(f"{where}: {problem}")


def atom_problems(subj: Subject, atom: Atom, check_kinds: bool = True) -> list[str]:
    """What the atom lacks of its minimum material (spec 6.2), one line each naming the file: its study card,
    3 lesson items that count for it (items listing a higher-level atom don't), one of them of an exam kind
    (check_kinds), and for a Kimia skill a calc item with worked steps. [] when complete. Shared with
    tools/osn_pipeline.py (todo, status)."""
    name, fmt, problems = subj.name, subj.exam_format, []
    if atom.id not in subj.cards:
        problems.append(f"{name}/cards/{atom.topic}.json: atom {atom.id} has no study card")
    file = f"{name}/items/{atom.topic}.json"
    rank = LEVEL_RANK[atom.level]
    counted = [it for it in subj.items.values()
               if not it.exam_only and atom.id in it.atoms
               and all(LEVEL_RANK[subj.atoms[a].level] <= rank for a in it.atoms)]
    if len(counted) < MIN_LESSON_ITEMS:
        problems.append(f"{file}: atom {atom.id}: {len(counted)} lesson items count for it, needs at least "
                        f"{MIN_LESSON_ITEMS} (items listing a P atom don't count for a K atom)")
    elif check_kinds and fmt.kinds and not any(it.kind in fmt.kinds for it in counted):
        problems.append(f"{file}: atom {atom.id}: none of its lesson items is of an exam kind "
                        f"({', '.join(fmt.kinds)})")
    if name == "kimia" and atom.kind == "skill":
        if not any(it.kind == "calc" and atom.id in it.atoms and it.template.get("steps")
                   for it in subj.items.values()):
            problems.append(f"{file}: skill atom {atom.id} has no calc item with worked steps")
    return problems


def _check_reviews(subj: Subject, base: Path, errors: list[str]):
    name = subj.name
    for tid, topic in subj.topics.items():
        file = f"{name}/review/{tid}.json"
        expected = topic_ids(subj, tid)
        if not expected and not (base / "review" / f"{tid}.json").exists():
            continue  # not written yet: nothing to review
        try:
            data = json.loads((base / "review" / f"{tid}.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            errors.append(f"{file}: missing (every card and item of topic {tid} needs a review)")
            continue
        except (OSError, ValueError, RecursionError) as exc:
            errors.append(f"{file}: can't read ({exc})")
            continue
        if not isinstance(data, dict) or not isinstance(data.get("reviews"), list):
            errors.append(f"{file}: needs a list \"reviews\"")
            continue
        verdicts: dict[str, list[dict]] = {}
        known = set(topic.atoms) | {iid for iid, item in subj.items.items() if item.topic == tid}
        items_broken = any(p.startswith(f"{name}/items/{tid}.json:") for p in subj.problems)
        for r in data["reviews"]:
            if isinstance(r, dict) and isinstance(r.get("id"), str):
                verdicts.setdefault(r["id"], []).append(r)
        if not items_broken:  # a dropped item's review is not stale: the loader already said why it was dropped
            for rid in verdicts:
                if rid not in known:
                    errors.append(f"{file}: review for {rid}, which is not a card or item of topic {tid}")
        for rid in expected:
            if rid not in verdicts:
                what = "card" if rid in subj.cards and rid not in subj.items else "item"
                errors.append(f"{file}: {what} {rid} has no review")
                continue
            state = verdict(subj, rid, verdicts[rid])
            if state == "fix":
                r = next(r for r in verdicts[rid] if r.get("verdict") != "ok")
                problem = r.get("problem") if isinstance(r.get("problem"), str) else ""
                errors.append(f"{file}: {rid}: verdict is {r.get('verdict')!r}, not \"ok\""
                              + (f" ({problem})" if problem.strip() else ""))
            elif state == "stale":
                errors.append(f"{file}: {rid}: changed since its review (hash {content_hash(subj, rid)} not in "
                              f"the review): check it again")


def _check_exams(subj: Subject, base: Path, fmt_ok: bool, errors: list[str]):
    name, fmt = subj.name, subj.exam_format
    exam_dir = base / "exams"
    ids: dict[str, str] = {}
    paths = sorted(exam_dir.glob("*.json")) if exam_dir.is_dir() else []
    for path in paths:
        file = f"{name}/exams/{path.name}"
        try:
            exam = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            continue  # the loader already reported it
        if not isinstance(exam, dict) or not isinstance(exam.get("items"), list):
            continue  # reported by the loader
        eid = exam.get("id", path.stem)
        if _blank(eid):
            errors.append(f"{file}: id must be text, not {eid!r}")
        elif eid in ids:
            errors.append(f"{file}: exam id {eid} is also used by {ids[eid]}")
        else:
            ids[eid] = file
        if _blank(exam.get("title")):
            errors.append(f"{file}: needs a title")
        listed = exam["items"]
        twice = sorted({i for i in listed if isinstance(i, str) and listed.count(i) > 1})
        if twice:
            errors.append(f"{file}: lists {', '.join(twice)} more than once")
        known = [subj.items[i] for i in dict.fromkeys(listed) if isinstance(i, str) and i in subj.items]
        lesson = [it.id for it in known if not it.exam_only]
        if lesson:
            errors.append(f"{file}: {', '.join(lesson)} are lesson items; exams use only exam_only items")
        if not fmt_ok:
            continue
        if len(listed) != fmt.questions:
            errors.append(f"{file}: has {len(listed)} questions, exam_format says {fmt.questions}")
        kinds = sorted({it.kind for it in known})
        off = [k for k in kinds if k not in fmt.kinds]
        if off:
            errors.append(f"{file}: uses {', '.join(off)} questions, but exam_format kinds are "
                          f"{', '.join(fmt.kinds)}")
        unscored = [k for k in kinds if k not in fmt.scoring]
        if unscored:
            errors.append(f"{file}: no scoring rule in exam_format for {', '.join(unscored)} questions")


def check_subject(name: str, root: Path = OSN_DIR, require_reviews: bool = True) -> list[str]:
    """Every format problem in content/osn/<name>/, one line each naming the file and id. [] when clean."""
    base = Path(root) / name
    subj = load_subject(name, root)
    errors = list(subj.problems)
    if any(p.startswith(f"{name}/syllabus.json: can't read") for p in subj.problems):
        return errors
    syllabus = f"{name}/syllabus.json"
    fmt = subj.exam_format

    fmt_ok = not any(p.startswith(f"{syllabus}: exam_format") for p in subj.problems)
    if fmt_ok:
        if fmt.questions < 1:
            errors.append(f"{syllabus}: exam_format questions must be at least 1")
            fmt_ok = False
        for k in fmt.kinds:
            if k not in KINDS:
                errors.append(f"{syllabus}: exam_format kind {k!r} is not one of {', '.join(KINDS)}")
            elif k not in fmt.scoring:
                errors.append(f"{syllabus}: exam_format has no scoring rule for {k} questions")

    for atom in subj.atoms.values():
        if not 1 <= atom.weight <= 3:
            errors.append(f"{syllabus}: atom {atom.id}: weight must be 1, 2 or 3, not {atom.weight}")
        parts = atom.id.split(".")
        if len(parts) != 3 or parts[1] != atom.topic or not all(parts):
            errors.append(f"{syllabus}: atom {atom.id}: id should be <subject>.{atom.topic}.<name>")
        for p in atom.prereqs:
            if atom.level == "K" and subj.atoms[p].level == "P":
                errors.append(f"{syllabus}: atom {atom.id} is K but needs the P atom {p}; K atoms open before "
                              f"any P atom, so it would never open")
    for cycle in _cycles(subj):
        errors.append(f"{syllabus}: prerequisite cycle: {' -> '.join(cycle)}")

    for sub in ("cards", "items", "review"):
        folder = base / sub
        for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            if path.stem not in subj.topics:
                errors.append(f"{name}/{sub}/{path.name}: there is no topic {path.stem} in syllabus.json, "
                              f"so this file is ignored")
    written = {tid for tid in subj.topics if has_material(subj, tid)}
    for atom in subj.atoms.values():
        if atom.topic in written:
            errors += atom_problems(subj, atom, check_kinds=fmt_ok)

    seen: dict[tuple, str] = {}
    for item in subj.items.values():
        file = f"{name}/items/{item.topic}.json"
        _check_item(item, file, subj, errors)
        key = _content_key(item)
        if key in seen:
            first = subj.items[seen[key]]
            errors.append(f"{file}: item {item.id}: same question (stem and statements/options) as item "
                          f"{first.id} ({name}/items/{first.topic}.json)")
        else:
            seen[key] = item.id

    _check_exams(subj, base, fmt_ok, errors)
    if require_reviews:
        _check_reviews(subj, base, errors)
        if subj.released and not reviewed_topics(subj, root):
            errors.append(f"{syllabus}: released, but no topic has material with an \"ok\" review on every card "
                          f"and item: kids would get an empty class")
    return errors


def main(argv: list[str] | None = None, root: Path = OSN_DIR) -> int:
    parser = argparse.ArgumentParser(description="Check OSN content against CONTENT_FORMAT.md.")
    parser.add_argument("subject", nargs="?", help="biologi or kimia (default: both)")
    parser.add_argument("--no-reviews", action="store_true", help="don't require ok fact-check verdicts")
    args = parser.parse_args(argv)
    total = 0
    for name in [args.subject] if args.subject else SUBJECTS:
        errors = check_subject(name, root, require_reviews=not args.no_reviews)
        for e in errors:
            print(e)
        print(f"{name}: {len(errors)} problem{'' if len(errors) == 1 else 's'}" if errors else f"{name}: OK")
        total += len(errors)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
