"""The Chinese class menu: today's lesson, tone practice, grammar, stories, exam practice, word cards,
progress."""
from __future__ import annotations

import random
from datetime import date

from rich.markup import escape
from rich.panel import Panel

from .. import attempts, srs, ui
from ..answers import CORRECT, WRONG
from . import exam, flags, grammar, lesson, pinyin, recordings, stories, words
from .words import Word

MENU = {"1": "Today's lesson", "2": "Tone practice", "3": "Grammar", "4": "Stories", "5": "Exam practice",
        "6": "Word cards", "7": "My progress"}
TONE_ROUNDS = 10
PAGE = 15
CHART = "Tones: 1 high and flat · 2 rising · 3 low (dips) · 4 falling · 5 short and light"


def tone_pool(ctx: lesson.ZhContext) -> list[Word]:
    """Words for listening to tones: the ones already met, topped up with the first ones to be taught."""
    met = lesson.state(ctx.profile)["words"]
    plain = [w for w in ctx.words if " r5" not in w.pinyin and w.id in recordings.index()]  # wanr is one syllable: no sensible tone count
    pool = [w for w in plain if w.id in met]
    pool += [w for w in plain if w.id not in met][:max(0, 3 * TONE_ROUNDS - len(pool))]
    return pool


def tone_practice(ctx: lesson.ZhContext) -> None:
    if getattr(ctx.audio, "sd", None) is None or not recordings.index():
        ui.console.print("[warn]Tone practice needs sound. Check your speakers or headphones.[/]")
        ui.keys({"": "back"})
        return
    pool = tone_pool(ctx)
    asked = ctx.rng.sample(pool, min(TONE_ROUNDS, len(pool)))
    right = 0
    for n, word in enumerate(asked, 1):
        ui.clear()
        ui.title(f"Tone practice {n} of {len(asked)}", "Listen")
        ui.console.print(f"[hint]{CHART}[/]")
        count = len(word.pinyin.split())
        example = "3" if count == 1 else " ".join(["3", "4", "1", "2"][:count])
        while True:
            lesson.hear(ctx, word)
            typed = ui.ask(f"Which tones? Type {count} number(s), like {example} (r = hear again):")
            if typed and typed.lower() != "r":
                break
        said = "".join(c for c in typed if c in "12345")
        ok = said in pinyin.tone_answers(word.pinyin, word.hanzi)
        right += ok
        ui.console.print(f"[good]{ui.icon('ok')} Right![/]" if ok else f"[bad]{ui.icon('bad')} Not quite.[/]")
        ui.console.print(Panel(lesson.details(word), expand=False, padding=(0, 2),
                               border_style="green" if ok else "red"))
        if len(pinyin.tone_answers(word.pinyin, word.hanzi)) > 1:
            ui.console.print("[hint]A tone changes when this is said aloud, so both ways of writing it count.[/]")
        attempts.record(ctx.profile, ctx.today, item=word.id, item_version=attempts.version(word.pinyin, word.en),
                        competency="zh.tones", subcompetency=f"hsk{word.level}", context="zh.tones",
                        score=attempts.graded(CORRECT if ok else WRONG), grader=lesson.GRADER, response=typed)
        if flags.keys(ctx, {"": "next", "r": "hear it again"}, "tones", word.id, word) == "r":
            lesson.hear(ctx, word)
    ui.console.print(f"[good]{right} of {len(asked)} right.[/]")
    ui.keys({"": "back to the menu"})


def word_cards(ctx: lesson.ZhContext) -> None:
    ui.clear()
    ui.title("Word cards")
    level = ui.keys({**{str(n): f"HSK {n}" for n in sorted({w.level for w in ctx.words})}, "": "back"})
    if not level:
        return
    shown = [w for w in ctx.words if w.level == int(level)]
    start = 0
    while True:
        ui.clear()
        ui.title(f"HSK {level}", f"{start + 1}–{min(start + PAGE, len(shown))} of {len(shown)}")
        for i, w in enumerate(shown[start:start + PAGE], start + 1):
            ui.console.print(f"  [key]{i}[/] [bold]{escape(w.hanzi)}[/]  {escape(pinyin.marks(w.pinyin))}  "
                             f"[hint]{escape(w.en)}[/]")
        typed = ui.ask(f"Enter = next page, a number = hear it, {flags.KEY} and a number = looks wrong, "
                       "b = back:").lower()
        if typed == "b":
            return
        number = typed.removeprefix(flags.KEY).strip()
        if number != typed and number.isdecimal() and 1 <= int(number) <= len(shown):
            word = shown[int(number) - 1]
            flags.mark(ctx, "cards", word.id, word)
        elif typed.isdecimal() and 1 <= int(typed) <= len(shown):
            lesson.hear(ctx, shown[int(typed) - 1])
        else:
            start = start + PAGE if start + PAGE < len(shown) else 0


def progress(ctx: lesson.ZhContext) -> None:
    ui.clear()
    ui.title("My progress")
    states = lesson.state(ctx.profile)["words"]
    for level in sorted({w.level for w in ctx.words}):
        ids = [w.id for w in ctx.words if w.level == level]
        started = sum(1 for i in ids if i in states)
        learned = sum(1 for i in ids if states.get(i, {}).get("box", 0) >= srs.LEARNED_BOX)
        ui.console.print(f"  HSK {level}: {started} started · {learned} learned · of {len(ids)} words")
    ui.console.print(f"Days in a row: {lesson.streak(ctx.profile, ctx.today)}")
    ui.console.print("[hint]learned = right several times, days apart[/]")
    ui.keys({"": "back"})


def banner(ctx: lesson.ZhContext) -> Panel:
    due, new = lesson.plan(ctx)
    problems = "".join(f"\n[warn]{escape(p)}[/]" for p in ctx.audio.problems)
    return Panel(f"[bold]中文 Chinese class[/]\n{escape(ctx.profile.name)} · days in a row: "
                 f"{lesson.streak(ctx.profile, ctx.today)}\nToday: {len(due)} to review, {len(new)} new{problems}\n\n"
                 + "\n".join(f"  [key]{k}[/] {v}" for k, v in MENU.items()),
                 border_style="red", padding=(1, 2), expand=False)


def run(profile, settings: dict, audio, today: date | None = None) -> None:
    """The menu until the kid leaves."""
    ctx = lesson.ZhContext(settings, words.load(), profile, random.Random(), today or date.today(), audio=audio,
                           clock=None if today else date.today)
    message = ""
    while True:
        ctx.today = today or date.today()  # the last activity may have run past midnight
        ui.clear()
        ui.console.print(banner(ctx))
        if message:
            ui.console.print(message)
            message = ""
        choice = ""
        try:
            choice = ui.keys({**MENU, "": "leave"}, hint="[hint]Pick 1–7, or Enter to leave.[/]")
            if choice == "1":
                lesson.run_lesson(ctx)
            elif choice == "2":
                tone_practice(ctx)
            elif choice == "3":
                grammar.run(ctx)
            elif choice == "4":
                stories.run(ctx)
            elif choice == "5":
                exam.run(ctx)
            elif choice == "6":
                word_cards(ctx)
            elif choice == "7":
                progress(ctx)
            else:
                return
        except ui.QuitSession:
            if not choice:
                return
            message = "[hint]Stopped. Your progress is saved.[/]"
        ctx.profile.save()
