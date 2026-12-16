"""Short graded stories: read sentence by sentence (pinyin and English on request), then a few questions."""
from __future__ import annotations

from rich.markup import escape
from rich.panel import Panel

from .. import attempts, ui
from ..answers import CORRECT, WRONG
from . import lesson, pinyin, quiz


def read(ctx, story: dict) -> None:
    total = len(story["sentences"])
    for n, s in enumerate(story["sentences"], 1):
        shown: set[str] = set()
        play = True
        while True:
            ui.clear()
            ui.title(story["title"]["zh"], f"{n} of {total}")
            body = f"[bold]{escape(s['zh'])}[/]"
            if "p" in shown:
                body += f"\n[key]{escape(pinyin.marks(s['py']))}[/]"
            if "t" in shown:
                body += f"\n{escape(s['en'])}"
            ui.console.print(Panel(body, expand=False, padding=(1, 3)))
            if play:
                quiz.say(ctx, s["zh"])
            choice = ui.keys({"": "next", "p": "pinyin", "t": "English", "r": "hear it again"})
            if choice == "":
                break
            play = choice == "r"
            shown.add(choice)


def run_story(ctx, story: dict) -> None:
    read(ctx, story)
    right = 0
    for n, q in enumerate(story["questions"], 1):
        ui.clear()
        ui.title(story["title"]["zh"], f"Question {n} of {len(story['questions'])}")
        ui.console.print(escape(q["q"]))
        given = quiz.pick(quiz.shuffled(ctx, q["options"]))
        ok = given == q["answer"]
        right += ok
        quiz.verdict(ok)
        if not ok:
            ui.console.print(f"It's: [bold]{escape(q['answer'])}[/]")
        attempts.record(ctx.profile, ctx.today, item=f"zh.{story['id']}.{n}", item_version=attempts.version(q),
                        competency="zh.reading", subcompetency=f"hsk{story['level']}", context="zh.story",
                        score=attempts.graded(CORRECT if ok else WRONG), grader=lesson.GRADER, response=given)
        ui.keys({"": "next"})
    lesson.state(ctx.profile).setdefault("stories", {}).setdefault(story["id"], {}).update(
        right=right, of=len(story["questions"]), date=ctx.today.isoformat())
    ctx.profile.save()
    ui.console.print(f"[good]{right} of {len(story['questions'])} right.[/]")
    ui.keys({"": "back to the menu"})


def run(ctx) -> None:
    stories = sorted(quiz.content("stories"), key=lambda s: s["level"])
    ui.clear()
    ui.title("Stories")
    read_before = lesson.state(ctx.profile).get("stories", {})
    for i, s in enumerate(stories, 1):
        done = read_before.get(s["id"])
        mark = f"  [hint]read: {done['right']}/{done['of']}[/]" if done else ""
        ui.console.print(f"  [key]{i}[/] HSK {s['level']}  [bold]{escape(s['title']['zh'])}[/]  "
                         f"[hint]{escape(s['title']['en'])}[/]{mark}")
    choice = ui.keys({**{str(i): "" for i in range(1, len(stories) + 1)}, "": "back"},
                     hint="[hint]Pick a number, or Enter to go back.[/]")
    if choice:
        run_story(ctx, stories[int(choice) - 1])
