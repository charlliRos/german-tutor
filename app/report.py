"""`gtutor report`: every kid's practice, words, books and translations on one screen, for the parent.

Only reads the profiles, never changes them.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import srs, ui
from .content import Book, Content, load_content, words_in_reach
from .genders import gender_progress
from .verbs import verb_progress
from .profile import Profile
from .ui import console, icon

CALENDAR_WEEKS = 4
HARD_WORDS = 10
TRANSLATIONS = 5
NOT_RECORDED = "time not recorded yet"


def print_translation(entry: dict, books: dict[str, Book], who: str = "You") -> None:
    book = books.get(entry["book"])
    to_english = entry["task"] == "de2en"
    when = datetime.fromisoformat(entry["date"]).strftime("%a %d %b %H:%M")
    grade = ("not a real try (pasted)" if entry.get("caught")
             else "skipped" if entry.get("skipped") else entry.get("self_grade", ""))
    part = f"paragraph {entry['unit']}" + (", one sentence" if entry.get("reference") else "")
    console.print(f"\n[bold]{when}[/]  {ui.escape(book.short_title if book else entry['book'])} · "
                  f"{part} · {'German → English' if to_english else 'English → German'} · "
                  f"[note]{grade}[/]")
    # Labels in their own column, so long texts wrap under the text and not under the label.
    grid = Table.grid(padding=(0, 1))
    grid.add_column(style="bold", no_wrap=True)
    grid.add_column()
    grid.add_row(f"  {ui.escape(who)}:", Text(entry.get("answer") or "(nothing written)", style="magenta"))
    unit = next((u for u in book.units if u.kind == "text" and u.part == entry["unit"]), None) if book else None
    if entry.get("reference"):
        grid.add_row("  Reference:", Text(entry["reference"]))
    elif unit:
        grid.add_row("  Reference:", Text(unit.en if to_english else unit.de))
    console.print(grid)


def _when(day: date | None, today: date, short: bool = False) -> str:
    if day is None:
        return "[warn]never[/]"
    ago = (today - day).days
    if ago == 0:
        return "today"
    if ago == 1:
        return "yesterday"
    return f"{ago} days ago" if short else f"{day.strftime('%a %d %b')} ({ago} days ago)"


def _last_practised(profile: Profile) -> date | None:
    days = [d for d, c in profile.data["days"].items() if Profile.practised(c)]
    return date.fromisoformat(max(days)) if days else None


def _duration(seconds: int) -> str:
    minutes = round(seconds / 60)
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def _period(profile: Profile, today: date, length: int) -> tuple[str, str]:
    """(practice days, practice time) for the last `length` days, today included."""
    first = today - timedelta(days=length - 1)
    days = {d: c for d, c in profile.data["days"].items() if d >= first.isoformat()}
    practised = sum(1 for c in days.values() if Profile.practised(c))
    timed = sorted(d for d, c in profile.data["days"].items() if "seconds" in c)
    if not timed:
        time = NOT_RECORDED
    else:
        time = _duration(sum(c.get("seconds", 0) for c in days.values()))
        if timed[0] > first.isoformat():  # recording started inside this period
            time += f" (recorded since {date.fromisoformat(timed[0]).strftime('%d %b')})"
    return f"{practised} of {length} days", time


def _calendar(profile: Profile, today: date) -> Table:
    """The last few weeks, Monday to Sunday, one mark per day."""
    start = today - timedelta(days=today.weekday() + 7 * (CALENDAR_WEEKS - 1))
    weekdays = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
    grid = Table.grid(padding=(0, 1))
    for _ in weekdays:
        grid.add_column(justify="center", no_wrap=True)
    grid.add_row(*(f"[hint]{n}[/]" for n in weekdays))
    for week in range(CALENDAR_WEEKS):
        cells = []
        for weekday in range(7):
            day = start + timedelta(days=7 * week + weekday)
            if day > today:
                cells.append("")
            elif Profile.practised(profile.data["days"].get(day.isoformat(), {})):
                cells.append(f"[good]{icon('day')}[/]")
            else:
                cells.append(f"[hint]{icon('no_day')}[/]")
        grid.add_row(*cells)
    return grid


def _word_counts(profile: Profile, content: Content) -> tuple[int, int, int]:
    """(learning, learned, not started), the same split as the kid's "My progress" screen."""
    boxes = [s.get("box", 0) for wid, s in profile.data["vocab"].items() if wid in content.words]
    learning = sum(1 for b in boxes if 1 <= b < srs.LEARNED_BOX)
    learned = sum(1 for b in boxes if b >= srs.LEARNED_BOX)
    return learning, learned, len(words_in_reach(content, profile.data)) - learning - learned


def _overview(profiles: list[Profile], content: Content, today: date) -> Table:
    narrow = console.width < 100  # then only the practice columns, so nothing is cut off
    t = Table(title="Overview · last 7 days", title_justify="left")
    t.add_column("Kid", no_wrap=True, max_width=12 if narrow else 16, overflow="ellipsis")
    chinese = any(p.chinese_days() for p in profiles)
    columns = ("Last practised", "Practised", "Time") + (() if narrow else ("In a row", "Learned"))
    if chinese:
        columns += ("Chinese",) + (() if narrow else ("Chinese in a row",))
        t.caption, t.caption_justify = "Chinese: days with a finished lesson. Last practised is either class; the rest is German.", "left"
    for col in columns:
        t.add_column(col, no_wrap=True)
    for p in profiles:
        days, time = _period(p, today, 7)
        last = [d for d in (_last_practised(p), *map(date.fromisoformat, p.chinese_days())) if d]  # either class
        row = [f"[bold]{ui.escape(p.name)}[/]", _when(max(last, default=None), today, short=narrow), days,
               "–" if time == NOT_RECORDED else time.split(" (")[0]]
        if not narrow:
            row += [ui.plural(p.streak(today), "day"), f"{_word_counts(p, content)[1]} words"]
        if chinese:
            first = (today - timedelta(days=6)).isoformat()
            row.append(f"{sum(1 for d in p.chinese_days() if first <= d <= today.isoformat())} of 7 days")
            if not narrow:
                row.append(ui.plural(p.chinese_streak(today), "day"))
        t.add_row(*row)
    return t


def _summary(profile: Profile, content: Content, today: date) -> Table:
    states = [s for wid, s in profile.data["vocab"].items() if wid in content.words]
    right = sum(s.get("right", 0) for s in states)
    wrong = sum(s.get("wrong", 0) for s in states)
    learning, learned, not_started = _word_counts(profile, content)

    t = Table(show_header=False, box=None, padding=(0, 2))
    t.add_column(no_wrap=True)
    t.add_column()
    t.add_row("Last practised", _when(_last_practised(profile), today))
    for length in (7, 30):
        days, time = _period(profile, today, length)
        t.add_row(f"Last {length} days", f"{days} · {time}")
    t.add_row(f"Last {CALENDAR_WEEKS} weeks", _calendar(profile, today))
    t.add_row("", f"[good]{icon('day')}[/] = finished a warm-up or a paragraph")
    t.add_row("", f"[hint]{icon('no_day')}[/] = no practice")
    t.add_row("Days in a row", str(profile.streak(today)))
    t.add_row("Words", f"{learning} learning · [good]{learned} learned[/] · {not_started:,} not started")
    t.add_row("Answers right", f"{right * 100 // (right + wrong)}%" if right + wrong else "–")
    caught = _days_total(profile, today, 30, "caught")
    if caught:
        t.add_row("[warn]Cheating caught[/]", f"[warn]{caught}× in the last 30 days[/] "
                  "[hint](pasted answers: redone on the spot and repeated extra)[/]")

    books = {b.id: b for b in content.books}
    finished = [b for b in content.books if b.id in profile.data["books"] and b.finished(profile.book_state(b.id)["next"])]
    current = books.get(profile.data.get("current_book"))
    if current:
        nxt = profile.book_state(current.id)["next"]
        reading = f"{ui.escape(current.short_title)}: {current.parts_read(nxt)} of {current.parts} paragraphs read"
    else:
        reading = "not started"
    t.add_row("Reading", reading + (f" · {ui.plural(len(finished), 'book')} finished" if finished else ""))
    for n, line in enumerate(_exam_lines(profile)):
        t.add_row("Exam practice" if n == 0 else "", line)
    return t


def _exam_lines(profile: Profile) -> list[str]:
    """One line per practice exam tried: best score per skill against the pass mark (60%)."""
    from .exams import SKILLS, load_exams, passed
    done = profile.data.get("exams", {})
    lines = []
    for exam in load_exams()[0]:
        if exam.id not in done:
            continue
        parts = []
        for skill, name in SKILLS.items():
            results = [done[exam.id][p.id] for p in exam.skill_parts(skill) if p.id in done[exam.id]]
            if not results:
                continue
            best, total = sum(r["best"] for r in results), sum(r["max"] for r in results)
            if skill == "writing":
                parts.append(f"{name}: {len(results)} task(s) done")
                continue
            complete = len(results) == len(exam.skill_parts(skill))
            mark = "[good]pass[/]" if complete and passed(best, total) else "" if not complete else "[almost]not yet[/]"
            parts.append(f"{name} {best}/{total}" + (f" {mark}" if mark else " (some parts)"))
        lines.append(f"{exam.level} {ui.escape(exam.title)}: " + " · ".join(parts))
    return lines


def _days_total(profile: Profile, today: date, length: int, key: str) -> int:
    first = (today - timedelta(days=length - 1)).isoformat()
    return sum(c.get(key, 0) for d, c in profile.data["days"].items() if d >= first)


def _repetition(profile: Profile, content: Content, today: date) -> Table:
    """Is the repetition working? Look backs done, listen-and-type scores, paragraphs still being repeated."""
    t = Table(title=f"{ui.escape(profile.name)}'s repetition", title_justify="left", show_header=False,
              box=None, padding=(0, 2))
    t.add_column(no_wrap=True)
    t.add_column()
    for length in (7, 30):
        done = _days_total(profile, today, length, "reviews")
        missed = _days_total(profile, today, length, "reviews_missed")
        t.add_row(f"Look backs, last {length} days",
                  f"{done} · [good]{done - missed} counted[/]" + (f" · [warn]{missed} need work[/]" if missed else "")
                  if done else "[hint]none[/]")
    shadowed = _days_total(profile, today, 30, "shadowed")
    t.add_row("Shadowing, last 30 days", ui.plural(shadowed, "sentence") + " said after the voice"
              if shadowed else "[hint]none yet[/]")
    typed = _days_total(profile, today, 30, "dictations")
    t.add_row("Listen and type, last 30 days",
              f"{ui.plural(typed, 'sentence')} · {_days_total(profile, today, 30, 'dictation_pct') // typed}% "
              "of words right on average" if typed else "[hint]none yet[/]")
    items = profile.data["paragraph_reviews"].values()
    due = sum(1 for i in items if i["sessions_left"] > 0 or (i["due_days"] and i["due_days"][0] <= today.isoformat()))
    learned = sum(c.get("paragraphs_learned", 0) for c in profile.data["days"].values())
    t.add_row("Paragraphs", f"{len(items)} being repeated ({due} due now) · [good]{learned} learned for good[/]")
    right, done = (_days_total(profile, today, 30, k) for k in ("verbs_right", "verbs"))
    t.add_row("Irregular verbs", verb_progress(profile.data["verbs"])
              + (f" · {right * 100 // done}% right in the last 30 days" if done else ""))
    right, done = (_days_total(profile, today, 30, k) for k in ("genders_right", "genders"))
    t.add_row("der / die / das", gender_progress(profile.data["genders"])
              + (f" · {right * 100 // done}% right in the last 30 days" if done else ""))
    right, done = (_days_total(profile, today, 30, k) for k in ("grammar_right", "grammar"))
    t.add_row("Grammar, last 30 days", f"{ui.plural(done, 'question')} · {right * 100 // done}% right"
              if done else "[hint]none yet[/]")
    heard, spoken = (_days_total(profile, today, 30, k) for k in ("speaking_heard", "speaking"))
    if spoken:
        t.add_row("Speaking, last 30 days", f"{ui.plural(spoken, 'turn')} · {heard * 100 // spoken}% heard by the "
                  "speech check" + (" [warn](low: are they really speaking?)[/]" if heard * 2 < spoken else ""))
    books = {b.id: b for b in content.books}
    struggling = [i for i in items if i.get("last_ok") is False and i["book"] in books]
    struggling.sort(key=lambda i: -i.get("misses", 0))
    for i in struggling[:5]:
        book = books[i["book"]]
        unit = next((u for u in book.units if u.n == i["n"]), None)
        t.add_row("[warn]Needs work[/]" if i is struggling[0] else "",
                  f"{ui.escape(book.short_title)} · paragraph {unit.part if unit else i['n']} "
                  f"[hint](missed {ui.plural(i.get('misses', 1), 'time')})[/]")
    return t


def _hard_words(profile: Profile, content: Content) -> Table | None:
    """Words still being learned, most missed first (words learned since then are left out)."""
    missed = [(content.words[wid], s) for wid, s in profile.data["vocab"].items()
              if wid in content.words and s.get("wrong", 0) and s.get("box", 0) < srs.LEARNED_BOX]
    if not missed:
        return None
    missed.sort(key=lambda ws: (-ws[1]["wrong"], ws[1].get("right", 0)))
    t = Table(title=f"{ui.escape(profile.name)}'s trickiest words (still learning)", title_justify="left")
    for col in ("German", "English", "Missed", "Right"):
        t.add_column(col)
    t.add_column("")
    for word, s in missed[:HARD_WORDS]:
        note = ("hook: " + profile.data["hooks"][word.id] if word.id in profile.data.get("hooks", {}) else "")
        t.add_row(Text(word.de, style="de"), Text(", ".join(word.en[:2]), style="en"),
                  str(s["wrong"]), str(s.get("right", 0)), Text(note, style="hint"))
    return t


CLAIMS_SHOWN = 8


def claim_lines(profile: Profile, content: Content) -> list[str]:
    """Answers this kid said were right and nobody has reviewed yet (tools/review_claims.py)."""
    from .claims import collect
    open_claims = collect([profile])
    if not open_claims:
        return []
    lines = [f"[bold]Answers {ui.escape(profile.name)} said were right[/] [hint](review them with: "
             "python tools/review_claims.py; accepted ones count for everyone from then on)[/]"]
    for c in open_claims[:CLAIMS_SHOWN]:
        if c.item.startswith("zh:"):  # Chinese writing: "zh:<characters>:<pinyin>"
            word = c.item.split(":")[1]
            asked = f"write {word}" if c.task == "write" else f"write the sentence with {word}"
        elif c.item.startswith("zh."):  # Chinese grammar: "zh.<point id>"
            from .zh import quiz
            titles = {p["id"]: p["title"] for p in quiz.content("grammar")}
            asked = f"Chinese grammar: {titles.get(c.item[3:], c.item)}"
        elif c.kind == "grammar":  # "<word>|grammar.<kind>": the word's German and the kind of question
            wid, kind = c.item.split("|grammar.", 1)
            w = content.words.get(wid)
            asked = f"{w.de if w else wid} · grammar: {kind}"
        elif c.kind == "verb":  # "gehen|past" → "gehen (past)"
            inf, form = c.item.split("|", 1)
            asked = f"{inf} ({form})"
        else:
            w = content.words.get(c.item)
            asked = (", ".join(w.en[:2]) if c.task == "en2de" else w.de) if w else c.item
        lines.append(f"  {ui.escape(asked)} → [de]{ui.escape(c.response)}[/]" + (f"  [hint]({c.count}×)[/]" if c.count > 1 else ""))
    if len(open_claims) > CLAIMS_SHOWN:
        lines.append(f"  [hint]… and {len(open_claims) - CLAIMS_SHOWN} more[/]")
    return lines + [""]


def goal_level(profile: Profile) -> str:
    return profile.data.get("target") or profile.data.get("placement", {}).get("band") or "A2"


def readiness_bar(value: float, width: int = 20) -> str:
    filled = round(value * width)
    full, empty = ("█", "░") if ui.FANCY else ("#", "-")
    return full * filled + empty * (width - filled)


def skill_states(profile: Profile, content: Content, today: date) -> tuple:
    """(skill graph, how well the kid knows each node), from the boxes and the whole answer log."""
    from . import attempts, graph
    from .exams import load_exams
    nodes = graph.build(content, load_exams()[0])
    return nodes, graph.mastery(nodes, profile.data["vocab"], attempts.read(profile), today)


def skill_lines(profile: Profile, content: Content, today: date, skills: tuple | None = None) -> list[str]:
    """Readiness for the kid's goal level, and "why stuck" for every skill that doesn't move (skill graph)."""
    from . import graph
    nodes, states = skills or skill_states(profile, content, today)
    level = goal_level(profile)
    ready = graph.readiness(nodes, states, level)
    parts = " · ".join(f"{label} {round(100 * ready[key])}%" if ready[key] is not None else f"{label} not enough data yet"
                       for key, label in (("vocab", "words"), ("grammar", "grammar"), ("exam", "exam tasks")))
    lines = [f"[bold]Ready for {level}:[/] {readiness_bar(ready['total'])} {round(100 * ready['total'])}%  [hint]{parts}[/]"]
    for block in graph.stuck(nodes, states, profile.data, today):
        node, st = block["node"], block["state"]
        lines.append(f"[warn]Stuck: {ui.escape(node.title)} ({node.level})[/]  {round(100 * st.mastery)}% after "
                     f"{st.answers} answers" + (" · fading" if st.state == "rusty" else ""))
        if block["because"]:
            pre, pst = block["because"]
            lines.append(f"  because: {ui.escape(pre.title)} is at {round(100 * pst.mastery)}% (not solid yet)")
        for vnode, vst in block["leeches"]:
            lines.append(f"  and: {len(vst.leeches)} words keep slipping in {ui.escape(vnode.title)}")
        lines.append(f"  time: {block['days_a_week']} practice days last week, about {block['minutes']} min each")
        lines.append(f"  try: {ui.escape(graph.suggestion(block))}")
    return lines + [""]


OSN_SUBJECTS = ("biologi", "kimia")
OSN_EXAMS_SHOWN = 3
OSN_TARGET = 70  # % of the practice exam's points, unless settings["osn_target"] says otherwise
OSN_DAYS = 7


def osn_subjects(names=OSN_SUBJECTS) -> dict:
    """The OSN classes whose content loads (a syllabus with atoms); a broken class is left out, never raised."""
    from .osn import content as osn_content
    subjects = {}
    for name in names:
        try:
            subj = osn_content.load_subject(name, root=osn_content.OSN_DIR)
        except Exception:  # noqa: BLE001 - a broken class must not stop the parent's report
            continue
        if subj.atoms:
            subjects[name] = subj
    return subjects


def _has_osn(profile: Profile) -> bool:
    return any(isinstance(st, dict) and (st.get("atoms") or st.get("exams"))
               for st in (profile.data.get("osn") or {}).values())


def osn_minutes(profile: Profile, subject: str, today: date) -> list[tuple[date, int]]:
    """Minutes a day in this OSN class for the last 7 days (oldest first, today last), added up from the
    osn_session records (lesson and practice exam) in the kid's local telemetry log; a damaged line is skipped."""
    from .telemetry import telemetry_path
    first = today - timedelta(days=OSN_DAYS - 1)
    minutes = {first + timedelta(days=n): 0.0 for n in range(OSN_DAYS)}
    try:
        lines = telemetry_path(profile).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = []
    for line in lines:
        try:
            event = json.loads(line)
            if event.get("type") != "osn_session" or event.get("subject") != subject:
                continue
            day = datetime.fromisoformat(event["at"]).astimezone().date()
            value = float(event.get("minutes", 0))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
        if day in minutes:
            minutes[day] += value
    return [(day, round(value)) for day, value in minutes.items()]


def osn_lines(profile: Profile, subjects: dict, today: date | None = None, settings: dict | None = None) -> list[str]:
    """The OSN classes this kid has started: K atoms learned (box 3 or more) of all K atoms, the last 3
    practice-exam scores against the target (settings["osn_target"], 70% by default), minutes a day for the
    last 7 days. No OSN data: no lines."""
    if not _has_osn(profile):
        return []
    today = today or date.today()
    if settings is None:
        from .config import load_settings
        settings = load_settings()
    target = settings.get("osn_target", OSN_TARGET)
    lines = []
    for name, st in sorted((profile.data.get("osn") or {}).items()):
        if not isinstance(st, dict) or not (st.get("atoms") or st.get("exams")):
            continue
        subj = subjects.get(name)
        title = subj.title if subj else name
        lines.append(f"[bold]{ui.escape(title if title.upper().startswith('OSN') else 'OSN ' + title)}[/]")
        atoms = st.get("atoms") or {}
        if subj:
            k_atoms = [a for a in subj.atoms.values() if a.level == "K"]
            learned = sum(1 for a in k_atoms if atoms.get(a.id, {}).get("box", 0) >= srs.LEARNED_BOX)
            lines.append(f"  Learned: [good]{learned} of {len(k_atoms)}[/] OSN-K atoms "
                         f"[hint](small facts and skills; learned = box {srs.LEARNED_BOX} or more)[/]")
        else:
            lines.append("  Learned: [hint]the class content can't be read, so this is left out[/]")
        exams = [e for e in st.get("exams") or [] if isinstance(e, dict)
                 and isinstance(e.get("score"), (int, float)) and isinstance(e.get("max"), (int, float)) and e["max"] > 0
                 ][-OSN_EXAMS_SHOWN:]
        if exams:
            parts = []
            for e in exams:
                pct = round(100 * e["score"] / e["max"])
                mark = "[good]on target[/]" if pct >= target else "[almost]below[/]"
                try:
                    when = date.fromisoformat(e.get("date", "")).strftime("%d %b")
                except (TypeError, ValueError):
                    when = "?"
                parts.append(f"{when} {e['score']:g}/{e['max']:g} = {pct}% {mark}")
            lines.append(f"  Practice exams (target {target}%): " + " · ".join(parts))
        else:
            lines.append(f"  Practice exams (target {target}%): [hint]none yet[/]")
        days = osn_minutes(profile, name, today)
        lines.append(f"  Minutes a day, last {OSN_DAYS} days: "
                     + " · ".join(f"{'today' if d == today else d.strftime('%a')} {m}" for d, m in days))
    return lines + [""] if lines else []


def zh_lines(profile: Profile, today: date) -> list[str]:
    """The Chinese class, for a kid who has started it: words per level, days, grammar, stories, exams."""
    zh = profile.data.get("zh")
    if not isinstance(zh, dict) or not (zh.get("words") or zh.get("exams") or zh.get("stories") or zh.get("flags") or zh.get("grammar")):
        return []
    from .zh import flags, lesson, words
    lines = ["[bold]Chinese[/]"]
    states, everything = zh.get("words") or {}, words.load()
    for level in sorted({w.level for w in everything}):
        ids = [w.id for w in everything if w.level == level]
        started = sum(1 for i in ids if i in states)
        if started:
            learned = sum(1 for i in ids if states.get(i, {}).get("box", 0) >= srs.LEARNED_BOX)
            lines.append(f"  HSK {level} words: {started} of {len(ids)} started, [good]{learned} learned[/]")
    days = zh.get("days") or {}
    week = [(today - timedelta(days=n)).isoformat() for n in range(7)]
    finished = sum(1 for d in week if days.get(d, {}).get("done"))
    answered = sum(days.get(d, {}).get("answered", 0) for d in week)
    right = sum(days.get(d, {}).get("right", 0) for d in week)
    lines.append(f"  Last 7 days: {finished} lessons finished, {right} of {answered} words right the first time · "
                 f"days in a row: {lesson.streak(profile, today)}")
    lines.append(f"  Stories read: {len(zh.get('stories') or {})} · grammar points studied: {len(zh.get('grammar') or {})}")
    exams = zh.get("exams") or {}
    if exams:
        lines.append("  Best practice-exam scores (60% passes): "
                     + " · ".join(f"{escape_exam(k)} {v}%" for k, v in sorted(exams.items())))
    marked = flags.live(profile)
    if marked:
        lines.append(f"  [warn]Marked 'this looks wrong': {len(marked)}[/]")
        for f in marked:
            note = f" — [bold]{ui.escape(f['note'])}[/]" if f["note"] else ""
            lines.append(f"    {f['date']} {f['where']}{note}\n      [hint]{ui.escape(f['text'])}[/]")
    return lines + [""]


def escape_exam(exam_id: str) -> str:
    """'e2-mock3' -> 'HSK 2 no. 3'."""
    level, _, number = exam_id.partition("-mock")
    return ui.escape(f"HSK {level.lstrip('e')} no. {number or 1}")


def _report(profile: Profile, content: Content, today: date, subjects: dict | None = None,
            settings: dict | None = None) -> None:
    name = ui.escape(profile.name)
    console.print(Panel(Text(profile.name, style="bold", justify="center"), border_style="magenta"))
    console.print(_summary(profile, content, today))
    console.print()
    console.print(_repetition(profile, content, today))
    console.print()
    for line in osn_lines(profile, subjects or {}, today, settings):
        console.print(line)
    for line in zh_lines(profile, today):
        console.print(line)
    for line in skill_lines(profile, content, today):
        console.print(line)
    for line in claim_lines(profile, content):
        console.print(line)
    hard = _hard_words(profile, content)
    if hard:
        console.print(hard)
    elif any(s.get("seen", 0) for s in profile.data["vocab"].values()):
        console.print(f"[hint]{name} has no tricky words right now.[/]")
    else:
        console.print(f"[hint]{name} hasn't practised any words yet.[/]")

    entries = [e for e in profile.read_journal(None) if e.get("task") != "read_aloud"][-TRANSLATIONS:]
    console.print(f"\n[bold]{name}'s last {TRANSLATIONS} translations[/] "
                  "[hint](the grade is the one they gave themselves)[/]")
    if not entries:
        console.print("[hint]No translations yet.[/]")
    books = {b.id: b for b in content.books}
    for e in entries:
        print_translation(e, books, who=profile.name)
    console.print()


def run_report(name: str | None = None) -> int:
    damaged: list = []
    everyone = sorted(Profile.list_all(damaged), key=lambda p: p.name.casefold())
    for path in damaged:
        console.print(f"[warn]Can't read {ui.escape(str(path))} (damaged file), so it's left out.[/]")
    profiles = [p for p in everyone if p.name.casefold() == name.strip().casefold()] if name else everyone
    if not profiles:
        if not everyone:
            console.print("[warn]No profiles yet.[/]")
        else:
            names = ", ".join(ui.escape(p.name) for p in everyone)
            console.print(f"[warn]No profile called {ui.escape(name or '')}.[/] Profiles: {names}")
        return 1
    content = load_content()
    today = date.today()
    console.print(f"[bold]Progress report[/] · {today.strftime('%a %d %b %Y')}\n")
    console.print(_overview(profiles, content, today))
    console.print()
    subjects, settings = {}, {}
    if any(_has_osn(p) for p in profiles):  # German-only kids: no OSN content is read at all
        from .config import load_settings
        subjects, settings = osn_subjects(), load_settings()
    for profile in profiles:
        _report(profile, content, today, subjects, settings)
    return 0
