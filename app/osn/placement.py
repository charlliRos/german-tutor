"""OSN placement (spec 5.5): a short check per topic so a strong kid doesn't start at the beginning.

Per topic, 2 questions from its highest-weight K atoms (one per atom first). Both right: that topic's K atoms not
started yet and with no wrong answer here are seeded at box 2, due spread over the next 14 days (checked once
within two weeks). The answers go to the attempt log with context "osn.placement" and move no boxes; the seeds
go in as one "seed" event (attempts.record_seed), so the log can rebuild them.

Break and continue: each finished topic is saved straight away in state["placement"][topic] ("strong" or
"done"); running placement again asks only the topics not finished yet. A topic stopped between its two
questions starts over next time. preview: works on a copy; nothing is saved or logged.
"""
from __future__ import annotations

import copy
from datetime import timedelta

from rich.markup import escape

from .. import attempts, srs, ui
from ..answers import WRONG
from . import ask, schedule
from .content import Item, Topic

QUESTIONS = 2
SEED_BOX = 2
SPREAD_DAYS = 14
CONTEXT = "osn.placement"


def _unstarted_k(ctx, topic: Topic, atoms: dict) -> list[str]:
    subj = ctx.subject
    return [a for a in topic.atoms if a in subj.atoms and subj.atoms[a].level == "K"
            and atoms.get(a, {}).get("box", 0) == 0]


def questions(ctx, topic: Topic) -> list[Item]:
    """Up to 2 lesson questions on the topic's K atoms, highest weight first: one per atom, then filled up. As in
    the lesson, only questions whose atoms are all at that atom's level or lower (no P atom in a K question)."""
    subj = ctx.subject
    order = {a: n for n, a in enumerate(topic.atoms)}
    k_atoms = sorted((a for a in topic.atoms if a in subj.atoms and subj.atoms[a].level == "K"),
                     key=lambda a: (-subj.atoms[a].weight, order[a]))
    by_atom = {a: sorted((it for it in subj.items.values()
                          if not it.exam_only and it.atoms and it.atoms[0] == a
                          and all(ask.level_rank(subj, b) <= ask.level_rank(subj, a) for b in it.atoms)),
                         key=lambda it: it.id)
               for a in k_atoms}
    chosen: list[Item] = []
    for first_pass in (True, False):
        for a in k_atoms:
            for it in by_atom[a]:
                if len(chosen) >= QUESTIONS:
                    return chosen
                if it not in chosen:
                    chosen.append(it)
                    if first_pass:
                        break
    return chosen


def _log(ctx, item: Item, result: ask.Result) -> None:
    if ctx.preview or not result.per_atom:
        return
    primary = result.per_atom.get(item.atoms[0]) if item.atoms else None
    attempts.record(
        ctx.profile, ctx.today, item=item.id,
        item_version=attempts.version(item.kind, item.stem, item.atoms, item.answer, item.template),
        competency=f"osn-{ctx.subject.name}", subcompetency=item.topic, context=CONTEXT,
        score=attempts.graded(primary or next(iter(result.per_atom.values()))), grader=schedule.GRADER,
        response=result.response, atoms=dict(result.per_atom))


def run(ctx) -> list[str]:
    """Placement for the topics not finished yet. Returns the atom ids seeded at box 2 in this run.
    QuitSession is re-raised; the topics finished before it are kept."""
    subj = ctx.subject
    st = schedule.state(ctx.profile, ctx.subject, preview=ctx.preview)
    done = st.setdefault("placement", {})
    todo = [t for t in subj.topics.values()
            if t.id not in done and _unstarted_k(ctx, t, st["atoms"]) and questions(ctx, t)]
    ui.console.print()
    ui.title("Placement", subj.title)
    if not todo:
        if not any(questions(ctx, t) for t in subj.topics.values()):  # nothing written and checked yet
            ui.console.print("Belum ada topik yang bisa dicek sekarang.")
        else:
            ui.console.print("Placement sudah selesai untuk semua topik yang tersedia. "
                             "Lanjutkan dengan pelajaran hari ini.")
        return []
    ui.console.print(f"Cek singkat: {QUESTIONS} soal per topik ({len(todo)} topik). Kalau dua-duanya benar, "
                     "materi dasar topik itu dianggap sudah kamu kuasai dan nanti dicek sekali dalam dua minggu.")
    ui.console.print("[hint]Boleh berhenti kapan saja (q): topik yang sudah selesai tidak diulang.[/]")
    ask.keys({"": "mulai"})

    seeded_all: list[str] = []
    for n, topic in enumerate(todo, 1):
        ui.console.print()
        ui.title(f"Topik {n} dari {len(todo)}: {topic.title}", "Placement")
        results = []
        for item in questions(ctx, topic):
            result = ask.ask_item(item, subj, ctx.rng, feedback=False, settings=ctx.settings)
            _log(ctx, item, result)
            results.append(result)
        strong = bool(results) and all(r.right for r in results)
        seeded: dict[str, dict] = {}
        if strong:
            wrong = {a for r in results for a, o in r.per_atom.items() if o == WRONG}
            for i, atom_id in enumerate(a for a in _unstarted_k(ctx, topic, st["atoms"]) if a not in wrong):
                due = ctx.today + timedelta(days=1 + i % SPREAD_DAYS)
                seeded[atom_id] = {**srs.new_state(), "box": SEED_BOX, "due": due.isoformat(),
                                   "seeded": ctx.today.isoformat()}
            st["atoms"].update(copy.deepcopy(seeded))
            if seeded and not ctx.preview:
                attempts.record_seed(ctx.profile, ctx.today, f"osn-{subj.name}", seeded)
        done[topic.id] = "strong" if strong else "done"
        if not ctx.preview:
            ctx.profile.save()
        seeded_all += list(seeded)
        if strong:
            ui.console.print(f"[good]Hebat! {len(seeded)} materi dasar {escape(topic.title)} sudah kamu kuasai.[/]")
        else:
            ui.console.print(f"[note]{escape(topic.title)}: kita mulai dari awal di pelajaran hari ini.[/]")
    ui.console.print()
    ui.console.print("[good]Placement selesai.[/]")
    return seeded_all
