"""Chinese grammar: one point at a time, with its explanation, then gap and word-order questions. A point comes
back on the same schedule as words; misses come back at once until right."""
from __future__ import annotations

from rich.markup import escape
from rich.panel import Panel

from .. import attempts, speaking, srs, ui
from ..answers import CORRECT, WRONG
from . import flags, lesson, pinyin, quiz

MAX_TRIES = 3
IN_LESSON = 2  # grammar questions at the end of the daily lesson


def states(ctx) -> dict:
    return lesson.state(ctx.profile).setdefault("grammar", {})


def next_point(ctx, points: list[dict]) -> dict | None:
    """A point that is due, else the next new one."""
    done, today = states(ctx), ctx.today.isoformat()
    due = [p for p in points if p["id"] in done and done[p["id"]]["due"] <= today]
    new = [p for p in points if p["id"] not in done]
    return (due or new or [None])[0]


def _line(sentence: dict) -> str:
    return (f"[bold]{escape(sentence['zh'])}[/]\n[hint]{escape(pinyin.marks(sentence['py']))}[/]\n"
            f"{escape(sentence['en'])}")


def explain(ctx, point: dict) -> None:
    ui.clear()
    ui.title(f"Grammar · HSK {point['level']}", point["title"])
    examples = "\n\n".join(_line(e) for e in point["examples"])
    ui.console.print(Panel(f"{escape(point['explain'])}\n\n{examples}", expand=False, padding=(1, 2),
                           border_style="cyan"))
    flags.keys(ctx, {"": "practise"}, "grammar.explain", f"zh.{point['id']}", point)


def ask(ctx, point: dict, item: dict, heading: str) -> bool:
    ui.clear()
    ui.title(heading, point["title"])
    if item["kind"] == "gap":
        ui.console.print(f"[hint]{escape(item['en'])}[/]\n  [bold]{escape(item['zh'])}[/]")
        given = quiz.pick(quiz.shuffled(ctx, item["options"]))
        ok = given == item["answer"]
        full = item["zh"].replace("___", item["answer"])
    else:
        ui.console.print(f"Put the words in order: [hint]{escape(item['en'])}[/]")
        given = quiz.put_in_order(ctx, item["chunks"])
        ok = given in item["answers"]
        full = item["answers"][0]
    quiz.verdict(ok)
    ui.console.print(Panel(_line({"zh": full, "py": item["py"], "en": item["en"]}), expand=False, padding=(0, 2),
                           border_style="green" if ok else "red"))
    if not ok and item.get("why"):
        ui.console.print(f"[note]{escape(item['why'])}[/]")
    quiz.say(ctx, full)
    options = {"": "next"}
    if not ok and given and item["kind"] == "order":  # there can be another good order
        options[ui.CLAIM_KEY] = ui.CLAIM_LABEL
        ui.claim_line("then it counts")
    claim = {}
    sounds = speaking.replay(quiz.sound(ctx, full))
    if flags.keys(ctx, options, "grammar", f"zh.{point['id']}", item, sounds) == ui.CLAIM_KEY:
        ok = True
        claim = {"claimed_correct": True, "machine_verdict": WRONG, "task": "grammar"}
    attempts.record(ctx.profile, ctx.today, item=f"zh.{point['id']}", item_version=attempts.version(item),
                    competency="zh.grammar", subcompetency=point["id"], context="zh.grammar",
                    score=attempts.graded(CORRECT if ok else WRONG), grader=lesson.GRADER, response=given, **claim)
    return ok


def practise(ctx, point: dict) -> None:
    """All the point's questions; the point counts as right only if every first answer was."""
    queue = [(item, 1) for item in quiz.shuffled(ctx, point["items"])]
    total, right = len(queue), 0
    n = 0
    while queue:
        item, tries = queue.pop(0)
        n += 1
        ok = ask(ctx, point, item, f"Question {n} of {n + len(queue)}")
        if ok:
            right += tries == 1
        elif tries < MAX_TRIES:
            queue.append((item, tries + 1))
    srs.apply_result(states(ctx).setdefault(point["id"], srs.new_state()), CORRECT if right == total else WRONG,
                     ctx.today)
    ctx.profile.save()
    ui.console.print(f"[good]{right} of {total} right the first time.[/]")


def review(ctx) -> None:
    """A few questions on points already studied, after the day's words. The points' schedule is left alone."""
    done = states(ctx)
    pool = [(p, i) for p in quiz.content("grammar") if p["id"] in done for i in p["items"]]
    for n, (point, item) in enumerate(ctx.rng.sample(pool, min(IN_LESSON, len(pool))), 1):
        ask(ctx, point, item, f"Grammar review {n} of {min(IN_LESSON, len(pool))}")


def todays_point(ctx) -> None:
    """One point in the daily lesson: one that is due, else the next new one, from the lowest level up to one
    above the level of the words."""
    from . import daily  # it builds on the lesson, which builds on this module
    top = daily.level(ctx) + 1
    point = next_point(ctx, sorted((p for p in quiz.content("grammar") if p["level"] <= top), key=lambda p: p["level"]))
    if point:
        explain(ctx, point)
        practise(ctx, point)
        ui.keys({"": "next"})


def run(ctx) -> None:
    points = quiz.content("grammar")
    level = quiz.level_menu(ctx, "Grammar", points, states(ctx), "studied")
    if not level:
        return
    here = [p for p in points if p["level"] == level]
    while True:
        point = next_point(ctx, here)
        if point is None:
            ui.console.print("[good]No more grammar is due today at this level.[/]")
            ui.keys({"": "back"})
            return
        explain(ctx, point)
        practise(ctx, point)
        if next_point(ctx, here) is None:
            ui.console.print("[good]That was the last one for today at this level.[/]")
            ui.keys({"": "back to the menu"})
            return
        if ui.keys({"": "next point", "b": "back to the menu"}) == "b":
            return
