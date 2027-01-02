"""HSK-style practice: listening, reading and word order, scored at the end (60% passes), then the mistakes.
Not the official paper: there are no pictures and no handwriting."""
from __future__ import annotations

from rich.markup import escape
from rich.panel import Panel

from .. import attempts, ui
from ..answers import CORRECT, WRONG
from . import flags, lesson, quiz

PASS = 60
PARTS = {"listening": "Listening", "reading": "Reading", "order": "Word order"}
PLAYS = 2  # a listening text can be heard this often


def _ask(ctx, part: str, q: dict) -> str:
    if part == "order":
        ui.console.print("Put the words in order to make a sentence.")
        return quiz.put_in_order(ctx, q["chunks"])
    options = quiz.shuffled(ctx, q["options"])
    if part == "reading":
        ui.console.print(Panel("\n".join(f"[bold]{escape(x['zh'])}[/]" for x in q["lines"]), expand=False,
                               padding=(0, 2)))
        ui.console.print(escape(q["q"]))
        return quiz.pick(options)
    plays = 0
    ui.console.print(escape(q["q"]))
    while True:
        if plays < PLAYS:
            for line in q["lines"]:
                quiz.say(ctx, line["zh"])
            plays += 1
        given = quiz.pick(options, {"r": f"hear it again ({PLAYS - plays} left)"} if plays < PLAYS else None)
        if given != "r":
            return given


def _right(part: str, q: dict, given: str) -> bool:
    return given in q["answers"] if part == "order" else given == q["answer"]


def run_exam(ctx, exam: dict) -> None:
    parts = [p for p in PARTS if exam.get(p) and (p != "listening" or ctx.audio.can_speak)]
    questions = [(p, q) for p in parts for q in exam[p]]
    # The answers so far are saved after each question: after q, the same exam carries on later the same day.
    mark = lesson.state(ctx.profile).get("exam_open") or {}
    same = (mark.get("date"), mark.get("id"), mark.get("parts")) == (ctx.today.isoformat(), exam["id"], parts)
    given = list(mark["given"]) if same else []
    for n, (part, q) in enumerate(questions[len(given):], len(given) + 1):
        ui.clear()
        ui.title(f"{exam['title']} · {PARTS[part]}", f"Question {n} of {len(questions)}")
        given.append(_ask(ctx, part, q))
        lesson.state(ctx.profile)["exam_open"] = {"date": ctx.today.isoformat(), "id": exam["id"], "parts": parts,
                                                 "given": given}
        ctx.profile.save()
    right = 0
    ui.clear()
    ui.title(f"{exam['title']}: result")
    if "listening" not in parts and exam.get("listening"):
        ui.console.print("[warn]Listening was left out: there is no sound on this computer.[/]")
    numbers = dict.fromkeys(PARTS, 0)
    for n, ((part, q), answer) in enumerate(zip(questions, given), 1):
        numbers[part] += 1
        ok = _right(part, q, answer)
        right += ok
        attempts.record(ctx.profile, ctx.today, item=f"zh.{exam['id']}.{part}.{numbers[part]}", item_version=attempts.version(q),
                        competency=f"zh.exam.{part}", subcompetency=f"hsk{exam['level']}", context="zh.exam",
                        score=attempts.graded(CORRECT if ok else WRONG), grader=lesson.GRADER, response=answer)
        if ok:
            continue
        lines = "\n".join(x["zh"] for x in q.get("lines", []))
        correct = q["answers"][0] if part == "order" else q["answer"]
        ui.console.print(f"[bad]{ui.icon('bad')}[/] {n}. {escape(q.get('q') or q.get('en', ''))}"
                         f"{chr(10) + escape(lines) if lines else ''}\n   It's: [bold]{escape(correct)}[/]")
    percent = round(100 * right / len(questions)) if questions else 0
    lesson.state(ctx.profile).pop("exam_open", None)
    best = lesson.state(ctx.profile).setdefault("exams", {})
    best[exam["id"]] = max(percent, best.get(exam["id"], 0))
    ctx.profile.save()
    ui.console.print(f"[bold]{right} of {len(questions)} = {percent}%[/]  "
                     + (f"[good]Pass[/] (needs {PASS}%)" if percent >= PASS else f"[warn]Not yet[/] (needs {PASS}%)"))
    if ui.keys({"": "back to the menu", flags.KEY: "a question looks wrong"}) == flags.KEY:
        typed = ui.ask(f"Which question? (1-{len(questions)}, Enter to skip)")
        if typed.isdecimal() and 1 <= int(typed) <= len(questions):
            part, q = questions[int(typed) - 1]
            number = sum(1 for p, _ in questions[:int(typed)] if p == part)
            flags.mark(ctx, f"exam.{part}", f"zh.{exam['id']}.{part}.{number}", q)


def run(ctx) -> None:
    every = quiz.content("exams")
    best = lesson.state(ctx.profile).get("exams", {})
    level = quiz.level_menu(ctx, "Exam practice", every, best, "tried")
    if not level:
        return
    exams = [e for e in every if e["level"] == level]
    ui.clear()
    ui.title("Exam practice", f"HSK {level}")
    for i, e in enumerate(exams, 1):
        score = f"  [hint]best: {best[e['id']]}%[/]" if e["id"] in best else ""
        ui.console.print(f"  [key]{i}[/] {escape(e['title'])}{score}")
    choice = ui.keys({**{str(i): "" for i in range(1, len(exams) + 1)}, "": "back"},
                     hint="[hint]Pick a number, or Enter to go back.[/]")
    if choice:
        run_exam(ctx, exams[int(choice) - 1])
