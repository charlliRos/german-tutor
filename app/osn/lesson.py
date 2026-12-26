"""Today's OSN lesson (spec 5.4): reviews of due atoms, new atoms (card, worked example and faded step for
skills, two solo checks), an exam-format set from atoms already started (weakest first), then the misses again
until right (a different question on the same atom first). All text the kid sees is Indonesian.

Break and continue: today's progress lives in state["days"][today] (the atoms introduced today and how far
each got, the atoms reviewed, the exam-format set's atoms, the open misses, the parts finished). Starting the
lesson again the same day carries on from there: no second batch of new atoms, no part done twice. The
profile is saved after every answer; q (QuitSession) saves and stops.

preview (teacher preview): the lesson runs on a copy of the state; nothing is saved, logged or uploaded.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from rich.markup import escape

from .. import attempts, srs, telemetry, ui
from ..answers import WRONG
from . import ask, milestones, schedule
from .content import Item, Subject

PART_SHARE = 0.25   # of the day's minutes: reviews get this much, the exam-format set as much again
CHECKS = 2          # solo questions per new atom, after the card (and worked example and faded step)
MAX_TRIES = 5       # a missed atom comes back at most this often in one lesson (no endless loop)
RECENT = 50         # recent OSN answers adapt() looks at
PARTS = ("review", "new", "exam", "misses")
KEEP_DAYS = 60      # state["days"] entries older than this are dropped when a lesson starts
IDLE_CAP = 300      # seconds: a longer wait at one question is time away (calculations can be slow)
MIN_EXAM = 5        # exam-format questions a lesson has even when its minutes are used
OSN_SECONDS = 60    # seconds per OSN question (with its feedback) until the attempt log knows this kid's pace


@dataclass
class OsnContext:
    settings: dict
    subject: Subject
    profile: object
    rng: object
    today: date
    preview: bool = False
    clock: Callable[[], date] | None = None  # the day a finished lesson counts for in the streak (None: today)


def _blank_day() -> dict:
    return {"cap": None, "reviewed": [], "new": [], "taught": [], "checks": {}, "exam": [], "misses": [],
            "graded": [], "check_items": {}, "finished": [], "answered": 0, "right": 0, "seconds": 0}


class _Lesson:
    def __init__(self, ctx: OsnContext):
        self.ctx, self.subj = ctx, ctx.subject
        self.st = schedule.state(ctx.profile, self.subj, preview=ctx.preview)
        self.atoms = self.st["atoms"]
        oldest = (ctx.today - timedelta(days=KEEP_DAYS)).isoformat()
        for day in [d for d in self.st["days"] if d < oldest]:
            del self.st["days"][day]
        self.day = self.st["days"].setdefault(ctx.today.isoformat(), {})
        for key, value in _blank_day().items():
            self.day.setdefault(key, value)
        minutes = srs.session_minutes(ctx.settings, ctx.profile.data, ctx.today)
        pace = attempts.seconds_per_item(ctx.profile, context_prefix="osn.", default=OSN_SECONDS)
        self.per_part = max(1, int(minutes * 60 * PART_SHARE / pace))
        self.goal = minutes * 60
        self.answered = self.right = 0
        self.started_at = time.monotonic()

    # ---- helpers ---------------------------------------------------------------------------------------

    def box(self, atom_id: str) -> int:
        return self.atoms.get(atom_id, {}).get("box", 0)

    def known(self, atom_id: str) -> bool:
        """Started, or being introduced today: an answer on it may be scheduled."""
        return self.box(atom_id) >= 1 or atom_id in self.day["new"]

    def save(self) -> None:
        if not self.ctx.preview:
            self.ctx.profile.save()

    def rounds(self) -> int:
        """1 for the day's lesson; one more for each second (third...) lesson started after it was finished."""
        return self.day.get("round", 1)

    def start_bonus(self) -> None:
        """Today's lesson is finished and the kid wants more: another round with a new batch of atoms and other
        reviews and exam questions. Nothing answered earlier today comes back (reviewed, new and exam atoms stay
        excluded); streak and schedule are unchanged."""
        self.day["round"] = self.rounds() + 1
        self.day.setdefault("cap0", self.day["cap"] or 0)
        self.day["cap"] = len(self.day["new"]) + self.day["cap0"]
        self.day["finished"] = []
        self.day["seconds"] = 0
        self.save()

    def plan_cap(self) -> int:
        """Today's new-atom cap, worked out once a day (a second start the same day keeps it)."""
        if self.day["cap"] is None:
            k_left = sum(1 for a in self.subj.atoms.values() if a.level == "K" and self.box(a.id) == 0)
            try:
                exam_date = date.fromisoformat(self.st["exam_date"]) if self.st.get("exam_date") else None
            except (TypeError, ValueError):
                exam_date = None
            today = self.ctx.today.isoformat()
            overdue = sum(1 for s in self.atoms.values() if s.get("box", 0) >= 1 and s.get("due") and s["due"] < today)
            recent = [e.get("counted") for e in attempts.tail(self.ctx.profile)
                      if e.get("type") == "attempt" and e.get("competency") == f"osn-{self.subj.name}"
                      and e.get("counted") and e.get("schedule") != "practice"][-RECENT:]
            cap = schedule.new_cap(k_left, exam_date, self.ctx.today)
            self.day["cap"] = schedule.adapt(cap, recent, overdue / self.per_part)
        return self.day["cap"]

    def item_for(self, atom_id: str, avoid: set[str], kinds=None) -> Item | None:
        """A lesson question on this atom. Only items whose atoms are all at this atom's level or lower; best
        those whose atoms are all started, introduced today or open, with this atom first, not asked yet."""
        top = ask.level_rank(self.subj, atom_id)
        candidates = sorted((it for it in self.subj.items.values()
                             if not it.exam_only and atom_id in it.atoms
                             and all(ask.level_rank(self.subj, a) <= top for a in it.atoms)
                             and (kinds is None or it.kind in kinds)), key=lambda it: it.id)
        if not candidates:
            return None
        ready = set(schedule.open_atoms(self.subj, self.atoms))

        def rank(it: Item):
            return (not all(self.known(a) or a in ready for a in it.atoms), it.atoms[0] != atom_id, it.id in avoid)
        best = min(rank(it) for it in candidates)
        return self.ctx.rng.choice([it for it in candidates if rank(it) == best])

    def twin(self, item: Item, atom_id: str, used: set[str]) -> Item:
        """A different question on the missed atom whose atoms are all known; else the same question again."""
        skip = set(used)
        while (other := ask.twin(item, self.subj, skip)) is not None:
            if atom_id in other.atoms and all(self.known(a) for a in other.atoms):
                return other
            skip.add(other.id)
        return item

    def ask(self, item: Item, context: str, atom_id: str | None = None, faded: int = 0, record: bool = True,
            done=None) -> ask.Result:
        """Ask one question about atom_id. The answer is handled as soon as it is in, before the feedback (so a
        q on the feedback screen keeps it): scheduled, `done(result)` updates today's progress, profile saved."""
        handled = []

        def on_result(result: ask.Result) -> None:
            if handled:
                return
            handled.append(result)
            self.day["seconds"] += round(min(time.monotonic() - began, IDLE_CAP))
            self.answered += 1
            self.right += bool(result.right)
            self.day["answered"] += 1
            self.day["right"] += bool(result.right)
            if record:
                self.schedule(item, result, context, atom_id)
            else:
                self.log_only(item, result, context)
            if done:
                done(result)
            self.save()

        began = time.monotonic()
        result = ask.ask_item(item, self.subj, self.ctx.rng, faded=faded, settings=self.ctx.settings,
                              on_result=on_result)
        on_result(result)  # in case ask_item returned without calling it
        return result

    def schedule(self, item: Item, result: ask.Result, context: str, atom_id: str | None) -> None:
        """Only atoms started or introduced today are scheduled (others stay unstarted). The first graded
        answer on an atom today moves its box (srs.apply_result); later ones that day are practice
        (srs.apply_practice: a miss drops it, a hit doesn't lift it), so boxes don't climb within one day."""
        graded = self.day["graded"]
        practice = atom_id in graded if atom_id else all(a in graded for a in result.per_atom)
        outcomes = {a: o for a, o in result.per_atom.items()
                    if self.known(a) and (practice or a == atom_id or a not in graded)}
        if not outcomes:  # a broken calc template (or only atoms not started): nothing to schedule
            return
        if self.ctx.preview:
            apply = srs.apply_practice if practice else srs.apply_result
            for a, outcome in outcomes.items():
                apply(self.atoms.setdefault(a, srs.new_state()), outcome, self.ctx.today)
        else:
            schedule.record(self.ctx.profile, self.subj, item, outcomes, self.ctx.today, context, result.response,
                            practice=practice)
        graded.extend(a for a in outcomes if a not in graded)

    def log_only(self, item: Item, result: ask.Result, context: str) -> None:
        """An answer given with help (the faded step): in the attempt log, but no effect on the boxes."""
        if self.ctx.preview or not result.per_atom:
            return
        primary = result.per_atom.get(item.atoms[0]) if item.atoms else None
        outcome = primary or next(iter(result.per_atom.values()))
        attempts.record(
            self.ctx.profile, self.ctx.today, item=item.id,
            item_version=attempts.version(item.kind, item.stem, item.atoms, item.answer, item.template),
            competency=f"osn-{self.subj.name}", subcompetency=item.topic, context=context,
            score=attempts.graded(outcome), grader=schedule.GRADER, response=result.response,
            atoms=dict(result.per_atom))

    def missed(self, result: ask.Result, item: Item, atom_id: str) -> None:
        if result.per_atom.get(atom_id) == WRONG:
            self.day["misses"].append({"atom": atom_id, "item": item.id, "used": [item.id], "tries": 0})

    def finish(self, part: str) -> None:
        self.day["finished"].append(part)
        self.save()

    # ---- parts -----------------------------------------------------------------------------------------

    def reviews(self) -> None:
        """Due atoms, most overdue first, one question each, as many as fit the review share of the day. With no
        new atoms today (catching up, or none left), their time goes to reviews too."""
        skipped: set[str] = set()
        share = 1 if self.day["cap"] else 2
        while len(self.day["reviewed"]) < self.per_part * self.rounds() * share:
            due = [a for a in schedule.due_atoms(self.atoms, self.ctx.today, self.ctx.rng)
                   if a in self.subj.atoms and a not in self.day["reviewed"] and a not in skipped]
            if not due:
                break
            atom_id = due[0]
            item = self.item_for(atom_id, set())
            if item is None:
                skipped.add(atom_id)
                continue
            def done(result, atom_id=atom_id, item=item):
                self.day["reviewed"].append(atom_id)
                self.missed(result, item, atom_id)
            self.ask(item, "osn.review", atom_id, done=done)

    def new_atoms(self) -> None:
        """Atoms introduced earlier today finish their steps first; then new ones while the cap allows."""
        cap = self.day["cap"]
        while True:
            pending = [a for a in self.day["new"] if self.day["checks"].get(a, 0) < CHECKS]
            if not pending:
                if len(self.day["new"]) >= cap:
                    return
                opened = [a for a in schedule.open_atoms(self.subj, self.atoms) if a not in self.day["new"]]
                if not opened:
                    return
                self.day["new"].append(opened[0])
                self.day["checks"][opened[0]] = 0
                self.save()
                continue
            atom_id = pending[0]
            if atom_id not in self.day["taught"]:
                self.teach(atom_id)
                self.mark_taught(atom_id)
            used = self.day["check_items"].setdefault(atom_id, [])  # kept over a break: check 2 isn't check 1
            while self.day["checks"][atom_id] < CHECKS:
                item = self.item_for(atom_id, set(used))
                if item is None:  # no lesson question on this atom: nothing to check
                    self.day["checks"][atom_id] = CHECKS
                    break

                def done(result, atom_id=atom_id, item=item, used=used):
                    self.day["checks"][atom_id] += 1
                    used.append(item.id)
                    self.missed(result, item, atom_id)
                self.ask(item, "osn.new", atom_id, done=done)

    def mark_taught(self, atom_id: str) -> None:
        if atom_id not in self.day["taught"]:
            self.day["taught"].append(atom_id)
            self.save()

    def teach(self, atom_id: str) -> None:
        """The study card; for a skill also a worked example, then the same template with the last step blank."""
        atom = self.subj.atoms[atom_id]
        ui.console.print()
        ui.console.print(f"[note]Materi baru:[/] [bold]{escape(atom.title)}[/]")
        card = self.subj.cards.get(atom_id)
        if card:
            began = time.monotonic()
            ask.show_card(card, self.ctx.settings)
            ask.keys({"": "lanjut"})
            self.day["seconds"] += round(min(time.monotonic() - began, IDLE_CAP))
        if atom.kind != "skill":
            return
        calc = self.item_for(atom_id, set(), kinds=("calc",))
        if calc is None or ask.worked_example(calc, self.ctx.rng) is None:
            return
        # taught once the faded answer is in: a q on its feedback screen goes on to the checks next time
        self.ask(calc, "osn.faded", atom_id, faded=1, record=False,
                 done=lambda result: self.day["taught"].append(atom_id))

    def exam_set(self) -> None:
        """Questions in the OSN-K formats on atoms started before today and not asked yet today, weakest first."""
        kinds = self.subj.exam_format.kinds or None
        asked_today = set(self.day["reviewed"]) | set(self.day["new"])
        while len(self.day["exam"]) < self.per_part * self.rounds():
            if self.day["seconds"] >= self.goal and len(self.day["exam"]) >= MIN_EXAM * self.rounds():
                return  # a long lesson already
            todo = [a for a, s in self.atoms.items()
                    if a in self.subj.atoms and s.get("box", 0) >= 1 and a not in asked_today and a not in self.day["exam"]]
            if not todo:
                return
            todo.sort(key=lambda a: (self.atoms[a]["box"], -self.atoms[a].get("wrong", 0), self.atoms[a].get("due") or "", a))
            atom_id = todo[0]
            item = self.item_for(atom_id, set(), kinds) or self.item_for(atom_id, set())
            if item is None:
                self.day["exam"].append(atom_id)
                self.save()
                continue
            def done(result, atom_id=atom_id, item=item):
                self.day["exam"].append(atom_id)  # only once answered: a quit before the answer asks it again
                self.missed(result, item, atom_id)
            self.ask(item, "osn.exam", atom_id, done=done)

    def misses(self) -> None:
        """Each missed atom again, with a different question, until right (at most MAX_TRIES times)."""
        if self.day["misses"]:
            ui.console.print()
            ui.console.print("[note]Sekali lagi: soal yang tadi belum benar.[/]")
        while self.day["misses"]:
            miss = self.day["misses"][0]
            last = self.subj.items.get(miss["item"])
            if last is None or miss["tries"] >= MAX_TRIES:
                self.day["misses"].pop(0)
                self.save()
                continue
            item = self.twin(last, miss["atom"], set(miss["used"]))

            def done(result, miss=miss, item=item):
                miss["tries"] += 1
                miss["item"] = item.id
                if item.id not in miss["used"]:
                    miss["used"].append(item.id)
                self.day["misses"].pop(0)
                outcome = result.per_atom.get(miss["atom"])
                if outcome is None or outcome == WRONG:  # a broken template counts as not yet right
                    self.day["misses"].append(miss)
            self.ask(item, "osn.miss", miss["atom"], done=done)

    def run(self) -> dict:
        steps = {"review": self.reviews, "new": self.new_atoms, "exam": self.exam_set, "misses": self.misses}
        self.plan_cap()  # before the reviews: overdue counts what was behind when the day began
        bonus = bool(self.day.get("done")) and all(part in self.day["finished"] for part in PARTS)
        if bonus:
            self.start_bonus()
        try:
            for part in PARTS:
                if part not in self.day["finished"]:
                    steps[part]()
                    self.finish(part)
                if part == "new":  # the main part: the day counts, as in the German and Chinese lessons
                    milestones.finish_lesson(self.st, self.lesson_day())
                    self.save()
        except ui.QuitSession:
            self.save()
            self.log(done=False)
            raise
        if not self.day.get("done"):
            self.day["done"] = True
            self.save()
            ui.console.print()
            ui.console.print("[good]Pelajaran hari ini selesai. Hebat![/]")
        elif bonus or self.answered:
            ui.console.print()
            ui.console.print("[good]Pelajaran tambahan selesai. Hebat![/]")
        self.log(done=True)
        self.celebrate()
        return self.summary()

    def lesson_day(self) -> date:
        return self.ctx.clock() if self.ctx.clock else self.ctx.today  # left open overnight: the finishing day

    def celebrate(self) -> None:
        """The lesson ran to the end: today counts for the streak; Fritz & Pip cheer for each milestone newly
        reached (one page). Preview: shown, nothing saved (self.st is a copy)."""
        day = self.lesson_day()
        milestones.finish_lesson(self.st, day)
        lines = milestones.reached(self.subj, self.st, day)
        self.save()
        if lines:
            ui.console.print()
            milestones.celebrate(ui.console, getattr(self.ctx.profile, "name", ""), lines, ui.console.width)

    def log(self, done: bool) -> None:
        if self.ctx.preview or not self.answered:
            return
        telemetry.log_event(self.ctx.profile, "osn_session", subject=self.subj.name, mode="lesson",
                            minutes=round((time.monotonic() - self.started_at) / 60, 1),
                            answered=self.answered, right=self.right, done=done)

    def summary(self) -> dict:
        return {"reviews": len(self.day["reviewed"]), "new": list(self.day["new"]), "exam": len(self.day["exam"]),
                "misses_left": len(self.day["misses"]), "answered": self.answered, "right": self.right,
                "done": bool(self.day.get("done"))}


def run_lesson(ctx: OsnContext) -> dict:
    """Today's lesson (or the rest of it). Returns counts: reviews, new (atom ids), exam, misses_left,
    answered and right (this run), done. QuitSession is re-raised after saving."""
    return _Lesson(ctx).run()
