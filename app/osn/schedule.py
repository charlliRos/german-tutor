"""OSN scheduler: which atoms open next, how many new ones a day, what is due, and recording an answer.

The boxes are the German course's Leitner ladder (app/srs.py); answers go to the same attempt log
(app/attempts.py) under competency and store "osn-<subject>". attempts.rebuild only replays the German
stores (attempts.STORES), so OSN lines never touch the German boxes.
"""
from __future__ import annotations

import copy
from datetime import date, timedelta
from math import ceil

from .. import attempts, srs
from ..answers import ALMOST, CORRECT
from .content import Item, Subject

GRADER = "gtutor.osn/1"
MIN_NEW, MAX_NEW, DEFAULT_NEW = 4, 12, 8
FINAL_DAYS = 30       # the last days before OSN-K are for practice exams and weak spots, not new atoms
CATCH_UP_DAYS = 2     # more than this many days of reviews overdue: no new atoms
LOW_RATE, HIGH_RATE = 0.7, 0.92
MIN_RECENT = 20       # adapt only changes the cap with at least this many recent answers
CREDIT_DAYS = 3       # implicit credit reaches prereqs due within this many days


def state(profile, subject, preview: bool = False) -> dict:
    """profile.data["osn"][subject] (a Subject or its name), created with its keys if missing. preview (teacher
    preview): a deep copy with the same keys instead; profile.data is not touched."""
    name = subject.name if isinstance(subject, Subject) else subject
    if preview:
        st = copy.deepcopy(profile.data.get("osn", {}).get(name, {}))
    else:
        st = profile.data.setdefault("osn", {}).setdefault(name, {})
    for key, default in (("atoms", {}), ("exam_date", None), ("days", {}), ("exams", [])):
        st.setdefault(key, default)
    return st


def _box(atoms: dict, atom_id: str) -> int:
    return atoms.get(atom_id, {}).get("box", 0)


def open_atoms(subj: Subject, atoms: dict) -> list[str]:
    """Atoms that can start now: written (a card or a lesson item: topics go live one by one), not started,
    every prereq at box >= 2, and no P atom while any written K atom is still not started. In syllabus order, so
    a new student works through one topic after another (weight is not used: it made day one jump across topics)."""
    written = set(subj.cards) | {a for it in subj.items.values() if not it.exam_only for a in it.atoms}
    k_waiting = any(a.level == "K" and _box(atoms, a.id) == 0 and a.id in written for a in subj.atoms.values())
    order = {atom_id: n for n, atom_id in enumerate(subj.atoms)}
    ready = [a for a in subj.atoms.values()
             if _box(atoms, a.id) == 0 and a.id in written
             and not (a.level == "P" and k_waiting)
             and all(_box(atoms, p) >= 2 for p in a.prereqs)]
    ready.sort(key=lambda a: (a.level != "K", order[a.id]))
    return [a.id for a in ready]


def new_cap(k_left: int, exam_date: date | None, today: date) -> int:
    """New atoms a day: ceil(K atoms not started / (days to exam - 30)), kept within 4-12; 8 with no exam
    date; 12 once the exam is 30 days away or past."""
    if exam_date is None:
        return DEFAULT_NEW
    days = (exam_date - today).days - FINAL_DAYS
    if days <= 0:
        return MAX_NEW
    return max(MIN_NEW, min(MAX_NEW, ceil(k_left / days)))


def adapt(cap: int, recent: list[str], overdue: int) -> int:
    """GTutor-style adjustment of today's cap. overdue is in days of reviews: more than 2 → none (catching
    up). recent: recent review outcomes; with at least 20 of them (as German new_words_today: fewer make
    the rate noisy), right rate (almost = half) below 70 % → 2 fewer, above 92 % → 1 more, kept within 4-12.
    Fewer than 20: unchanged."""
    if overdue > CATCH_UP_DAYS:
        return 0
    if len(recent) >= MIN_RECENT:
        rate = (sum(o == CORRECT for o in recent) + 0.5 * sum(o == ALMOST for o in recent)) / len(recent)
        if rate < LOW_RATE:
            cap -= 2
        elif rate > HIGH_RATE:
            cap += 1
    return max(MIN_NEW, min(MAX_NEW, cap))


def due_atoms(atoms: dict, today: date, rng) -> list[str]:
    """Started atoms due today or before, most overdue first; atoms due the same day are shuffled so topics
    interleave."""
    t = today.isoformat()
    by_day: dict[str, list[str]] = {}
    for atom_id in sorted(atoms):
        s = atoms[atom_id]
        if s.get("box", 0) >= 1 and s.get("due") and s["due"] <= t:
            by_day.setdefault(s["due"], []).append(atom_id)
    due: list[str] = []
    for day in sorted(by_day):
        group = by_day[day]
        rng.shuffle(group)
        due += group
    return due


def record(profile, subj: Subject, item: Item, atom_outcomes: dict[str, str], today: date,
           context: str, response: str, practice: bool = False, all_atoms: dict[str, str] | None = None) -> dict:
    """Apply each atom's outcome to its box, log one attempt line, and give implicit credit: a prereq of an
    atom answered right that is due within 3 days, or already overdue (using it correctly counts as a
    review), gets the due date a right answer would give (box kept). practice=True (an atom already graded
    today): srs.apply_practice instead (a miss drops the box, a hit doesn't lift it) and no implicit credit.
    all_atoms (the practice exam): every atom outcome of the question, logged as "all_atoms" next to "atoms"
    (the outcomes that moved boxes). Empty atom_outcomes: ValueError, nothing changed or logged."""
    if not atom_outcomes:
        raise ValueError("record needs at least one atom outcome")
    atoms = state(profile, subj)["atoms"]
    apply = srs.apply_practice if practice else srs.apply_result
    for atom_id, outcome in atom_outcomes.items():
        apply(atoms.setdefault(atom_id, srs.new_state()), outcome, today)
    horizon = (today + timedelta(days=CREDIT_DAYS)).isoformat()
    for atom_id, outcome in atom_outcomes.items():
        if practice or outcome != CORRECT or atom_id not in subj.atoms:
            continue
        for prereq in subj.atoms[atom_id].prereqs:
            s = atoms.get(prereq)
            if prereq in atom_outcomes or not s or s.get("box", 0) < 1 or not s.get("due") or s["due"] > horizon:
                continue
            trial = copy.deepcopy(s)
            srs.apply_result(trial, CORRECT, today)
            s["due"] = trial["due"]
    primary = atom_outcomes.get(item.atoms[0]) if item.atoms else None
    counted = primary or next(iter(atom_outcomes.values()))
    return attempts.record(
        profile, today, item=item.id,
        item_version=attempts.version(item.kind, item.stem, item.atoms, item.answer, item.template),
        competency=f"osn-{subj.name}", subcompetency=item.topic, context=context,
        score=attempts.graded(counted), grader=GRADER, schedule="practice" if practice else "result", store=f"osn-{subj.name}",
        counted=counted, response=response, atoms=dict(atom_outcomes),
        all_atoms=dict(all_atoms) if all_atoms else None)
