"""The OSN practice exam (spec 5.3, 5.4): a full timed paper in the OSN-K format. No feedback until the end;
then the score (per topic) and a review list where [n] opens question n with its full explanation and card.
All text the kid sees is Indonesian.

Scoring comes from the subject's exam_format.scoring, never from here: "bs" maps the number of statements
right ("0".."4") to points; other kinds map "right" / "wrong" / "blank" to points ("?" = tidak tahu is blank).
A kind with no table scores 1 for right, 0 otherwise.

Time: exam_format.minutes, checked between questions (typing can't be interrupted). An answer typed after the
time ran out doesn't count; questions not answered when the time is up are wrong (bs: 0 statements right).

Break and continue: every answer and the time used so far are saved in state["exam_open"]. q stops; running
the same exam again carries on with the time that was left (the clock doesn't run while away). Starting a
different exam drops the open one unscored.

Afterwards: the result goes to state["exams"]; each answer goes to the attempt log; misses on atoms already
started are scheduled as WRONG (practice: a miss drops the box, nothing lifts it); right answers don't move
boxes. preview: works on a copy; nothing is saved, logged or scheduled.
"""
from __future__ import annotations

import math
import time

from rich.markup import escape

from .. import attempts, telemetry, ui
from ..answers import WRONG
from . import ask, milestones, schedule
from .answers import check_bs
from .content import Item

CONTEXT = "osn_exam"  # not "osn.": the lesson's pace (seconds per question) is measured on "osn." answers


def fmt_score(value: float) -> str:
    """A score the Indonesian way: 3,6 · 4 · -0,25."""
    return f"{round(value, 2):g}".replace(".", ",")


def _clock_text(seconds: float) -> str:
    seconds = max(0, math.ceil(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _items(ctx, exam: dict) -> list[Item]:
    return [ctx.subject.items[i] for i in exam.get("items", []) if i in ctx.subject.items]


def _continues(open_: dict | None, exam: dict, items: list[Item]) -> bool:
    """The open exam is this one and its saved answers still match its questions (content updates can
    change an exam)."""
    if not open_ or open_.get("id") != exam.get("id"):
        return False
    answers = open_.get("answers", [])
    return len(answers) <= len(items) and all(a.get("item") == it.id for a, it in zip(answers, items))


def _limit(ctx) -> float:
    return ctx.subject.exam_format.minutes * 60


# ---- scoring -----------------------------------------------------------------------------------------------

def _points(item: Item, saved: dict | None, scoring: dict) -> tuple[float, float]:
    """(points, most points possible) for one question; saved None = not answered when the time was up."""
    table = scoring.get(item.kind)
    if not isinstance(table, dict) or not table:
        return (1 if saved and saved["right"] else 0), 1
    if item.kind == "bs":
        marks = check_bs(saved["response"], [s.truth for s in item.statements]) if saved and saved["response"] else None
        return table.get(str(sum(marks) if marks else 0), 0), max(table.values())
    if saved is None:
        key = "wrong"
    elif saved["right"]:
        key = "right"
    else:
        key = "wrong" if saved["response"] else "blank"
    return table.get(key, 0), table.get("right", max(table.values()))


def score(ctx, items: list[Item], answers: list[dict]) -> tuple[float, float, dict]:
    """Total, maximum and per topic {topic: {"score", "max"}} for the answers given (missing = unanswered)."""
    scoring = ctx.subject.exam_format.scoring
    total = most = 0
    per_topic: dict[str, dict] = {}
    for n, item in enumerate(items):
        got, top = _points(item, answers[n] if n < len(answers) else None, scoring)
        total += got
        most += top
        topic = per_topic.setdefault(item.topic, {"score": 0, "max": 0})
        topic["score"] = round(topic["score"] + got, 2)
        topic["max"] = round(topic["max"] + top, 2)
    return round(total, 2), round(most, 2), per_topic


# ---- choosing ----------------------------------------------------------------------------------------------

def choose_exam(ctx) -> dict | None:
    """The practice-exam menu: the subject's exams, numbered; an exam stopped earlier is offered first
    ([l] lanjutkan, with the time left). Enter = back (None)."""
    subj = ctx.subject
    st = schedule.state(ctx.profile, ctx.subject, preview=ctx.preview)
    ui.console.print()
    ui.title("Latihan ujian", f"{subj.exam_format.questions} soal, {subj.exam_format.minutes} menit")
    if not subj.exams:
        ui.console.print("[hint]Belum ada latihan ujian untuk pelajaran ini.[/]")
        ask.keys({"": "kembali"})
        return None
    options: dict[str, str] = {}
    open_ = st.get("exam_open") or {}
    current = next((e for e in subj.exams if _continues(open_, e, _items(ctx, e))), None)
    if current is not None:
        left = math.ceil(max(0, _limit(ctx) - open_.get("seconds", 0)) / 60)
        ui.console.print(f"[key]\\[l][/] [bold]Lanjutkan: {escape(current.get('title', current['id']))}[/] "
                         f"[hint](sisa {left} menit)[/]")
        ui.console.print("[hint]Memilih ujian lain menghapus ujian yang belum selesai ini.[/]")
        options["l"] = "lanjutkan"
    done = {e.get("id") for e in st["exams"]}
    for n, e in enumerate(subj.exams, 1):
        mark = " [hint](sudah pernah)[/]" if e.get("id") in done else ""
        ui.console.print(f"[key]\\[{n}][/] {escape(e.get('title', e['id']))}{mark}")
        options[str(n)] = e.get("title", e["id"])
    options[""] = "kembali"
    choice = ask.keys(options, hint="[hint]Ketik nomor ujiannya" + (", l = lanjutkan" if current else "")
                      + ", Enter = kembali.[/]")
    if choice == "l":
        return current
    if choice:
        return subj.exams[int(choice) - 1]
    return None


# ---- the exam ----------------------------------------------------------------------------------------------

def _saved(result: ask.Result) -> dict:
    return {"item": result.item_id, "right": bool(result.right), "response": result.response,
            "per_atom": dict(result.per_atom), "drawn": result.drawn}


def _as_result(item: Item, saved: dict | None) -> ask.Result:
    if saved is None:  # not answered in time
        return ask.Result(item.id, False, False, {a: WRONG for a in item.atoms}, "")
    return ask.Result(item.id, saved["right"], saved["right"], dict(saved["per_atom"]), saved["response"],
                      saved.get("drawn"))


def run_exam(ctx, exam: dict, clock=time.monotonic) -> dict:
    """One practice exam (or the rest of the one stopped earlier). Returns id, score, max, per_topic,
    personal_best (the best score/max of all practice exams so far, not the first), answered, time_up and
    minutes_used. QuitSession is re-raised after saving the answers so far and the time used."""
    subj, fmt = ctx.subject, ctx.subject.exam_format
    st = schedule.state(ctx.profile, ctx.subject, preview=ctx.preview)
    items = _items(ctx, exam)
    limit = _limit(ctx)

    def save():
        if not ctx.preview:
            ctx.profile.save()

    open_ = st.get("exam_open")
    resumed = _continues(open_, exam, items)
    changed = bool(open_) and open_.get("id") == exam.get("id") and not resumed
    answers = list(open_.get("answers", [])) if resumed else []
    used = float(open_.get("seconds", 0)) if resumed else 0.0

    ui.console.print()
    ui.title(exam.get("title", exam.get("id", "")), "Latihan ujian")
    if changed:
        ui.console.print("[warn]Ujian ini sudah berubah sejak kamu berhenti (ada pembaruan soal), "
                         "jadi dimulai lagi dari awal.[/]")
    if resumed:
        ui.console.print(f"Lanjutkan dari soal {len(answers) + 1} dari {len(items)}. "
                         f"Sisa waktu [bold]{_clock_text(limit - used)}[/].")
    else:
        ui.console.print(f"{len(items)} soal, waktu [bold]{fmt.minutes} menit[/].")
    ui.console.print("[hint]Tidak ada pembahasan selama ujian: semua jawaban dibahas di akhir. "
                     "q = berhenti dulu (jawaban dan sisa waktu disimpan).[/]")
    ask.keys({"": "mulai"})

    if not resumed:
        open_ = {"id": exam.get("id"), "date": ctx.today.isoformat(), "answers": [], "seconds": 0}
        st["exam_open"] = open_  # replaces (drops) an exam stopped earlier
        save()
    started = clock()

    def elapsed() -> float:
        return used + clock() - started

    time_up = False
    try:
        for n in range(len(answers), len(items)):
            left = limit - elapsed()
            if left <= 0:
                time_up = True
                break
            ui.console.print()
            ui.title(f"Soal {n + 1} dari {len(items)} · sisa {_clock_text(left)}")
            result = ask.ask_item(items[n], subj, ctx.rng, feedback=False, settings=ctx.settings)
            if elapsed() > limit:
                time_up = True
                ui.console.print("[warn]Waktunya sudah habis sebelum jawaban ini, jadi jawaban ini tidak dihitung.[/]")
                break
            answers.append(_saved(result))
            open_["answers"] = answers
            open_["seconds"] = round(elapsed(), 1)
            save()
    except ui.QuitSession:
        open_["answers"] = answers
        open_["seconds"] = round(min(elapsed(), limit), 1)
        save()
        raise
    seconds = min(elapsed(), limit)
    if len(answers) < len(items):
        time_up = True
    if time_up:
        ui.console.print()
        ui.console.print("[warn]Waktu habis![/] Soal yang belum dijawab dihitung salah.")

    total, most, per_topic = score(ctx, items, answers)
    ratio = total / most if most else 0
    earlier = [e["score"] / e["max"] for e in st["exams"] if e.get("max")]
    best = bool(earlier) and ratio > max(earlier)
    minutes = round(seconds / 60, 1)
    st.pop("exam_open", None)
    st["exams"].append({"id": exam.get("id"), "date": ctx.today.isoformat(), "score": total, "max": most,
                        "per_topic": per_topic, "minutes_used": minutes})
    if not ctx.preview:
        _record(ctx, items, answers, st["atoms"])
        save()
        telemetry.log_event(ctx.profile, "osn_session", subject=subj.name, mode="exam", exam=exam.get("id"),
                            score=total, max=most, per_topic=per_topic, minutes_used=minutes, minutes=minutes,
                            answered=len(answers), questions=len(items), time_up=time_up)

    _show_score(ctx, total, most, per_topic, best)
    _review(ctx, items, answers)
    result = {"id": exam.get("id"), "score": total, "max": most, "per_topic": per_topic, "personal_best": best,
              "answered": len(answers), "time_up": time_up, "minutes_used": minutes}
    _celebrate(ctx, st, result, save)
    return result


def _celebrate(ctx, st: dict, result: dict, save) -> None:
    """Fritz & Pip after the review list (the exam is scored and saved): the exam done, a personal best. Its own
    key press, or the menu would clear the page at once; q there just goes back."""
    lines = milestones.reached(ctx.subject, st, ctx.today, exam_result=result)
    save()
    if not lines:
        return
    ui.clear()
    milestones.celebrate(ui.console, getattr(ctx.profile, "name", ""), lines, ui.console.width)
    try:
        ask.keys({"": "kembali ke menu"})
    except ui.QuitSession:
        pass


def _record(ctx, items: list[Item], answers: list[dict], atoms: dict) -> None:
    """Each answer into the attempt log, with all its atom outcomes. Misses on atoms already started: WRONG as
    practice (box drops; the line's "atoms" are those, "all_atoms" every outcome); everything else is logged
    only (no box moves)."""
    subj = ctx.subject
    for item, saved in zip(items, answers):
        per_atom = saved["per_atom"]
        if not per_atom:  # a calc template that couldn't be worked out
            continue
        misses = {a: WRONG for a, o in per_atom.items() if o == WRONG and atoms.get(a, {}).get("box", 0) >= 1}
        if misses:
            schedule.record(ctx.profile, subj, item, misses, ctx.today, CONTEXT, saved["response"], practice=True,
                            all_atoms=per_atom)
            continue
        primary = per_atom.get(item.atoms[0]) if item.atoms else None
        attempts.record(
            ctx.profile, ctx.today, item=item.id,
            item_version=attempts.version(item.kind, item.stem, item.atoms, item.answer, item.template),
            competency=f"osn-{subj.name}", subcompetency=item.topic, context=CONTEXT,
            score=attempts.graded(primary or next(iter(per_atom.values()))), grader=schedule.GRADER,
            response=saved["response"], atoms=dict(per_atom))


def _show_score(ctx, total: float, most: float, per_topic: dict, best: bool) -> None:
    c = ui.console
    c.print()
    ui.title("Hasil latihan ujian")
    c.print(f"Skor: [bold]{fmt_score(total)} dari {fmt_score(most)}[/]")
    for topic_id, part in per_topic.items():
        topic = ctx.subject.topics.get(topic_id)
        name = topic.title if topic else topic_id
        c.print(f"  {escape(name)}: {fmt_score(part['score'])} dari {fmt_score(part['max'])}")
    if best:
        c.print("[good]Skor terbaikmu sejauh ini![/]")


def _review(ctx, items: list[Item], answers: list[dict]) -> None:
    """The review list: [n] opens question n with full feedback and its card; Enter or q leaves."""
    scoring = ctx.subject.exam_format.scoring
    try:
        while True:
            ui.console.print()
            ui.console.print("[bold]Pembahasan[/]")
            for n, item in enumerate(items):
                saved = answers[n] if n < len(answers) else None
                got, top = _points(item, saved, scoring)
                if saved is None:
                    mark = "[bad]tidak dijawab[/]"
                elif saved["right"]:
                    mark = f"[good]{ui.icon('ok')}[/]"
                elif not saved["response"]:
                    mark = "[hint]kosong[/]"
                else:
                    mark = f"[bad]{ui.icon('bad')}[/]"
                ui.console.print(f"  [key]\\[{n + 1}][/] {mark}  {fmt_score(got)} dari {fmt_score(top)} poin")
            options = {str(n): "soal" for n in range(1, len(items) + 1)}
            options[""] = options["q"] = "selesai"
            choice = ask.keys(options, hint=f"[hint]Ketik nomor soal (1–{len(items)}) untuk pembahasannya, "
                                            "Enter = selesai.[/]")
            if choice in ("", "q"):
                return
            n = int(choice) - 1
            saved = answers[n] if n < len(answers) else None
            ui.console.print()
            ui.title(f"Pembahasan soal {n + 1}")
            ask.review(items[n], _as_result(items[n], saved), ctx.subject, ctx.settings)
    except ui.QuitSession:  # q on a feedback screen: the exam is already scored and saved
        return
