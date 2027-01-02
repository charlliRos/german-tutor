"""The Chinese class menu: today's lesson, tone practice, grammar, stories, exam practice, word cards,
progress."""
from __future__ import annotations

import random
from datetime import date

from rich.markup import escape
from rich.panel import Panel

from .. import attempts, speaking, srs, ui
from ..answers import CORRECT, WRONG
from . import exam, flags, grammar, hanzi, lesson, pinyin, quiz, recordings, speak, stories, words
from .words import Word

MENU = {"1": "Today's lesson", "2": "Tone practice", "3": "Grammar", "4": "Stories", "5": "Exam practice",
        "6": "Word cards", "7": "My progress", "8": "Writing practice",
        "9": "Speaking practice"}
WRITE_ROUNDS = 10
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
        prompt = f"Which tones? Type {count} number(s), like {example} (r = hear again):"
        typed = ""
        while not typed:  # Enter on its own (or a refused paste) plays it again too
            lesson.hear(ctx, word)
            typed = speaking.ask_with_sound(lambda: hanzi.ask_pinyin(prompt), lambda w=word: lesson.hear(ctx, w))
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
        flags.keys(ctx, {"": "next"}, "tones", word.id, word, speaking.replay(lambda w=word: lesson.hear(ctx, w)))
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
    grammar_points, all_stories, all_exams = quiz.content("grammar"), quiz.content("stories"), quiz.content("exams")
    for level in sorted({w.level for w in ctx.words}):
        ids = [w.id for w in ctx.words if w.level == level]
        started = sum(1 for i in ids if i in states)
        learned = sum(1 for i in ids if states.get(i, {}).get("box", 0) >= srs.LEARNED_BOX)
        ui.console.print(f"  HSK {level}: {started} started · {learned} learned · of {len(ids)} words")
    ui.console.print()
    zh = lesson.state(ctx.profile)
    for level in sorted({w.level for w in ctx.words}):
        studied = sum(1 for p in grammar_points if p["level"] == level and p["id"] in zh.get("grammar", {}))
        read = sum(1 for s in all_stories if s["level"] == level and s["id"] in zh.get("stories", {}))
        tried = [zh.get("exams", {})[e["id"]] for e in all_exams if e["level"] == level and e["id"] in zh.get("exams", {})]
        ui.console.print(
            f"  HSK {level}: grammar {studied} of {sum(p['level'] == level for p in grammar_points)} · "
            f"stories {read} of {sum(s['level'] == level for s in all_stories)} · "
            f"exams {len(tried)} of {sum(e['level'] == level for e in all_exams)}"
            + (f" (best {max(tried)}%)" if tried else ""))
    ui.console.print(f"Days in a row: {lesson.streak(ctx.profile, ctx.today)}")
    ui.console.print("[hint]learned = right several times, days apart[/]")
    ui.keys({"": "back"})


def _check_typing(ctx: lesson.ZhContext) -> None:
    """Writing questions are only asked once characters have really arrived from this computer."""
    ui.clear()
    ui.title("Writing practice", "Chinese keyboard")
    ui.console.print(Panel(hanzi.setup_steps(), expand=False, padding=(1, 2), border_style="cyan"))
    if hanzi.has_characters(hanzi.ask("To try it, type 中文 (zhongwen), or press Enter to go back:") or ""):
        lesson.state(ctx.profile)["can_type"] = True
        ctx.profile.save()
        ui.console.print("[good]It works. Writing questions are now on, here and in the daily lesson.[/]")
    else:
        ui.console.print("[hint]No Chinese characters arrived, so writing stays off.[/]")
    ui.keys({"": "back to the menu"})


def writing(ctx: lesson.ZhContext) -> None:
    if not lesson.state(ctx.profile).get("can_type"):
        _check_typing(ctx)
        return
    ui.clear()
    ui.title("Writing practice")
    options = {"1": "write words"}
    if ctx.audio.can_speak:
        options["2"] = "write sentences you hear"
    choice = ui.keys({**options, "x": "turn writing questions off", "": "back"})
    if choice == "x":
        lesson.state(ctx.profile)["can_type"] = False
        ctx.profile.save()
    if choice not in ("1", "2"):
        return
    kind = "write" if choice == "1" else "dictation"
    met = lesson.state(ctx.profile)["words"]
    usable = [w for w in ctx.words if kind == "write" or w.example]
    pool = [w for w in usable if w.id in met]
    pool += [w for w in usable if w.id not in met][:max(0, WRITE_ROUNDS - len(pool))]
    asked = ctx.rng.sample(pool, min(WRITE_ROUNDS, len(pool)))
    right = 0
    for n, word in enumerate(asked, 1):
        try:
            outcome = lesson.ask(ctx, word, kind, f"Writing {n} of {len(asked)}")
        except ui.QuitSession as stop:
            if hasattr(stop, "outcome"):
                _record_writing(ctx, word, kind, stop.outcome)
            raise
        right += outcome == CORRECT
        _record_writing(ctx, word, kind, outcome)
    ui.console.print(f"[good]{right} of {len(asked)} right.[/]")
    ui.keys({"": "back to the menu"})


def _record_writing(ctx: lesson.ZhContext, word: Word, kind: str, outcome: str) -> None:
    attempts.record(ctx.profile, ctx.today, item=word.id, item_version=attempts.version(word.pinyin, word.en),
                    competency=f"zh.{kind}", subcompetency=f"hsk{word.level}", context="zh.writing",
                    score=attempts.graded(outcome), grader=lesson.GRADER, **ctx.last)
    ctx.profile.save()


def banner(ctx: lesson.ZhContext) -> Panel:
    unfinished = lesson.bookmark(ctx)
    if not unfinished and lesson.day_counts(ctx).get("done"):  # a second lesson today gives other words
        due, more, new = lesson.bonus_plan(ctx)
    else:
        due, new = lesson.plan(ctx)
        more = lesson.extra_practice(ctx, due, new)
    problems = "".join(f"\n[warn]{escape(p)}[/]" for p in ctx.audio.problems)
    problems += "".join(f"\n[hint]Wi-Fi sharing is off: {escape(p)}[/]" for p in getattr(ctx.audio, "sharing_problems", []))
    today = (f"Today: {len(due)} to review, {len(new)} new"
             f"{f', {len(more)} to strengthen' if more else ''}")
    if unfinished:
        today = "Today: carry on your lesson where you stopped"
    return Panel(f"[bold]中文 Chinese class[/]\n{escape(ctx.profile.name)} · days in a row: "
                 f"{lesson.streak(ctx.profile, ctx.today)}\n{today}{problems}\n\n"
                 + "\n".join(f"  [key]{k}[/] {v}" for k, v in MENU.items()),
                 border_style="red", padding=(1, 2), expand=False)


def run(profile, settings: dict, audio, today: date | None = None, after=lambda: None) -> None:
    """The menu until the kid leaves. after(): called after each activity (to tell the others on the Wi-Fi)."""
    ctx = lesson.ZhContext(settings, words.load(), profile, random.Random(), today or date.today(), audio=audio,
                           clock=None if today else date.today)
    lesson.start_known(ctx)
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
            choice = ui.keys({**MENU, "": "leave"}, hint="[hint]Pick 1–9, or Enter to leave.[/]")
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
            elif choice == "8":
                writing(ctx)
            elif choice == "9":
                speak.run(ctx)
            else:
                return
        except ui.QuitSession:
            if not choice:
                return
            message = "[hint]Stopped. Your progress is saved.[/]"
        after()
        ctx.profile.save()
