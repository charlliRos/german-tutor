"""Merge helper for the OSN content pipeline (spec 6.3). No AI here: the controller runs the writer and checker
agents with the prompts in tools/osn_prompts/ and feeds their JSON replies to this tool.

    python tools/osn_pipeline.py todo <subject>                    what is left, as a JSON list (one per topic)
    python tools/osn_pipeline.py merge <subject> <topic> <file>    add/replace cards and items of one topic
    python tools/osn_pipeline.py merge-exam <subject> <file>       a practice exam: its exam_only items + exams/<id>.json
    python tools/osn_pipeline.py review <subject> <topic> <file> [--model NAME]   record the checker's verdicts
    python tools/osn_pipeline.py eval <template-json or file> [--set m=2.5 ...] [--seed N]   work a calc template out
    python tools/osn_pipeline.py status [subject]                  per subject: progress vs. checklist 10-12

merge upserts by card atom / item id (writers deliver 5-8 atoms at a time, never a whole topic), writes the files
in a stable layout (merging the same reply twice changes nothing), records new and changed questions in
content/item_versions.json, and drops the review of every card or item whose content changed: it has to be
checked again. Progressive release: the app holds back a topic from kids until every card and item in it has an
`ok` verdict (app/osn/content.for_kids), so commit and push a live topic only when `todo` no longer lists it.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import versions  # noqa: E402
from app.config import OSN_DIR  # noqa: E402
from app.osn.ask import fill, fmt_number  # noqa: E402
from app.osn.content import has_material, load_subject, read_reviews, topic_ids  # noqa: E402
from app.osn.evaluate import evaluate, instantiate  # noqa: E402

SUBJECTS = ("biologi", "kimia")
MIN_LESSON_ITEMS = 3
MIN_EXAMS = 3  # checklist 11 (spec 6.2); no longer needed for release (progressive release)
LEVEL_RANK = {"K": 0, "P": 1}
VERDICTS = ("ok", "fix")


class PipelineError(ValueError):
    """The reply can't be merged; nothing was written. The message says why."""


# ---- files -------------------------------------------------------------------------------------------------

def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise PipelineError(f"{path}: can't read ({exc})") from None


def _write_json(path: Path, data) -> None:
    """One stable layout (indent 1, UTF-8, newline at the end), written via a temp file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def _entries(path: Path, key: str) -> list:
    data = _read_json(path)
    if data is None:
        return []
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise PipelineError(f"{path}: needs a list \"{key}\"")
    return data[key]


def _subject(name: str, root: Path):
    subj = load_subject(name, root)
    if any(p.startswith(f"{name}/syllabus.json: can't read") for p in subj.problems):
        raise PipelineError(f"{name}: no readable syllabus.json under {root}")
    return subj


# ---- todo --------------------------------------------------------------------------------------------------

def _missing(subj, atom) -> list[str]:
    missing = []
    if atom.id not in subj.cards:
        missing.append("card")
    rank = LEVEL_RANK[atom.level]
    lesson = [it for it in subj.items.values() if not it.exam_only and atom.id in it.atoms
              and all(LEVEL_RANK[subj.atoms[a].level] <= rank for a in it.atoms)]
    if len(lesson) < MIN_LESSON_ITEMS:
        missing.append(f"{MIN_LESSON_ITEMS - len(lesson)} more lesson items")
    elif subj.exam_format.kinds and not any(it.kind in subj.exam_format.kinds for it in lesson):
        missing.append(f"a lesson item of an exam kind ({', '.join(subj.exam_format.kinds)})")
    if subj.name == "kimia" and atom.kind == "skill" and not any(
            it.kind == "calc" and atom.id in it.atoms and it.template.get("steps") for it in subj.items.values()):
        missing.append("a calc item with worked steps")
    return missing


def todo(name: str, root: Path = OSN_DIR) -> list[dict]:
    """Topics (syllabus order) lacking material or `ok` reviews: {"topic", "title", "write": [atoms with what
    they lack], "unreviewed": [ids], "fix": [{"id", "problem"}]}. Finished topics are left out."""
    subj = _subject(name, root)
    out = []
    for tid, topic in subj.topics.items():
        write = []
        for aid in topic.atoms:
            atom = subj.atoms[aid]
            missing = _missing(subj, atom)
            if missing:
                write.append({"id": aid, "title": atom.title, "level": atom.level, "kind": atom.kind,
                              "weight": atom.weight, "prereqs": atom.prereqs, "missing": missing})
        verdicts = read_reviews(name, tid, root)
        unreviewed, fix = [], []
        for rid in topic_ids(subj, tid):
            entries = verdicts.get(rid)
            if not entries:
                unreviewed.append(rid)
                continue
            bad = next((r for r in entries if r.get("verdict") != "ok"), None)
            if bad is not None:
                fix.append({"id": rid, "problem": bad.get("problem") if isinstance(bad.get("problem"), str) else ""})
        if write or unreviewed or fix:
            out.append({"topic": tid, "title": topic.title, "write": write, "unreviewed": unreviewed, "fix": fix})
    return out


# ---- merge -------------------------------------------------------------------------------------------------

def _check_item(item, topic_atoms: set[str], where: str) -> None:
    if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
        raise PipelineError(f"{where}: an item without an id")
    atoms = item.get("atoms")
    if not isinstance(atoms, list) or not atoms or not all(isinstance(a, str) for a in atoms):
        raise PipelineError(f"{where}: item {item['id']} needs a list of atoms")
    if atoms[0] not in topic_atoms:
        raise PipelineError(f"{where}: item {item['id']}: its first atom {atoms[0]} is not an atom of this topic")
    if not item["id"].startswith(atoms[0] + "."):
        raise PipelineError(f"{where}: item {item['id']}: id must be <first atom id>.NN ({atoms[0]}.NN)")


def _upsert(existing: list, new: list, key: str) -> tuple[list, list[str]]:
    """existing with `new` merged in by `key` (replaced in place, else appended); ids whose content changed."""
    out = [dict(e) if isinstance(e, dict) else e for e in existing]
    where = {e.get(key): n for n, e in enumerate(out) if isinstance(e, dict)}
    changed = []
    for entry in new:
        k = entry[key]
        if k in where:
            if out[where[k]] != entry:
                out[where[k]] = entry
                changed.append(k)
        else:
            where[k] = len(out)
            out.append(entry)
            changed.append(k)
    return out, changed


def _drop_reviews(base: Path, tid: str, ids: list[str]) -> None:
    path = base / "review" / f"{tid}.json"
    data = _read_json(path)
    if not ids or not isinstance(data, dict) or not isinstance(data.get("reviews"), list):
        return
    kept = [r for r in data["reviews"] if not (isinstance(r, dict) and r.get("id") in ids)]
    if len(kept) != len(data["reviews"]):
        _write_json(path, {**data, "reviews": kept})


def _record_versions(name: str, root: Path, versions_path: Path, today: date) -> list[tuple[str, str]]:
    """New and changed questions of this subject into item_versions.json (nothing else in it is touched)."""
    current = versions.osn_items(Path(root), [name])
    recorded = versions.load_versions(versions_path)
    changes, _ = versions.compare(recorded, current)
    changes = [(i, what) for i, what in changes if i in current]
    if changes:
        versions.save_versions(versions.update(recorded, current, changes, today), versions_path)
    return changes


def _plan_topic(subj, tid: str, cards: list, items: list, base: Path, where: str):
    """Checks and merges one topic's cards and items in memory: (cards file data, items file data, changed ids)."""
    if tid not in subj.topics:
        raise PipelineError(f"{subj.name}: there is no topic {tid} in syllabus.json")
    topic_atoms = set(subj.topics[tid].atoms)
    for card in cards:
        if not isinstance(card, dict) or card.get("atom") not in topic_atoms:
            atom = card.get("atom") if isinstance(card, dict) else card
            raise PipelineError(f"{where}: card for {atom!r}, which is not an atom of topic {tid}")
    for item in items:
        _check_item(item, topic_atoms, where)
    for key, entries in (("atom", cards), ("id", items)):
        ids = [e[key] for e in entries]
        twice = sorted({i for i in ids if ids.count(i) > 1})
        if twice:
            raise PipelineError(f"{where}: {', '.join(twice)} more than once")
    new_cards, changed_cards = _upsert(_entries(base / "cards" / f"{tid}.json", "cards"), cards, "atom")
    new_items, changed_items = _upsert(_entries(base / "items" / f"{tid}.json", "items"), items, "id")
    return new_cards, new_items, changed_cards, changed_items


def _write_topic(base: Path, tid: str, cards: list, items: list, changed_cards: list, changed_items: list):
    if changed_cards:
        _write_json(base / "cards" / f"{tid}.json", {"cards": cards})
    if changed_items:
        _write_json(base / "items" / f"{tid}.json", {"items": items})
    _drop_reviews(base, tid, changed_cards + changed_items)


def merge(name: str, tid: str, data, root: Path = OSN_DIR, versions_path: Path = versions.VERSIONS_FILE,
          today: date | None = None) -> dict:
    """Merge a writer's reply {"cards": [...], "items": [...]} into topic `tid`. Returns {"cards": changed atom
    ids, "items": changed item ids, "versions": [(id, what)], "problems": loader problems in this topic}.
    PipelineError (nothing written) when an entry doesn't belong to the topic."""
    root, today = Path(root), today or date.today()
    if not isinstance(data, dict):
        raise PipelineError("the reply must be an object with \"cards\" and/or \"items\"")
    cards, items = data.get("cards", []), data.get("items", [])
    if not isinstance(cards, list) or not isinstance(items, list):
        raise PipelineError("\"cards\" and \"items\" must be lists")
    subj = _subject(name, root)
    base = root / name
    new_cards, new_items, changed_cards, changed_items = _plan_topic(subj, tid, cards, items, base, f"{name}/{tid}")
    _write_topic(base, tid, new_cards, new_items, changed_cards, changed_items)
    changes = _record_versions(name, root, versions_path, today)
    return {"cards": changed_cards, "items": changed_items, "versions": changes,
            "problems": _topic_problems(name, tid, root)}


def merge_exam(name: str, data, root: Path = OSN_DIR, versions_path: Path = versions.VERSIONS_FILE,
               today: date | None = None) -> dict:
    """A practice exam {"id": "k_NN", "title", "items": [full exam_only items]}: each item goes to its topic's
    items file (the topic of its first atom), and exams/<id>.json lists the item ids in order."""
    root, today = Path(root), today or date.today()
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise PipelineError("the exam must be an object with \"id\", \"title\" and a list \"items\"")
    eid, title = data.get("id"), data.get("title")
    if not isinstance(eid, str) or not eid.startswith("k_") or "/" in eid or not isinstance(title, str):
        raise PipelineError("the exam needs an id like \"k_04\" and a title")
    subj = _subject(name, root)
    base = root / name
    by_topic: dict[str, list] = {}
    for item in data["items"]:
        _check_item(item, set(subj.atoms), f"{name}/exams/{eid}")
        if item.get("exam_only") is not True:
            raise PipelineError(f"{name}/exams/{eid}: item {item['id']} must have \"exam_only\": true")
        by_topic.setdefault(subj.atoms[item["atoms"][0]].topic, []).append(item)
    plans = {tid: _plan_topic(subj, tid, [], items, base, f"{name}/exams/{eid}") for tid, items in by_topic.items()}
    changed = []
    for tid, (cards, items, changed_cards, changed_items) in plans.items():
        _write_topic(base, tid, cards, items, changed_cards, changed_items)
        changed += changed_items
    exam = {"id": eid, "title": title, "items": [it["id"] for it in data["items"]]}
    path = base / "exams" / f"{eid}.json"
    if _read_json(path) != exam:
        _write_json(path, exam)
    changes = _record_versions(name, root, versions_path, today)
    problems = [p for tid in by_topic for p in _topic_problems(name, tid, root)]
    return {"items": changed, "versions": changes, "problems": problems}


def _topic_problems(name: str, tid: str, root: Path) -> list[str]:
    subj = load_subject(name, root)
    return [p for p in subj.problems if p.startswith((f"{name}/cards/{tid}.json", f"{name}/items/{tid}.json"))]


# ---- review ------------------------------------------------------------------------------------------------

def review(name: str, tid: str, data, root: Path = OSN_DIR, model: str = "checker",
           today: date | None = None) -> dict:
    """Record the checker's verdicts [{"id", "verdict": "ok"|"fix", "problem"}] (or {"reviews": [...]}) in
    review/<topic>.json, with model and date. A new verdict replaces the earlier one for that id. Returns
    {"ok": n, "fix": n}. PipelineError (nothing written) for an id that is not a card or item of the topic, a
    verdict other than ok/fix, or a fix without a problem."""
    root, today = Path(root), today or date.today()
    verdicts = data.get("reviews") if isinstance(data, dict) else data
    if not isinstance(verdicts, list):
        raise PipelineError("the verdicts must be a list (or {\"reviews\": [...]})")
    subj = _subject(name, root)
    if tid not in subj.topics:
        raise PipelineError(f"{name}: there is no topic {tid} in syllabus.json")
    known = set(topic_ids(subj, tid))
    new: list[dict] = []
    for v in verdicts:
        if not isinstance(v, dict) or not isinstance(v.get("id"), str):
            raise PipelineError("every verdict needs an id")
        if v["id"] not in known:
            raise PipelineError(f"{v['id']} is not a card or item of topic {tid}")
        if v.get("verdict") not in VERDICTS:
            raise PipelineError(f"{v['id']}: verdict must be \"ok\" or \"fix\", not {v.get('verdict')!r}")
        problem = v.get("problem") if isinstance(v.get("problem"), str) else ""
        if v["verdict"] == "fix" and not problem.strip():
            raise PipelineError(f"{v['id']}: a fix needs the problem")
        new = [n for n in new if n["id"] != v["id"]]
        new.append({"id": v["id"], "verdict": v["verdict"], "problem": problem, "model": model,
                    "date": today.isoformat()})
    path = root / name / "review" / f"{tid}.json"
    existing = [r for r in _entries(path, "reviews") if isinstance(r, dict)]
    ids = {n["id"] for n in new}
    kept, placed = [], set()
    for r in existing:  # a new verdict takes the place of the old one(s)
        if r.get("id") in ids:
            if r["id"] not in placed:
                kept.append(next(n for n in new if n["id"] == r["id"]))
                placed.add(r["id"])
        else:
            kept.append(r)
    kept += [n for n in new if n["id"] not in placed]
    _write_json(path, {"reviews": kept})
    return {v: sum(1 for n in new if n["verdict"] == v) for v in VERDICTS}


# ---- eval --------------------------------------------------------------------------------------------------

def eval_template(spec: dict, seed: int = 0, given: dict | None = None) -> dict:
    """A calc template (or a whole calc item, then its stem is filled too) worked out: {"values", "answer",
    "answer_id" (as the kid sees it), "steps": [{"text", "value"}], "unit", "stem"?}. given: values to use instead
    of drawing (the checker recomputes with its own numbers). ValueError when the template can't be worked out."""
    template = spec.get("template", spec) if isinstance(spec, dict) else spec
    if not isinstance(template, dict) or not isinstance(template.get("vars"), dict):
        raise ValueError("needs a template with vars (or an item with a template)")
    worked = instantiate(template, random.Random(seed))
    values = {**worked["values"], **(given or {})}
    unknown = sorted(set(given or {}) - set(template["vars"]))
    if unknown:
        raise ValueError(f"{', '.join(unknown)} is not a template variable")
    answer = evaluate(template["answer"], values)
    steps = [{"text": fill(s["text"], template, values), "value": evaluate(s.get("expr"), values)}
             for s in template.get("steps", [])]
    out = {"values": values, "answer": answer, "answer_id": fmt_number(answer), "steps": steps,
           "unit": worked["unit"]}
    if isinstance(spec.get("stem"), str):
        out["stem"] = fill(spec["stem"], template, values)
    return out


# ---- status ------------------------------------------------------------------------------------------------

def status(names=SUBJECTS, root: Path = OSN_DIR) -> list[str]:
    """Per subject: released flag, topics with material, topics with all-ok reviews; then checklist 10 (map),
    11 (minimum material, practice exams) and 12 (fact check)."""
    root = Path(root)
    lines = []
    for name in names:
        if not (root / name / "syllabus.json").exists():
            lines.append(f"{name}: no syllabus.json yet")
            continue
        try:
            subj = _subject(name, root)
        except PipelineError as exc:
            lines.append(f"{name}: {exc}")
            continue
        n_topics = len(subj.topics)
        written = [t for t in subj.topics if has_material(subj, t)]
        ok_topics = ok = fix = unreviewed = 0
        for tid in written:
            verdicts = read_reviews(name, tid, root)
            all_ok = True
            for rid in topic_ids(subj, tid):
                entries = verdicts.get(rid)
                if not entries:
                    unreviewed += 1
                    all_ok = False
                elif all(r.get("verdict") == "ok" for r in entries):
                    ok += 1
                else:
                    fix += 1
                    all_ok = False
            ok_topics += all_ok
        k = sum(1 for a in subj.atoms.values() if a.level == "K")
        complete = sum(1 for a in subj.atoms.values() if not _missing(subj, a))
        source = subj.exam_format.source or "MISSING"
        lines += [
            f"{name}: released: {'yes' if subj.released else 'no'} · topics with material {len(written)}/{n_topics}"
            f" · topics all ok {ok_topics}/{n_topics}",
            f"  10 map: {n_topics} topics, {len(subj.atoms)} atoms ({k} K, {len(subj.atoms) - k} P); "
            f"exam format source: {source}",
            f"  11 material: {complete}/{len(subj.atoms)} atoms with card and lesson items; "
            f"practice exams {len(subj.exams)} (aim {MIN_EXAMS})",
            f"  12 fact check: {ok} ok, {fix} fix, {unreviewed} not reviewed (cards and items)",
        ]
        if subj.problems:
            lines.append(f"  loader problems: {len(subj.problems)} (run tools/validate_osn.py {name})")
    return lines


# ---- command line ------------------------------------------------------------------------------------------

def _load_arg(text: str):
    """JSON given inline (starts with { or [) or a file path."""
    if text.lstrip().startswith(("{", "[")):
        return json.loads(text)
    data = _read_json(Path(text))
    if data is None:
        raise PipelineError(f"{text}: no such file")
    return data


def main(argv: list[str] | None = None, root: Path = OSN_DIR, versions_path: Path = versions.VERSIONS_FILE) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("todo")
    p.add_argument("subject")
    p = sub.add_parser("merge")
    p.add_argument("subject")
    p.add_argument("topic")
    p.add_argument("file")
    p = sub.add_parser("merge-exam")
    p.add_argument("subject")
    p.add_argument("file")
    p = sub.add_parser("review")
    p.add_argument("subject")
    p.add_argument("topic")
    p.add_argument("file")
    p.add_argument("--model", default="checker")
    p = sub.add_parser("eval")
    p.add_argument("template")
    p.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    p.add_argument("--seed", type=int, default=0)
    p = sub.add_parser("status")
    p.add_argument("subject", nargs="?")
    args = parser.parse_args(argv)
    try:
        if args.command == "todo":
            print(json.dumps(todo(args.subject, root), ensure_ascii=False, indent=1))
        elif args.command in ("merge", "merge-exam"):
            data = _load_arg(args.file)
            if args.command == "merge":
                done = merge(args.subject, args.topic, data, root, versions_path)
                print(f"{args.subject}/{args.topic}: {len(done['cards'])} cards and {len(done['items'])} items "
                      f"new or changed; {len(done['versions'])} version records")
            else:
                done = merge_exam(args.subject, data, root, versions_path)
                print(f"{args.subject}/exams/{data['id']}.json: {len(done['items'])} items new or changed; "
                      f"{len(done['versions'])} version records")
            for problem in done["problems"]:
                print(f"  problem: {problem}")
            return 1 if done["problems"] else 0
        elif args.command == "review":
            counts = review(args.subject, args.topic, _load_arg(args.file), root, args.model)
            print(f"{args.subject}/{args.topic}: {counts['ok']} ok, {counts['fix']} fix")
        elif args.command == "eval":
            given = {}
            for pair in args.set:
                key, _, value = pair.partition("=")
                given[key.strip()] = float(value.replace(",", "."))
            print(json.dumps(eval_template(_load_arg(args.template), args.seed, given), ensure_ascii=False))
        elif args.command == "status":
            for line in status([args.subject] if args.subject else SUBJECTS, root):
                print(line)
    except (PipelineError, ValueError) as exc:
        print(f"error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
