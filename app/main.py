"""Entry point: pick a student, then the daily menu."""
from __future__ import annotations

import argparse
import os
import random
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import duel, exam_practice, goals, lan, phrasecards, placement, presence, resume, sfx, srs, telemetry, ui
from .audio import Audio
from .config import load_settings
from .content import Content, load_content_cached, words_in_reach
from .mascot import banner, celebration
from .osn import content as osn_content, menu as osn_menu
from .zh import menu as zh_menu
from .profile import Profile
from .report import goal_level, print_translation, run_report, skill_lines, skill_states
from .reading import choose_book, run_reading
from .speaking import speak_and_compare
from .ui import QuitSession, console, icon
from .genders import gender_progress
from .verbs import verb_progress
from .warmup import WarmupResult, finish_extras, run_warmup, todays_size


@dataclass
class Context:
    settings: dict
    content: Content
    profile: Profile
    audio: Audio
    rng: random.Random
    today: date
    clock: Callable[[], date] | None = None  # where a finished warm-up or paragraph gets its day (None: today)
    step: str = ""  # e.g. "Today 1/2 · " in front of screen titles during the full lesson
    presence: presence.Presence | None = None  # the others on the same Wi-Fi (None: sharing is off)
    repeat_seconds: float = 0.0  # time spent so far in "again until it sticks" rounds (see repeats.py)


def share(ctx: Context, status: str | None = None) -> None:
    """Tell the others on the Wi-Fi what this kid is doing and today's results (time so far included)."""
    if ctx.presence:
        summary = presence.today_summary(ctx.profile, ctx.today)
        if status is None:  # in the middle of an activity: its time isn't saved yet
            summary["minutes"] = round((ctx.profile.day(ctx.today).get("seconds", 0) + ui.clock_seconds()) / 60)
        ctx.presence.set_today(summary, presence.history(ctx.profile, ctx.today))
        # What the others told us is kept, so news can catch up next time both apps are open.
        friends, addresses, challenges = ctx.presence.keep()
        ctx.profile.data.update(friends=friends, friend_addresses=addresses, challenges=challenges)
        if status:
            ctx.presence.set_status(status)


CRASH_LOG_MAX = 200_000  # bytes


def crash_note(indonesian: bool = False) -> None:
    """Something unexpected went wrong: write the details to data/crash.log for the parent, show a calm message
    (in Indonesian on the OSN route). Progress is saved by the caller (every answer was saved already anyway)."""
    import traceback
    from datetime import datetime
    from .config import ROOT
    log = ROOT / "data" / "crash.log"
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        if log.exists() and log.stat().st_size > CRASH_LOG_MAX:  # one older copy is kept, so it never grows for ever
            os.replace(log, log.with_suffix(".log.1"))
        with log.open("a", encoding="utf-8") as f:
            f.write(f"\n--- {datetime.now().isoformat(timespec='seconds')} ---\n{traceback.format_exc()}")
        where = str(log)
    except OSError:
        where = "(tidak bisa menulis catatannya)" if indonesian else "(couldn't write the log)"
        traceback.print_exc()
    if indonesian:
        console.print(f"\n[warn]Maaf, ada yang tidak beres dan aplikasinya harus berhenti. Kemajuanmu sudah disimpan.[/]\n"
                      f"[hint]Jalankan lagi dengan gtutor. Kalau terjadi lagi, tunjukkan file ini ke orang tua: "
                      f"{ui.escape(where)}[/]")
        return
    console.print(f"\n[warn]Oops, something went wrong and the app has to stop. Your progress is saved.[/]\n"
                  f"[hint]Start it again with gtutor. If it happens again, show a parent this file: "
                  f"{ui.escape(where)}[/]")


def start_sharing(ctx: Context, chinese: bool = False) -> None:
    """Find the others on the Wi-Fi, if this kid or the parent allows it."""
    if not sharing_allowed(ctx):
        return
    ctx.presence = presence.Presence(ctx.profile.name)
    ctx.presence.in_chinese = chinese
    ctx.presence.remember(ctx.profile.data.get("friends", {}), ctx.profile.data.get("friend_addresses", []),
                          ctx.profile.data.get("challenges", {}))
    problem = ctx.presence.start()
    if problem:
        ctx.audio.sharing_problems = [problem]  # shown apart from the sound problems
        ctx.presence = None
    else:
        share(ctx, "learning Chinese" if chinese else "on the menu")
        ui.NEWS[0] = ctx.presence.take_news


def sharing_allowed(ctx: Context) -> bool:
    """Wi-Fi sharing: the parent's setting if it's true/false, else this kid's own answer (asked once)."""
    setting = ctx.settings.get("share_on_wifi", "ask")
    if isinstance(setting, bool):
        return setting
    if "share_on_wifi" not in ctx.profile.data:
        ui.clear()
        ui.title("Find the others on this Wi-Fi?")
        console.print(Panel(Text.from_markup(
            "With this on, the app finds your brothers, sisters or friends on the same Wi-Fi: you see who's "
            "online, get news like \"Ben just finished a warm-up\", and can challenge each other to duels.\n\n"
            "[bold]It sends your name and your results to every computer on the Wi-Fi.[/] At home that's fine. "
            "On school or public Wi-Fi, strangers could see them.\n\n"
            "[hint]You can change this any time in the German class, menu 8.[/]"), border_style="magenta", padding=(1, 2)))
        choice = ui.keys({"y": "yes, I'm on my home Wi-Fi", "n": "no"})
        ctx.profile.data["share_on_wifi"] = choice == "y"
        ctx.profile.save()
    return bool(ctx.profile.data["share_on_wifi"])


PROFILE_TEXTS = {  # the name chooser (German route); OSN_PROFILE_TEXTS replaces them on the OSN route
    "damaged_profile": "The progress file for {name} is damaged and can't be read. Ask a parent to look in data/profiles/.",
    "damaged_file": "Can't read {path} (damaged file), so it's left out.",
    "last_time": "← last time",
    "continue": "Press Enter to continue as {name}, or pick a number / type a new name:",
    "number_or_name": "Your number, or type a new name:",
    "type_name": "Type your name:",
    "no_number": "There's no number {n}. ",
    "pick_range": "Pick 1–{last} or type a name.",
    "type_name_again": "Type your name.",
    "empty": "Type your name to start (or q to quit).",
}
ZH_PROFILE_TEXTS = {**PROFILE_TEXTS, "title": "中文 Chinese class: who is learning today?"}


def zh_settings(settings: dict) -> dict:
    """The same settings with the Chinese voice (its speech check hears words, not tones: see zh/heard.py)."""
    return {**settings, "voice": settings["zh_voice"], "voice_lang": "zh",
            "word_speed": settings["zh_speed"], "text_speed": settings["zh_speed"]}


OSN_PROFILE_TEXTS = {
    "title": "Siapa yang belajar hari ini?",
    "damaged_profile": "File kemajuan {name} rusak dan tidak bisa dibaca. Minta orang tua melihat data/profiles/.",
    "damaged_file": "{path} tidak bisa dibaca (file rusak), jadi tidak ditampilkan.",
    "last_time": "← terakhir kali",
    "continue": "Tekan Enter untuk lanjut sebagai {name}, atau pilih nomor / ketik nama baru:",
    "number_or_name": "Nomormu, atau ketik nama baru:",
    "type_name": "Ketik namamu:",
    "no_number": "Nomor {n} tidak ada. ",
    "pick_range": "Pilih 1–{last} atau ketik nama.",
    "type_name_again": "Ketik namamu.",
    "empty": "Ketik namamu untuk mulai (atau q untuk berhenti).",
}


def open_profile(name: str, texts: dict | None = None, save_new: bool = True) -> Profile | None:
    t = texts or PROFILE_TEXTS
    try:
        return Profile.open_or_create(name, save=save_new)
    except (OSError, ValueError, AttributeError):
        console.print(f"[warn]{t['damaged_profile'].format(name=ui.escape(name))}[/]")
        return None


OSN_CLASSES = {"3": "OSN Biologi", "4": "OSN Kimia"}
OSN_SUBJECTS = {"3": "biologi", "4": "kimia"}


def choose_class(preview: bool = False) -> str:
    """The front page: "gtutor" (German), "biologi", "kimia" or "chinese". An OSN class opens once its syllabus.json says
    "released": true (osn.content.is_released, which never raises); until then it is "coming soon", unless
    preview (gtutor --osn-preview) opens it anyway."""
    hint = "   ".join([f"[key]{ui.escape('[Enter/1]')}[/] GTutor", f"[key]{ui.escape('[2]')}[/] Chinese"]
                       + [f"[key]{ui.escape(f'[{k}]')}[/] {name}" for k, name in OSN_CLASSES.items()])
    while True:
        released = {k: osn_content.is_released(OSN_SUBJECTS[k], osn_content.OSN_DIR) for k in OSN_CLASSES}
        ui.clear()
        console.print(Panel(
            "[bold]GTutor[/]\n[bold cyan]Pilih kelas[/] · [green]Choose your class[/]\n\n"
            "  [key]1[/] GTutor: German   [hint]← Enter[/]\n"
            "  [key]2[/] Chinese 中文\n"
            + "\n".join(f"  [key]{k}[/] {name:<16}" + ("" if released[k] else
                                                     " [hint]preview[/]" if preview else " [hint]coming soon[/]")
                        for k, name in OSN_CLASSES.items()),
            border_style="cyan", padding=(1, 2), expand=False))
        choice = ui.keys({"": "GTutor", "1": "GTutor", "2": "Chinese", **OSN_CLASSES}, hint=hint)
        if choice == "2":
            return "chinese"
        if choice not in OSN_CLASSES:
            return "gtutor"
        if released[choice] or preview:
            return OSN_SUBJECTS[choice]
        ui.clear()
        console.print(Panel(
            "[bold cyan]Segera hadir![/] · [green]Coming soon![/]\n\n"
            "We're building this class. For now,\npick GTutor to keep learning German.",
            title=OSN_CLASSES[choice], border_style="magenta", padding=(1, 2), expand=False))
        ui.keys({"": "back to classes"})


def choose_profile(name: str | None, texts: dict | None = None, save_new: bool = True) -> Profile:
    """The name chooser. texts (OSN_PROFILE_TEXTS on the OSN route) replace the English texts, and its "title"
    replaces the German Fritz & Pip banner; save_new=False (teacher preview) keeps a new name's profile in memory."""
    t = texts or PROFILE_TEXTS
    if name:
        profile = open_profile(name, texts, save_new)
        if profile is None:
            raise QuitSession
        return profile
    damaged: list = []
    profiles = Profile.list_all(damaged)
    last = Profile.last_used(profiles)
    if "title" in t:
        ui.title(t["title"])
    else:
        console.print(banner(width=console.width))
    for path in damaged:
        console.print(f"[warn]{t['damaged_file'].format(path=ui.escape(str(path)))}[/]")
    for i, p in enumerate(profiles, 1):
        console.print(f"  [key]{i}[/] {ui.escape(p.name)}" + (f"  [hint]{t['last_time']}[/]" if p is last else ""))
    if last:
        prompt = t["continue"].format(name=ui.escape(last.name))
    else:
        prompt = t["number_or_name"] if profiles else t["type_name"]
    while True:
        answer = ui.ask(prompt)
        if not answer and last:
            return last
        if answer.isdecimal():
            if 1 <= int(answer) <= len(profiles):
                return profiles[int(answer) - 1]
            console.print(f"[warn]{t['no_number'].format(n=answer)}" +
                          (f"{t['pick_range'].format(last=len(profiles))}[/]" if profiles else f"{t['type_name_again']}[/]"))
        elif answer:
            profile = open_profile(answer, texts, save_new)
            if profile:
                return profile
        else:
            console.print(f"[warn]{t['empty']}[/]")


def warmup_size(ctx: Context) -> int:
    return todays_size(ctx)


def facts(ctx: Context) -> list[str]:
    states = [s for wid, s in ctx.profile.data["vocab"].items() if wid in ctx.content.words]
    started = sum(1 for s in states if s.get("box", 0) >= 1)
    learned = sum(1 for s in states if s.get("box", 0) >= srs.LEARNED_BOX)
    streak = ctx.profile.streak(ctx.today)
    today = ctx.profile.day(ctx.today)
    lines = [f"{icon('fire')} {ui.plural(streak, 'day')} in a row" if streak else "Start a streak today!",
             f"{started} words started · {learned} learned"]
    if today.get("warmups"):
        lines.append(f"[good]{icon('done')} Warm-up done today[/] (extra practice any time)")
    else:
        lines.append(f"Today's warm-up: {warmup_size(ctx)} words")
    due = exam_practice.due_parts(ctx, exam_practice.load_exams()[0])
    if due:
        exam, part = due[0]
        lines.append(f"{icon('book')} Exam practice: {exam.level} {ui.escape(part.title_de)} is due again (menu 9)")
    if ctx.presence:
        for invite in ctx.presence.pending_invites()[-1:]:
            lines.append(f"[bold magenta]{ui.escape(invite['name'])} challenges you to a duel! Choose 8.[/]")
        waiting = ctx.presence.to_play()
        if waiting:
            lines.append(f"[bold magenta]{ui.escape(waiting[-1]['from'])}'s challenge is waiting for you "
                         f"(menu 8)[/]")
        online = ctx.presence.online()
        if online:
            lines.append("[hint]Online: " + ", ".join(f"{ui.escape(p['name'])} ({ui.escape(p['status'])})"
                                                      for p in online[:3]) + "[/]")
    return lines


def welcome(ctx: Context) -> None:
    ui.clear()
    console.print(banner(ctx.profile.name, width=console.width,
                         heading=(f"Willkommen, {ctx.profile.name}!", f"Welcome, {ctx.profile.name}!")))
    console.print(Panel(Text.from_markup(
        "[bold]1.[/] Every day, choose [key]1[/]: a vocabulary warm-up, a new paragraph of a story, then one exam practice part\n"
        "   and a look back at earlier ones. Repetition is how it sticks!\n"
        "   The warm-up starts with 45 words and grows a little every day you practise.\n"
        "[bold]2.[/] The coloured tag at the top of each screen tells you what to do:\n   "
        + " ".join(f"[bold white on {colour}] {kind.upper()} [/]" for kind, colour in ui.TODO.items()) + "\n"
        "   Type your answers. No ä ö ü ß on your keyboard? Type ae oe ue ss.\n"
        f"   Don't know an answer? Type {ui.DONT_KNOW}: you'll see it, and the word comes back later.\n"
        f"[bold]3.[/] Sometimes it's a {icon('mic')} speaking turn: you hear yourself next to the right pronunciation.\n"
        "[bold]4.[/] Press [key]q[/] any time to stop. Your progress is always saved."),
        title="How it works", border_style="magenta", padding=(1, 2)))
    if ctx.audio.can_speak and ui.keys({"": "test my speakers & microphone now", "s": "skip"}) == "":
        audio_check(ctx)
    elif not ctx.audio.can_speak:
        ui.keys({"": "let's go"})


def celebrate(ctx: Context) -> None:
    """The party page after the whole daily lesson (warm-up, reading and exam practice) is done."""
    ui.clear()
    streak = ctx.profile.streak(ctx.today)
    facts = [f"{icon('fire')} {ui.plural(streak, 'day')} in a row"] if streak else []
    console.print(celebration(ctx.profile.name, facts, width=console.width))
    sfx.play(ctx.audio, "right")
    ui.keys({"": "see today's results"})


def finish_screen(ctx: Context, warm: WarmupResult | None, paragraphs: int | None, exam: str | None = None) -> None:
    ui.clear()
    lines = []
    if warm is not None:
        what = "Extra practice" if warm.extra_practice else "Warm-up"
        lines.append(f"{what}: [good]{warm.correct} correct[/] · [almost]{warm.almost} almost[/] · "
                     f"[bad]{len(warm.to_practise)} to practise[/]")
        if warm.to_practise:
            names = ", ".join(w.de for w in warm.to_practise[:6]) + (" …" if len(warm.to_practise) > 6 else "")
            lines.append(f"[hint]Practise: {ui.escape(names)}[/]")
        if warm.spoken:
            lines.append(f"{icon('mic')} {ui.plural(warm.spoken, 'speaking turn')}")
        for label, drill in (("Verb forms", warm.verbs), ("der / die / das", warm.genders), ("Grammar", warm.grammar)):
            if drill.total:
                lines.append(f"{label}: [good]{drill.right} of {drill.total} right[/]")
    if paragraphs is not None:
        lines.append(f"{icon('book')} {ui.plural(paragraphs, 'new paragraph')} read")
        looked_back = ctx.profile.day(ctx.today).get("reviews", 0)
        if looked_back:
            lines.append(f"{icon('book')} {ui.plural(looked_back, 'paragraph')} looked back at today")
    if exam:
        lines.append(f"{icon('done')} {ui.escape(exam)}")
    if ctx.presence:
        share(ctx)  # the others see it now ("… just finished a warm-up")
        for name, t in ctx.presence.friends_today().items():
            lines.append(f"[magenta]{ui.escape(name)} today: {ui.escape(presence.describe(name, t))}[/]")
    # This activity's time isn't saved until it ends, so add the clock to what today already has.
    minutes = max(1, round((ctx.profile.day(ctx.today).get("seconds", 0) + ui.clock_seconds()) / 60))
    streak = ctx.profile.streak(ctx.today)
    streak_text = f"{icon('fire')} {ui.plural(streak, 'day')} in a row" if streak else "Finish a warm-up or a paragraph to start a streak"
    lines.append(f"{streak_text} · {ui.plural(minutes, 'minute')} practised today")
    tomorrow = date.fromordinal(ctx.today.toordinal() + 1).isoformat()
    due = sum(1 for s in ctx.profile.data["vocab"].values() if s.get("box", 0) >= 1 and s.get("due") and s["due"] <= tomorrow)
    lines.append(f"[hint]Tomorrow: {ui.plural(due, 'word')} to review · about "
                 f"{srs.session_minutes(ctx.settings, ctx.profile.data, date.fromisoformat(tomorrow))} minutes in all[/]")
    console.print(banner(ctx.profile.name, lines, width=console.width,
                         heading=(f"Gut gemacht, {ctx.profile.name}!", f"Well done, {ctx.profile.name}!")))
    ui.keys({"": "back to the menu"})


def _next_grammar(ctx: Context, skills: tuple, count: int = 3) -> list[str]:
    from . import graph
    nodes, states = skills
    return [nodes[n].title for n in graph.frontier(nodes, states, goal_level(ctx.profile))[:count]]


def show_progress(ctx: Context) -> None:
    ui.clear()
    states = ctx.profile.data["vocab"]
    words = ctx.content.words
    ui.title(f"Progress: {ctx.profile.name}")
    boxes = [sum(1 for wid, s in states.items() if wid in words and s.get("box", 0) == b) for b in range(srs.MAX_BOX + 1)]
    right = sum(s.get("right", 0) for s in states.values())
    wrong = sum(s.get("wrong", 0) for s in states.values())
    t = Table(show_header=False, box=None, padding=(0, 2))
    reach = words_in_reach(ctx.content, ctx.profile.data)
    t.add_row("Words so far", f"{len(reach):,} [hint](every paragraph you read adds its key words)[/]")
    t.add_row("Not started yet", f"{len(reach) - sum(boxes[1:]):,}")
    t.add_row("Learning", str(boxes[1] + boxes[2]))
    t.add_row("Learned", f"[good]{sum(boxes[3:])}[/]")
    t.add_row("Answers right", f"{right * 100 // (right + wrong)}%" if right + wrong else "–")
    t.add_row("Days in a row", str(ctx.profile.streak(ctx.today)))
    t.add_row("Today's warm-up size", ui.plural(warmup_size(ctx), "word"))
    learned_paragraphs = sum(c.get("paragraphs_learned", 0) for c in ctx.profile.data["days"].values())
    t.add_row("Paragraphs", f"{len(ctx.profile.data['paragraph_reviews'])} being repeated · "
                            f"[good]{learned_paragraphs} learned for good[/]")
    t.add_row("Irregular verbs", verb_progress(ctx.profile.data["verbs"]))
    t.add_row("der / die / das", gender_progress(ctx.profile.data["genders"]))
    console.print(t)

    narrow = console.width < 70
    books = Table(title="Books", title_justify="left")
    for col in ("#", "Title") + (() if narrow else ("Author", "Level")) + ("Paragraphs read",):
        books.add_column(col)
    for i, b in enumerate(ctx.content.books, 1):
        nxt = ctx.profile.book_state(b.id)["next"]
        read = f"{icon('done')} finished" if b.finished(nxt) else f"{b.parts_read(nxt)} of {b.parts}"
        books.add_row(str(i), b.short_title, *(() if narrow else (b.author, b.level)), read)
    console.print(books)

    recent = sorted(ctx.profile.data["days"].items())[-7:]
    untimed = any("seconds" not in v for _, v in recent)
    days = Table(title="Last 7 practice days", title_justify="left", caption_justify="left",
                 caption="– = time not recorded (older app version)" if untimed else None)
    cols = (("Date", "Words", "Right", "Almost", "New", "Para.", "Min.") if narrow else
            ("Date", "Words", "Correct", "Almost", "New", "Paragraphs", "Minutes"))
    for col in cols:
        days.add_column(col, no_wrap=True)
    for d, v in recent:
        seconds = v.get("seconds")
        days.add_row(date.fromisoformat(d).strftime("%d %b" if narrow else "%a %d %b"), str(v.get("words", 0)),
                     str(v.get("right", 0)), str(v.get("almost", 0)), str(v.get("new", 0)), str(v.get("units", 0)),
                     "–" if seconds is None else ("<1" if 0 < seconds < 30 else str(round(seconds / 60))))
    console.print(days)
    skills = skill_states(ctx.profile, ctx.content, ctx.today)  # worked out once: it takes a moment
    for line in skill_lines(ctx.profile, ctx.content, ctx.today, skills)[:1]:
        console.print(line)
    next_up = _next_grammar(ctx, skills)
    if next_up:
        console.print(f"[hint]Grammar to work on next: {ui.escape(', '.join(next_up))}[/]")
    target = ctx.profile.data.get("target")
    console.print(f"Goal: [bold]{target or 'not set'}[/]" + (f" · topics: {', '.join(goals.topics(ctx.profile.data))}"
                                                           if goals.topics(ctx.profile.data) else ""))
    level = ctx.profile.data.get("placement", {}).get("band")
    if level:
        console.print(f"[hint]Placement ({ctx.profile.data['placement']['date']}): about {level}[/]")
    choice = ui.keys({"": "back", "g": "change my goal and topics", "p": "find my level (placement)"})
    if choice == "g":
        goals.choose(ctx)
    elif choice == "p":
        placement.run(ctx)


def show_journal(ctx: Context) -> None:
    ui.clear()
    books = {b.id: b for b in ctx.content.books}
    entries = [e for e in ctx.profile.read_journal(30) if e.get("task") != "read_aloud"][-10:]
    ui.title("My translations", "the last 10")
    if not entries:
        console.print("[hint]No translations yet.[/]")
    for e in entries:
        print_translation(e, books)
    console.print()
    ui.keys({"": "back"})


def picture_check(ctx: Context) -> None:
    """Show a test picture; if the kid can't see it, use a simpler way to draw pictures on this computer."""
    from . import pictures
    test = pictures.IMAGES_DIR / "test.svg"
    settings = {**ctx.settings, **({"pictures": ctx.profile.data["pictures"]} if ctx.profile.data.get("pictures") else {})}
    console.print("\n[bold]Pictures[/] [hint](exam questions use them)[/]")
    if not pictures.show_row(console, settings, [("", test)]):
        console.print("[hint]Pictures are off here, so the exam shows written descriptions instead.[/]")
        return
    if ui.keys({"y": "I can see a picture (an apple)", "n": "I see strange letters or nothing"}) == "n":
        now = pictures.mode(settings)
        ctx.profile.data["pictures"] = "blocks" if now == "sixel" else "off"
        ctx.profile.save()
        console.print(f"[good]OK: pictures are now drawn {'with blocks' if now == 'sixel' else 'as words'} here.[/] "
                      "[hint](Try the check again to see.)[/]")


def audio_check(ctx: Context) -> None:
    ui.clear()
    ui.title("Speaker & microphone & picture check")
    picture_check(ctx)
    for problem in ctx.audio.problems:
        console.print(f"[warn]• {problem}[/]")
    if not ctx.audio.can_speak:
        ui.keys({"": "back"})
        return
    console.print("You should hear: [de]Hallo! Das ist ein Test.[/]")
    speak_and_compare(ctx, "Hallo! Das ist ein Test.")


MENU = {
    "1": "Today's lesson (warm-up + story + exam practice)",
    "2": "Vocabulary warm-up only",
    "3": "Reading only",
    "4": "Choose a book",
    "5": "My progress",
    "6": "My translations",
    "7": "Test speakers, microphone & pictures",
    "8": "Duel: play against someone on the same Wi-Fi",
    "9": "Exam practice (A2, B1)",
    "q": "Quit",
}
ACTIVITIES = {"1": "doing today's lesson", "2": "doing a warm-up", "3": "reading", "8": "in a duel",
              "9": "practising for an exam"}


def menu(ctx: Context) -> None:
    # osn_first: the profile was created on the OSN route, so the German welcome and placement come now, once
    if ctx.profile.is_new or ctx.profile.data.pop("osn_first", False):
        try:
            welcome(ctx)
        except QuitSession:
            pass  # stopping the welcome (or the speaker test) still asks about German below: it's asked only now
        try:
            ui.clear()
            console.print("Do you already know some German?")
            if ui.keys({"": "no, start from the beginning", "p": "yes: find my level (about 10 minutes)"}) == "p":
                placement.run(ctx)
        except QuitSession:
            pass
    if "target" not in ctx.profile.data:
        try:
            goals.choose(ctx)  # asked once (also for kids from before goals existed)
        except QuitSession:
            pass
    message = ""
    while True:
        ctx.today = date.today()  # the last activity may have run past midnight
        share(ctx, "on the menu")
        ui.clear()
        console.print(banner(ctx.profile.name, facts(ctx), width=console.width))
        for problem in ctx.audio.problems:
            console.print(f"[warn]• {problem}[/]")
        for problem in getattr(ctx.audio, "sharing_problems", []):
            console.print(f"[hint]Wi-Fi sharing is off: {ui.escape(problem)}[/]")
        console.print()
        for key, label in MENU.items():
            console.print(f"  [key]{key}[/]  {label}")
        if message:
            console.print(message)
            message = ""
        choice = ui.ask("Choose:").lower()  # q / Ctrl+C here leaves the app
        ctx.today = date.today()  # after the wait: the menu may have been left open overnight
        ui.start_clock()
        ctx.step = ""
        if ctx.presence and choice in ACTIVITIES:
            ctx.presence.set_status(ACTIVITIES[choice])
        try:
            if choice == "1":
                # A kid who left in the middle carries on with the part they were in (today's bookmark).
                step = (resume.today(ctx) or {}).get("lesson")
                warmup_done = bool(ctx.profile.day(ctx.today).get("warmups")) and not resume.part(ctx, "warmup")
                warm = paragraphs = None
                if step in (None, "warmup") and not (step and warmup_done):
                    resume.set_part(ctx, "lesson", "warmup")
                    ctx.profile.save()
                    ctx.step = "Today 1/3 · "
                    phrasecards.run_due(ctx)  # gap cards from yesterday's writing, if there are any
                    warm = run_warmup(ctx)
                    share(ctx)  # the warm-up is done: the others hear it before the reading starts
                elif step == "warmup" and (resume.part(ctx, "extras") is not None
                                           or resume.part(ctx, "repeats") is not None):
                    ctx.step = "Today 1/3 · "
                    finish_extras(ctx)  # stopped in the verbs, der/die/das, grammar or repeats: the rest of them
                if step != "exam":
                    resume.set_part(ctx, "lesson", "reading")
                    ctx.profile.save()
                    ctx.step = "Today 2/3 · "
                    paragraphs = run_reading(ctx)
                    share(ctx)
                resume.set_part(ctx, "lesson", "exam")
                ctx.profile.save()
                ctx.step = "Today 3/3 · "
                exam = exam_practice.run_daily(ctx)
                resume.clear(ctx, "lesson")
                ctx.profile.save()
                celebrate(ctx)
                finish_screen(ctx, warm, paragraphs, exam)
            elif choice == "2":
                warm = run_warmup(ctx)
                if warm:
                    finish_screen(ctx, warm, None)
                else:
                    ui.keys({"": "back"})
            elif choice == "3":
                finish_screen(ctx, None, run_reading(ctx))
            elif choice == "4":
                ui.clear()
                message = choose_book(ctx)
            elif choice == "5":
                show_progress(ctx)
            elif choice == "6":
                show_journal(ctx)
            elif choice == "7":
                audio_check(ctx)
            elif choice == "8":
                duel.menu(ctx)
            elif choice == "9":
                exam_practice.menu(ctx)
            elif choice:
                numbers = [k for k in MENU if k.isdigit()]
                message = (f"[warn]'{ui.escape(choice)}' isn't an option. "
                           f"Pick {numbers[0]}–{numbers[-1]}, or q to quit.[/]")
        except (QuitSession, KeyboardInterrupt):  # Ctrl+C in the middle of an activity stops just that activity
            message = "[hint]Stopped. Your progress is saved.[/]"
        finally:
            if choice in ("1", "2", "3"):
                ctx.profile.add_time(ctx.today, ui.clock_seconds())
        ctx.profile.save()


class _Background:
    """Runs fn on another thread right away; result() waits for it. A daemon thread: quitting never waits."""

    def __init__(self, fn: Callable):
        self._value, self._error = None, None
        self._thread = threading.Thread(target=self._run, args=(fn,), daemon=True)
        self._thread.start()

    def _run(self, fn: Callable) -> None:
        try:
            self._value = fn()
        except BaseException as exc:  # handed to whoever asks for the result
            self._error = exc

    def result(self):
        self._thread.join()
        if self._error is not None:
            raise self._error
        return self._value


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="gtutor", description="Offline German tutor")
    parser.add_argument("--profile", help="student name (skips the chooser)")
    parser.add_argument("--no-audio", action="store_true", help="run without speech or microphone")
    parser.add_argument("command", nargs="?", choices=["update", "report", "host", "join"],
                        help="update: download the latest app, words and books; "
                             "report: every kid's progress on one screen (for parents); "
                             "host / join ADDRESS: a duel with someone on the same Wi-Fi")
    parser.add_argument("address", nargs="?", help="join: the host's address, as its screen shows it")
    parser.add_argument("--port", type=int, default=lan.PORT, help=argparse.SUPPRESS)
    parser.add_argument("--latest", action="store_true",
                        help="update to the latest app, words and books first, then start")
    parser.add_argument("--osn-preview", action="store_true",
                        help="open the OSN classes even before they are released (for teachers; saves nothing)")
    args = parser.parse_args(argv)
    if args.command == "join" and not args.address:
        parser.error("join needs the host's address, e.g. gtutor join 192.168.1.23")
    return args


@dataclass
class _Run:
    """What one run of the app has open, so that main() can close it all the same way however the class ended."""
    chosen: str = "gtutor"
    profile: Profile | None = None
    ctx: Context | None = None
    analytics: object = None


def _mark_osn_first(profile: Profile) -> None:
    if profile.is_new:
        profile.data["osn_first"] = True  # the German course still welcomes this kid later
        profile.save()


def _run_chinese(args, settings: dict, loading: _Background, run: _Run) -> None:
    voice = _Background(lambda: Audio(zh_settings(settings), enabled=not args.no_audio))  # while the name is typed
    run.profile = profile = choose_profile(args.profile, texts=ZH_PROFILE_TEXTS)
    content = loading.result()
    run.analytics = telemetry.begin(profile, settings)
    _mark_osn_first(profile)
    with console.status("Loading the Chinese voice…"):
        audio = voice.result()
    ui.BUZZ[0] = lambda: sfx.play(audio, "buzz", wait=False)
    run.ctx = ctx = Context(settings, content, profile, audio, random.Random(), date.today(), clock=date.today)
    start_sharing(ctx, chinese=True)

    def tell_others() -> None:
        ctx.today = date.today()
        share(ctx, "learning Chinese")

    zh_menu.run(profile, settings, audio, after=tell_others)


def _run_osn(args, settings: dict, run: _Run) -> None:
    """An OSN class: no German voice, welcome, placement, goals or Wi-Fi sharing."""
    preview = args.osn_preview
    run.profile = profile = choose_profile(args.profile, texts=OSN_PROFILE_TEXTS, save_new=not preview)
    if not preview:  # a teacher preview writes nothing: no analytics either
        run.analytics = telemetry.begin(profile, settings)
        _mark_osn_first(profile)
    osn_menu.run(run.chosen, profile, settings, preview)


def _run_german(args, settings: dict, loading: _Background, run: _Run) -> None:
    voice = _Background(lambda: Audio(settings, enabled=not args.no_audio))  # loads while the name is typed
    run.profile = profile = choose_profile(args.profile)
    content = loading.result()
    if content.problems and settings.get("show_content_problems"):  # for the teacher; kids don't need it
        console.print(f"[warn]{len(content.problems)} content problem(s). "
                      "Run tools/validate_content.py for details.[/]")
    run.analytics = telemetry.begin(profile, settings)
    with console.status("Waking up Fritz (loading the German voice)…"):
        audio = voice.result()
    ui.BUZZ[0] = lambda: sfx.play(audio, "buzz", wait=False)
    run.ctx = ctx = Context(settings, content, profile, audio, random.Random(), date.today(), clock=date.today)
    start_sharing(ctx)
    if args.command == "host":
        duel.run_host(ctx, args.port)
    elif args.command == "join":
        duel.run_join(ctx, args.address, args.port)
    else:
        menu(ctx)


def _close(args, run: _Run) -> None:
    """Keep what was heard and saved, whichever way the class ended."""
    osn = run.chosen in OSN_SUBJECTS.values()
    if run.ctx is not None and run.ctx.presence:
        # Keep what was heard (other kids, their results, challenges) even when quitting straight away.
        friends, addresses, challenges = run.ctx.presence.keep()
        run.ctx.profile.data.update(friends=friends, friend_addresses=addresses, challenges=challenges)
        run.ctx.presence.stop()
    if run.profile and not (osn and args.osn_preview):  # an OSN preview saves nothing
        run.profile.save()
    if run.analytics:
        run.analytics.end()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.command == "update":
        from .update import run_update
        return run_update()
    if args.latest:
        from .update import start_latest
        code = start_latest(sys.argv[1:] if argv is None else list(argv))
        if code is not None:
            return code
    if args.command == "report":
        return run_report(args.profile)

    settings = load_settings()
    lan.set_code(settings.get("wifi_code"))
    if not (sys.stdin and sys.stdin.isatty()):  # PowerShell ISE, Git Bash's old console, a pipe: no key-by-key input
        console.print("[warn]This isn't a normal terminal window, so blocking pasted answers won't work here and some "
                      "keys may act oddly. For the real thing, open Windows Terminal (or PowerShell) and type gtutor.[/]")
    loading = _Background(load_content_cached)  # the German word bank takes a few seconds: it loads while the kid chooses
    run = _Run()
    unlock = ui.lock_console()
    try:
        if not args.profile and not args.command:
            run.chosen = choose_class(args.osn_preview)
        if run.chosen == "chinese":
            _run_chinese(args, settings, loading, run)
        elif run.chosen != "gtutor":
            _run_osn(args, settings, run)
        else:
            _run_german(args, settings, loading, run)
    except (KeyboardInterrupt, QuitSession):
        pass
    except Exception:  # a bug or a broken computer part: keep the progress, tell the kid calmly, log the details
        crash_note(indonesian=run.chosen in OSN_SUBJECTS.values())
    finally:
        unlock()
        _close(args, run)
        if run.chosen in OSN_SUBJECTS.values():
            console.print("\n[bold cyan]Sampai jumpa![/]")
        elif run.chosen == "chinese":
            console.print("\n[bold cyan]再见![/] [green]Bye![/]")
        else:
            console.print("\n[bold cyan]Tschüss![/] [green]Bye![/]")
    return 0
