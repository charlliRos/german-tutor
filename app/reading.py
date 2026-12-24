"""Daily reading: the next paragraph of a classic in 3 rounds, then a look back at earlier paragraphs.

Learning is repetition. A new paragraph is translated, read out loud and translated back. After it,
each session looks back at earlier paragraphs: every paragraph comes back in each of the next
REVIEW_SESSIONS sessions (session 3 repeats sessions 1 and 2) AND on REVIEW_DAYS after it was learned.
A look back marked "needs work" (or skipped) doesn't count, so it comes back next session.
"""
from __future__ import annotations

import difflib
from datetime import datetime, timedelta

from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import attempts, coverage, resume, sfx, ui
from .answers import normalize
from .config import DEFAULTS
from .content import Book, Unit, balance_quotes, sentences
from .speaking import hear, speak_and_compare, take_diagnostics
from .ui import QuitSession, console, icon

SELF_GRADES = {"1": "needs work", "2": "mostly right", "3": "nailed it"}
NEEDS_WORK = SELF_GRADES["1"]
REVIEW_SESSIONS = 2
REVIEW_DAYS = (1, 3, 7, 16, 35)  # the same ladder as the words
CAUGHT_EXTRA_SESSIONS = 2  # pasted answers: the paragraph comes back in this many more sessions


def book_coverage(ctx, book: Book) -> coverage.Coverage | None:
    return coverage.book_coverage(ctx.content, ctx.profile.data["vocab"], book, ctx.profile.book_state(book.id)["next"])


def started(ctx, book: Book) -> bool:
    return ctx.profile.book_state(book.id)["next"] > 1


def current_book(ctx) -> Book | None:
    """The chosen book, or the next one that still has unread paragraphs. Without a chosen book, the first one
    whose words the kid mostly knows (the graded readers come first)."""
    books = ctx.content.books
    ids = [b.id for b in books]
    chosen = ctx.profile.data["current_book"] in ids
    start = ids.index(ctx.profile.data["current_book"]) if chosen else 0
    unread = [b for b in books[start:] + books[:start] if b.next_unit(ctx.profile.book_state(b.id)["next"]) is not None]
    if chosen or not unread:
        return unread[0] if unread else None
    return next((b for b in unread if started(ctx, b) or (c := book_coverage(ctx, b)) is None or c.state != "locked"),
                unread[0])


def choose_book(ctx) -> str:
    """Pick the book to read. Returns a short message for the menu ("" if nothing changed)."""
    books = ctx.content.books
    narrow = console.width < 70
    ui.title("Choose a book")
    table = Table(caption=f"{icon('current')} = reading now", caption_justify="left")
    for col in ("#", "Title") + (() if narrow else ("Author", "Level")) + ("Paragraphs read", "Words you know"):
        table.add_column(col)
    for i, b in enumerate(books, 1):
        nxt = ctx.profile.book_state(b.id)["next"]
        read = f"{icon('done')} finished" if b.finished(nxt) else f"{b.parts_read(nxt)} of {b.parts}"
        mark = f" {icon('current')}" if b.id == ctx.profile.data["current_book"] else ""
        cov = book_coverage(ctx, b)
        known = "" if cov is None else f"{round(100 * cov.share)}%" + (
            "" if cov.state == "open" or started(ctx, b) else " [hint](new words first)[/]" if cov.state == "teach"
            else " [hint](hard for now)[/]")
        table.add_row(str(i), ui.escape(b.short_title) + mark, *(() if narrow else (ui.escape(b.author), b.level)),
                      read, known)
    console.print(table)
    console.print(f"[hint]Reading works best when you know about {round(100 * coverage.OPEN)}% of the words. "
                  "Every word you learn raises the numbers.[/]")
    while True:
        answer = ui.ask("Book number (Enter to keep the current one):")
        if not answer:
            return ""
        if not (answer.isdecimal() and 1 <= int(answer) <= len(books)):
            console.print(f"[warn]'{ui.escape(answer)}' isn't a book number. Pick 1–{len(books)}, "
                          "or press Enter.[/]")
            continue
        book = books[int(answer) - 1]
        state = ctx.profile.book_state(book.id)
        cov = book_coverage(ctx, book)
        if cov and cov.state == "locked" and not started(ctx, book):
            console.print(f"[warn]You know {round(100 * cov.share)}% of the words in {ui.escape(book.short_title)} so far: "
                          f"it will be hard work. The graded readers are a better start.[/]")
            if ui.keys({"": "pick another book", "y": "read it anyway"}) != "y":
                continue
        if book.finished(state["next"]):
            console.print(f"You've already finished {book.short_title}.")
            if ui.keys({"y": "read it again from the start", "": "pick another book"}) != "y":
                continue
            state["next"] = 1
        elif book.parts_read(state["next"]):
            console.print(f"You've read {book.parts_read(state['next'])} of {book.parts} paragraphs "
                          f"of {book.short_title}.")
            if ui.keys({"": "carry on where I stopped", "r": "start again from the beginning"}) == "r":
                if ui.keys({"": "no, carry on where I stopped", "y": "yes, start again from the beginning"}) == "y":
                    state["next"] = 1
        ctx.profile.data["current_book"] = book.id
        ctx.profile.save()
        return f"[good]Now reading: {ui.escape(book.short_title)}[/]"


def _replay_until_enter(ctx, text: str, enter_label: str) -> None:
    options = {"": enter_label}
    if ctx.audio.can_speak:
        options["r"] = "hear the German again"
        options["s"] = "read it out loud myself"
    while (choice := ui.keys(options)) != "":
        if choice == "r":
            hear(ctx, text, slow=False)
        else:
            speak_and_compare(ctx, text, long_text=True)


def _explain(unit: Unit) -> None:
    console.print(ui.english(unit.en, "What it means"))
    if unit.explain_en:
        console.print(Panel(Text(unit.explain_en), title="What's going on", border_style="magenta", padding=(1, 2)))
    if unit.words:
        console.print(ui.key_words(unit.words))


def _self_grade(ctx, german_text: str | None) -> str:
    console.print("How did you do? Compare honestly. This is for you, not a score.")
    options = dict(SELF_GRADES)
    if german_text and ctx.audio.can_speak:
        options["r"] = "hear the German"
    while True:
        choice = ui.keys(options)
        if choice != "r":
            return SELF_GRADES[choice]
        hear(ctx, german_text, slow=False)


def _not_a_try(pastes_before: int, answer: str, reference: str, source: str = "") -> str:
    """Why an answer isn't a real try ('' if it is): only pasting. Every typed answer counts as a serious try,
    however wrong; a miss shows the right answer."""
    if ui.paste_count() > pastes_before:
        return "you pasted text in. Type it yourself!"
    return ""


def _caught(ctx, reason: str) -> None:
    ctx.profile.count(ctx.today, caught=1)  # for the parent's report
    ctx.profile.save()
    sfx.play(ctx.audio, "wrong")
    console.print(f"[bad]{icon('bad')} Not a real try:[/] {ui.escape(reason)}")


def _do_it_again(ctx, what: str) -> None:
    ui.clear()
    ui.title(f"{ctx.step}Once more, properly")
    console.print(Panel(Text.from_markup(
        f"Pasted answers count as skipping, so {what} starts again now.\n"
        f"It also comes back [bold]{CAUGHT_EXTRA_SESSIONS} extra times[/] in the next sessions.\n"
        f"[hint]Don't know something? Type {ui.DONT_KNOW}: that's always OK.[/]"),
        border_style="red", padding=(1, 2)))
    ui.keys({"": "start again"})


def _translate(ctx, book: Book, unit: Unit, direction: str, heading: str, review: bool = False) -> dict:
    """One translation. The journal gets it as soon as it's typed, even if they stop at the self-grade.
    entry["caught"] says why, if it wasn't a real try (pasted).
    A new paragraph's "prove it" isn't run here: entry["prove"] holds it for after the round is bookmarked."""
    to_english = direction == "de2en"
    reference = unit.en if to_english else unit.de
    entry = {"date": datetime.now().isoformat(timespec="minutes"), "book": book.id, "unit": unit.part,
             "task": direction, **({"review": True} if review else {})}
    ui.clear()
    ui.title(f"{ctx.step}{heading}: translate into {'English' if to_english else 'German'}", book.short_title)
    ui.todo("type", what=f"Translate the whole text into {'English' if to_english else 'German'} and type it below.")
    if to_english:
        console.print(ui.german(unit.de, "German"))
    else:
        console.print(ui.english(unit.en, "English"))
        if unit.words:
            console.print(ui.key_words(unit.words))
        console.print(ui.umlaut_tip())
    pastes = ui.paste_count()
    answer = ui.ask_multiline(f"Your {'English' if to_english else 'German'} translation:")
    caught = _not_a_try(pastes, answer, reference, unit.de if to_english else unit.en)
    if not answer or caught:  # typed ? (or not a real try): show the answer, the round counts as skipped
        entry.update(answer=answer, skipped=True, **({"caught": caught} if caught else {}))
        ctx.profile.add_journal(entry)
        _log_translation(ctx, book, unit, entry, unit.de if to_english else unit.en, reference)
        if caught:
            _caught(ctx, caught)
        console.print(Panel(Text(reference, style="en" if to_english else "de"),
                            title="Reference translation" if to_english else "Original German",
                            border_style="green" if to_english else "cyan", padding=(1, 2)))
        if not to_english:
            hear(ctx, unit.de, slow=False)
        ui.keys({"": "continue"})
        return entry
    entry.update(answer=answer, self_grade="not graded")
    try:
        ui.side_by_side("Your translation", answer,
                        "Reference translation" if to_english else "Original German", reference)
        if not to_english:
            hear(ctx, unit.de, slow=False)
        entry["self_grade"] = _self_grade(ctx, None if to_english else unit.de)
    finally:
        ctx.profile.add_journal(entry)
        _log_translation(ctx, book, unit, entry, unit.de if to_english else unit.en, reference, not review)
    return entry


def paragraph_id(book: Book, unit: Unit) -> str:
    """A paragraph's permanent id: the book's id and the paragraph's number (Unit.n, never renumbered)."""
    return f"{book.id}#{unit.n}"


PROVE_CHANCE = 1 / 3   # after a confident self-grade, this often one sentence is checked by the app
PROVE_PASS = 0.7       # share of its words right


def _log_translation(ctx, book: Book, unit: Unit, entry: dict, source: str, reference: str,
                     prove_later: bool = False) -> None:
    """Keep a translation in the answer log as a self-graded (estimated) score, or as no response. After a
    confident self-grade, sometimes a "prove it" sentence follows (docs/LEARNING_DESIGN.md 2.4)."""
    graded = entry.get("self_grade") in attempts.SELF_POINTS and not entry.get("skipped")
    reason = entry.get("caught") or ("skipped" if entry.get("skipped") else "stopped before grading")
    attempts.note(entry.get("answer", ""), task=entry["task"], pasted=entry.get("caught", "").startswith("you pasted"))
    event = attempts.record(ctx.profile, ctx.today, item=paragraph_id(book, unit),
                            item_version=attempts.version(source, reference),
                            competency=attempts.TRANSLATION[entry["task"]], subcompetency=book.id,
                            context="reading.look_back" if entry.get("review") else "reading.new",
                            score=attempts.self_graded(entry["self_grade"]) if graded else attempts.no_response(reason),
                            grader=attempts.SELF if graded else attempts.GRADER,
                            source=source if source != (unit.de if entry["task"] == "de2en" else unit.en) else None)
    if graded and entry["self_grade"] != NEEDS_WORK and ctx.rng.random() < PROVE_CHANCE:
        if prove_later:
            entry["prove"] = event["id"]
        else:
            prove_it(ctx, book, unit, event["id"])


def prove_it(ctx, book: Book, unit: Unit, about: str) -> bool:
    """One sentence of the same text, English into German, checked word by word by the app. A self-grade can
    be wrong; this can say so. A miss brings the paragraph back next session. True if it passed."""
    pairs = [(de, en) for de, en in unit.sentence_pairs if len(de.split()) >= 4]
    if not pairs:
        return True
    de, en = ctx.rng.choice(pairs)
    ui.clear()
    ui.title(f"{ctx.step}Prove it", book.short_title)
    ui.todo("type", what="One sentence from this text, back into German. This one the app checks.")
    console.print(ui.english(balance_quotes(en, "en"), "English"))
    console.print(ui.umlaut_tip())
    pastes = ui.paste_count()
    answer = ui.ask_answer("German:")
    pasted = ui.paste_count() > pastes
    marked, score = mark_words(answer, de) if answer and not pasted else (Text(de, style="de"), 0.0)
    passed = score >= PROVE_PASS
    console.print(Panel(marked, title=f"The sentence · {round(score * 100)}% right",
                        border_style="green" if passed else "red", padding=(1, 2)))
    if passed:
        console.print(f"[good]{icon('ok')} Proved![/]")
    else:
        review = ctx.profile.data["paragraph_reviews"].get(f"{book.id}:{unit.n}")
        if review is not None:
            review["sessions_left"] += 1
            review["prove_missed"] = True  # and this look back doesn't count (review() reads it)
        else:  # a new paragraph: its look backs aren't scheduled yet
            ctx.profile.book_state(book.id)["prove_missed"] = True
        console.print("[hint]Not quite yet, so this paragraph comes back next session.[/]")
    attempts.note(answer, task="en2de", pasted=pasted)
    attempts.record(ctx.profile, ctx.today, item=paragraph_id(book, unit), item_version=attempts.version(de, en),
                    competency="writing.translation_en_de", subcompetency=book.id, context="prove",
                    score={"kind": "polytomous", "points": round(score * 100), "max": 100, "label": "words right"}
                    if answer and not pasted else attempts.no_response("pasted" if pasted else "don't know"),
                    grader=attempts.DICTATION_GRADER, about=about, source=en)
    ctx.profile.save()
    ui.keys({"": "continue"})
    return passed


def _log_heard(ctx, book: Book, unit: Unit, task: str, heard: bool) -> None:
    attempts.note(task=task)
    attempts.record(ctx.profile, ctx.today, item=paragraph_id(book, unit), item_version=attempts.version(unit.de),
                    competency="speaking.pronunciation", subcompetency=book.id, context="reading.look_back",
                    score=attempts.right_or_wrong(heard), grader=attempts.speech_grader(ctx),
                    **take_diagnostics(heard))


def _sentence_look_back(ctx, book: Book, unit: Unit, direction: str, heading: str) -> tuple[bool, str] | None:
    """Translate a few sentences of the paragraph in a row, one at a time: quicker than the whole
    paragraph, so more repetitions fit in. Returns (none needed work, why it wasn't a real try or '');
    None if the paragraph has no sentence-by-sentence translation (then the whole paragraph is used)."""
    pairs = [(balance_quotes(de, "de"), balance_quotes(en, "en")) for de, en in unit.sentence_pairs
             if len(de.split()) >= 3]
    if not pairs:
        return None
    count = max(1, int(ctx.settings["look_back_sentences"]))
    if len(pairs) > count:
        start = ctx.rng.randrange(len(pairs) - count + 1)
        pairs = pairs[start:start + count]
    to_english = direction == "de2en"
    ok = True
    for i, (de, en) in enumerate(pairs, 1):
        source, reference = (de, en) if to_english else (en, de)
        entry = {"date": datetime.now().isoformat(timespec="minutes"), "book": book.id, "unit": unit.part,
                 "task": direction, "review": True, "source": source, "reference": reference}
        ui.clear()
        ui.title(f"{ctx.step}{heading}: sentence {i} of {len(pairs)} into {'English' if to_english else 'German'}",
                 book.short_title)
        ui.todo("type", what=f"Translate this sentence into {'English' if to_english else 'German'} and type it below.")
        if to_english:
            console.print(ui.german(de, "German"))
            hear(ctx, de, slow=False)
        else:
            console.print(ui.english(en, "English"))
            if unit.words:
                console.print(ui.key_words(unit.words))
            console.print(ui.umlaut_tip())
        pastes = ui.paste_count()
        answer = ui.ask_answer("Your translation:")
        caught = _not_a_try(pastes, answer, reference, source)
        if not answer or caught:  # typed ? (or not a real try)
            entry.update(answer=answer, skipped=True, **({"caught": caught} if caught else {}))
            ctx.profile.add_journal(entry)
            _log_translation(ctx, book, unit, entry, source, reference)
            if caught:
                _caught(ctx, caught)
            console.print(Panel(Text(reference, style="en" if to_english else "de"), title="Here it is",
                                border_style="green" if to_english else "cyan", padding=(1, 2)))
            if not to_english:
                hear(ctx, de, slow=False)
            ui.keys({"": "next"})
            if caught:
                return False, caught
            ok = False
            continue
        entry.update(answer=answer, self_grade="not graded")
        try:
            ui.side_by_side("Your translation", answer,
                            "Reference translation" if to_english else "Original German", reference)
            if not to_english:
                hear(ctx, de, slow=False)
            entry["self_grade"] = _self_grade(ctx, None if to_english else de)
        finally:
            ctx.profile.add_journal(entry)
            _log_translation(ctx, book, unit, entry, source, reference)
        ok = ok and entry["self_grade"] != NEEDS_WORK
    return ok, ""


SHADOW_TIMED_UP_TO = 70  # characters: shorter sentences record for a fixed time, longer ones until Enter


def _shadow(ctx, book: Book, unit: Unit, heading: str) -> bool:
    """Shadowing: hear a sentence, say it straight after, hear yourself next to the voice. A few
    sentences in a row, so the paragraph's sound and rhythm get repeated too.
    True if the speech check heard at least half of them (or can't check)."""
    pairs = unit.sentence_pairs or [(s, "") for s in sentences(unit.de)]
    pairs = [(balance_quotes(de, "de"), balance_quotes(en, "en")) for de, en in pairs if len(de.split()) >= 3]
    pairs = pairs or [(unit.de, "")]
    count = max(1, int(ctx.settings["shadow_sentences"]))
    if len(pairs) > count:
        start = ctx.rng.randrange(len(pairs) - count + 1)
        pairs = pairs[start:start + count]
    heard = 0
    for i, (de, en) in enumerate(pairs, 1):
        ui.clear()
        ui.title(f"{ctx.step}{heading}: say it after me · sentence {i} of {len(pairs)}", book.short_title)
        ui.todo("listen", "say", what="Listen, then say it straight after. Nothing to type.")
        console.print(ui.german(de, "German", subtitle=en or None))
        console.print("[hint]Copy the voice: same speed, same melody. Then you hear yourself next to it.[/]")
        hear(ctx, de, slow=False)
        heard += speak_and_compare(ctx, de, long_text=len(de) > SHADOW_TIMED_UP_TO, slow=False, must_say=True)
        ctx.profile.count(ctx.today, shadowed=1)
    return heard * 2 >= len(pairs)


def _read_aloud(ctx, book: Book, unit: Unit, heading: str) -> bool:
    """True if the speech check heard the text (or can't check)."""
    ui.clear()
    ui.title(f"{ctx.step}{heading}: read it out loud", book.short_title)
    ui.todo("say", what="Read the whole text out loud. Nothing to type.")
    console.print(ui.german(unit.de))
    if ctx.audio.can_speak:
        return speak_and_compare(ctx, unit.de, long_text=True, must_say=True)
    console.print("Read it out loud to yourself, slowly and clearly.")
    ui.keys({"": "done"})
    return True


DICTATION_PASS = 0.8  # share of words right for a listen-and-type look back to count


def mark_words(answer: str, sentence: str) -> tuple[Text, float]:
    """The sentence with each word green (typed right), orange (small slip) or red (missing / wrong),
    and the share of words right (a slip counts half)."""
    ref = sentence.split()
    ref_norm = [normalize(w) for w in ref]
    given = [t for w in answer.split() for t in normalize(w).split()]  # word by word, like the sentence
    status = ["bad"] * len(ref)
    matcher = difflib.SequenceMatcher(a=ref_norm, b=given, autojunk=False)
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "equal":
            status[a1:a2] = ["good"] * (a2 - a1)
        elif op == "replace":
            for i, j in zip(range(a1, a2), range(b1, b2)):
                if difflib.SequenceMatcher(a=ref_norm[i], b=given[j]).ratio() >= 0.75:
                    status[i] = "almost"
    text = Text()
    counted = right = 0
    for word, norm, st in zip(ref, ref_norm, status):
        if not norm:  # a dash or quote on its own
            text.append(word + " ")
            continue
        counted += 1
        right += {"good": 1.0, "almost": 0.5, "bad": 0.0}[st]
        text.append(word, style={"good": "good", "almost": "almost", "bad": "bad"}[st])
        text.append({"good": "", "almost": " ~", "bad": " ✗"}[st])  # a text mark too, for kids who can't tell the colours apart
        text.append(" ")
    return text, (right / counted if counted else 1.0)


# A stop on a look back's last screen, after it was graded and logged: kept until review() has recorded the
# look back, so it isn't done (and counted) again.
_STOP_AFTER = [False]


def _last_keys(options: dict[str, str]) -> str:
    """The keys on a look back's last screen; a stop there waits for the look back to be recorded."""
    try:
        return ui.keys(options)
    except QuitSession:
        _STOP_AFTER[0] = True
        return ""


def _dictation(ctx, book: Book, unit: Unit, heading: str) -> tuple[bool, str]:
    """Hear one sentence of the paragraph and type it. Returns (most words were right,
    why it wasn't a real try or '')."""
    choices = [s for s in sentences(unit.de) if 4 <= len(s.split()) <= 20] or sentences(unit.de) or [unit.de]
    sentence = balance_quotes(ctx.rng.choice(choices), "de")
    ui.clear()
    ui.title(f"{ctx.step}{heading}: listen and type", book.short_title)
    ui.todo("listen", "type", what="Listen to a sentence from this paragraph and type exactly that.")
    console.print(ui.umlaut_tip())
    hear(ctx, sentence)
    pastes = ui.paste_count()
    while (answer := ui.ask_answer("Type it (r = hear again, ? = show me):")).lower() == "r":
        hear(ctx, sentence)
    caught = _not_a_try(pastes, answer, sentence)
    if caught:
        _caught(ctx, caught)
        console.print(ui.german(sentence, "The sentence"))
        score, ok = 0.0, False
    elif not answer:
        console.print(ui.german(sentence, "The sentence"))
        score, ok = 0.0, False
    else:
        marked, score = mark_words(answer, sentence)
        ok = score >= DICTATION_PASS
        sfx.play(ctx.audio, "right" if score == 1 else "almost" if ok else "wrong")
        console.print(Panel(Text(answer, style="magenta"), title="You typed", border_style="magenta"))
        console.print(Panel(marked, title=f"The sentence · {round(score * 100)}% right",
                            border_style="green" if ok else "red", padding=(1, 2)))
        if not ok:
            console.print("[hint]It comes back next session.[/]")
    ctx.profile.count(ctx.today, dictations=1, dictation_pct=round(score * 100))
    attempts.note(answer, task="dictation", pasted=caught.startswith("you pasted"))
    attempts.record(ctx.profile, ctx.today, item=paragraph_id(book, unit), item_version=attempts.version(sentence),
                    competency="listening.dictation", subcompetency=book.id, context="reading.look_back",
                    score={"kind": "polytomous", "points": round(score * 100), "max": 100, "label": "words right"}
                    if answer and not caught else attempts.no_response(caught or "skipped"),
                    grader=attempts.DICTATION_GRADER, source=sentence)
    hear(ctx, sentence, slow=False)
    while _last_keys({"": "next", "r": "hear it again"}) == "r":
        hear(ctx, sentence, slow=False)
    return ok, caught


def _story_so_far(ctx, book: Book, state: dict) -> Unit | None:
    """Show English summaries of skipped parts; return the next German unit (None if the book ended)."""
    while True:
        unit = book.next_unit(state["next"])
        if unit is None or unit.kind == "text":
            return unit
        ui.clear()
        ui.title(f"{ctx.step}{book.short_title}", "the story continues")
        ui.todo("read", what="Read what happens next in the story. Nothing to type.")
        console.print(Panel(Text(unit.en), title="Meanwhile in the story…", subtitle=unit.covers or None,
                            border_style="magenta", padding=(1, 2)))
        state["next"] = unit.n + 1
        ctx.profile.save()
        ui.keys({"": "continue"})


def _celebrate(ctx, book: Book) -> None:
    ui.clear()
    text = Text(justify="center")
    text.append(f"{icon('party')}  You finished {book.title}!  {icon('party')}\n\n", style="good")
    text.append(f"{book.author} · {ui.plural(book.parts, 'paragraph')} read in German\n", style="en")
    text.append("Du hast das ganze Buch gelesen. Toll gemacht!", style="de")
    console.print(Panel(text, border_style="green", padding=(1, 4)))
    ui.keys({"": "choose my next book"})
    ui.clear()
    console.print(choose_book(ctx))


def _mark_rounds(ctx, book: Book, unit: Unit, rounds_done: int, first: dict | None, last: dict | None = None) -> None:
    """The paragraph in progress in today's bookmark: rounds done and round 1's (and round 3's) translation."""
    mark = resume.bookmark(ctx).setdefault("reading", {})
    mark.update(book=book.id if rounds_done else "", n=unit.n if rounds_done else 0, rounds_done=rounds_done,
                first=first if rounds_done else None, last=last if rounds_done else None)
    ctx.profile.save()


def _prove_after(ctx, book: Book, unit: Unit, about: str | None) -> None:
    """A "prove it" held back until its round is in the bookmark, so quitting in it doesn't repeat the round."""
    if about:
        prove_it(ctx, book, unit, about)


def _three_rounds(ctx, book: Book, unit: Unit, header: str, rounds_done: int = 0,
                  first: dict | None = None, last: dict | None = None) -> tuple[dict, dict]:
    """Listen, then translate it, read it out loud, translate it back. Returns both translations.
    rounds_done / first / last: carrying on with a paragraph left in the middle (the bookmark keeps them)."""
    if rounds_done < 1 or first is None:
        first = _until_real(ctx, book, _round_one(ctx, book, unit, header),
                            lambda: _translate(ctx, book, unit, "de2en", "Round 1 of 3"))
        about = first.pop("prove", None)
        _mark_rounds(ctx, book, unit, 1, first)
        _prove_after(ctx, book, unit, about)
    if rounds_done < 2:
        _round_two(ctx, book, unit, header)
        _mark_rounds(ctx, book, unit, 2, first)
    if rounds_done < 3 or last is None:
        last = _until_real(ctx, book, _translate(ctx, book, unit, "en2de", "Round 3 of 3"),
                           lambda: _translate(ctx, book, unit, "en2de", "Round 3 of 3"))
        about = last.pop("prove", None)
        _mark_rounds(ctx, book, unit, 3, first, last)
        _prove_after(ctx, book, unit, about)
    return first, last


def _until_real(ctx, book: Book, entry: dict, again) -> dict:
    """Pasted: that round again now (the rounds before it stay done), and the paragraph comes back
    more often afterwards. Stopping here: the bookmark still has the rounds before, so it carries on there."""
    while entry.get("caught"):
        ctx.profile.book_state(book.id)["caught"] = True
        ctx.profile.save()
        _do_it_again(ctx, "this round")
        entry = again()
    return entry


def _round_one(ctx, book: Book, unit: Unit, header: str) -> dict:
    """Listen and read along, then round 1: translate it."""
    ui.clear()
    ui.title(header, book.author)
    ui.todo("listen", "read", what="Listen and read along. Nothing to type yet.")
    console.print(ui.german(unit.de))
    console.print("[hint]Then 3 rounds: translate it, read it out loud, translate it back.[/]")
    hear(ctx, unit.de, slow=False)
    _replay_until_enter(ctx, unit.de, "round 1: translate it")
    # Round 1: try to understand it before seeing the meaning.
    return _translate(ctx, book, unit, "de2en", "Round 1 of 3")


def _round_two(ctx, book: Book, unit: Unit, header: str) -> None:
    """What it means, then round 2: read it out loud."""
    ui.clear()
    ui.title(header, "what it means")
    ui.todo("read", what="Read what it means and the key words. Nothing to type.")
    console.print(ui.german(unit.de))
    _explain(unit)
    _replay_until_enter(ctx, unit.de, "round 2: read it out loud")
    # Round 2: say it.
    _read_aloud(ctx, book, unit, "Round 2 of 3")


def lesson(ctx, book: Book, learned_now: set[str] | None = None) -> bool:
    """One new paragraph in 3 rounds: translate it, read it out loud, translate it back.
    Returns True if it counts as read. Stopping halfway keeps the typed translations (journal) and
    today's bookmark: the paragraph carries on at the round they stopped in."""
    state = ctx.profile.book_state(book.id)
    mark = resume.part(ctx, "reading") or {}
    next_unit = book.next_unit(state["next"])
    in_progress = (mark.get("book") == book.id and mark.get("rounds_done", 0) > 0 and next_unit is not None
                   and next_unit.n == mark.get("n", 0))
    if not in_progress and state["next"] == 1 and book.intro_en:
        ui.clear()
        ui.title(f"{ctx.step}{book.short_title}", book.author)
        ui.todo("read", what="Read what this book is about.")
        console.print(Panel(Text(book.intro_en), title="About this book", border_style="magenta", padding=(1, 2)))
        ui.keys({"": "start reading"})
    unit = _story_so_far(ctx, book, state)
    if unit is None:
        _celebrate(ctx, book)
        return False

    rounds_done, saved_first, saved_last = ((mark["rounds_done"], mark.get("first"), mark.get("last")) if in_progress
                                            else (0, None, None))
    header = f"{ctx.step}Paragraph {unit.part} of {book.total_parts} · {book.short_title}"
    if rounds_done:
        ui.clear()
        ui.title(header, book.author)
        console.print(f"[good]Carrying on with this paragraph at round {rounds_done + 1}.[/]" if rounds_done < 3
                      else "[good]Carrying on: this paragraph's 3 rounds are done.[/]")
        ui.keys({"": "carry on"})
    else:
        _words_you_need(ctx, book)
    first, last = _three_rounds(ctx, book, unit, header, rounds_done, saved_first, saved_last)
    counted = not (first.get("skipped") and last.get("skipped"))
    state["next"] = unit.n + 1
    ctx.profile.data["current_book"] = book.id
    if counted:
        resume.finishing_day(ctx)
        ctx.profile.count(ctx.today, units=1)
    _schedule_reviews(ctx, book, unit, (CAUGHT_EXTRA_SESSIONS if state.pop("caught", False) else 0)
                      + (1 if state.pop("prove_missed", False) else 0))
    if learned_now is not None:
        learned_now.add(f"{book.id}:{unit.n}")
        # In today's bookmark before any closing screen, so quitting there doesn't cost a paragraph.
        mark = resume.bookmark(ctx).setdefault("reading", {})
        mark.update(learned_now=sorted(learned_now), done=mark.get("done", 0) + int(counted))
    _mark_rounds(ctx, book, unit, 0, None)
    if book.finished(state["next"]):
        _story_so_far(ctx, book, state)  # a closing summary, if the book ends with one
        _celebrate(ctx, book)
    return counted


NEED_WORDS = 8  # words taught before a paragraph that has too many new ones


def _words_you_need(ctx, book: Book) -> None:
    """A paragraph with more than a few words the kid doesn't know yet: show the most useful ones first, and
    put them at the front of the next warm-up's new words (so the text becomes readable, then stays so)."""
    cov = book_coverage(ctx, book)
    if cov is None or cov.state == "open" or not cov.unknown:
        return
    need = [ctx.content.words[wid] for wid in cov.unknown[:NEED_WORDS]]
    ui.clear()
    ui.title(f"{ctx.step}Words you'll need", book.short_title)
    ui.todo("memorise", what="Some words in the next paragraph are new. Look at them first.")
    grid = Table.grid(padding=(0, 3))
    grid.add_column(style="de.word")
    grid.add_column(style="en")
    for word in need:
        grid.add_row(word.de, ", ".join(word.en[:2]))
    console.print(Panel(grid, border_style="magenta", padding=(1, 2)))
    console.print(f"[hint]You know {round(100 * cov.share)}% of this paragraph's words. These come back in your next warm-up.[/]")
    queue = ctx.profile.data["reading_words"]
    queue[:0] = [w.id for w in need if w.id not in queue]
    ctx.profile.save()
    ui.keys({"": "read the paragraph"})


def _schedule_reviews(ctx, book: Book, unit: Unit, extra_sessions: int = 0) -> None:
    """The paragraph comes back in the next sessions, and its key words join the warm-up."""
    ctx.profile.data["paragraph_reviews"][f"{book.id}:{unit.n}"] = {
        "book": book.id, "n": unit.n, "learned": ctx.today.isoformat(),
        "sessions_left": REVIEW_SESSIONS + extra_sessions,
        "due_days": [(ctx.today + timedelta(days=d)).isoformat() for d in REVIEW_DAYS], "last_task": "en2de"}
    queue = ctx.profile.data["reading_words"]
    queue.extend(wid for wid in unit.word_ids if wid not in queue)


def due_reviews(ctx, skip: set[str] = frozenset(), new_paragraphs: int = 1,
                done: int = 0) -> list[tuple[Book, Unit, dict]]:
    """Paragraphs to look back at: first those from the last sessions (the early repeats matter most),
    then those whose review day has come, most overdue first. `skip` = learned in this session.
    Room for paragraph_reviews_per_session per new paragraph read, so reading 2 a day doesn't crowd them out;
    `done` = looked back at already in this session (they take up room too)."""
    books = {b.id: b for b in ctx.content.books}
    today = ctx.today.isoformat()
    out = []
    for key, item in list(ctx.profile.data["paragraph_reviews"].items()):
        book = books.get(item["book"])
        if book is None or key in skip:  # a book that didn't load (e.g. a typo in its file) keeps its reviews
            continue
        unit = next((u for u in book.units if u.n == item["n"] and u.kind == "text"), None)
        if unit is None:  # the paragraph was removed from the book
            del ctx.profile.data["paragraph_reviews"][key]
            continue
        if item["sessions_left"] > 0 or (item["due_days"] and item["due_days"][0] <= today):
            out.append((book, unit, item))
    out.sort(key=lambda r: (r[2]["sessions_left"] == 0,
                            r[2]["learned"] if r[2]["sessions_left"] else r[2]["due_days"][0], r[2]["learned"]))
    return out[: max(0, int(ctx.settings["paragraph_reviews_per_session"]) * max(1, new_paragraphs) - done)]


def _review_task(ctx, last: str) -> str:
    """A different exercise from last time, so each look back practises something else.
    Listen-and-type and shadowing need the voice; an older config.json without them still gets them."""
    weights = {**DEFAULTS["reading_tasks"], **ctx.settings["reading_tasks"]}
    if not ctx.audio.can_speak:
        weights.pop("dictation", None)
        weights.pop("shadow", None)
    tasks = [t for t, w in weights.items() if w > 0]
    tasks = [t for t in tasks if t != last] or tasks or ["de2en"]
    return ctx.rng.choice(tasks)


def _look_back_task(ctx, book: Book, unit: Unit, task: str, heading: str) -> tuple[bool, str]:
    """One look back exercise. Returns (it counts, why it wasn't a real try or '')."""
    if task == "read_aloud":  # not heard: it doesn't count, so it comes back next session
        heard = _read_aloud(ctx, book, unit, heading)
        _log_heard(ctx, book, unit, task, heard)
        return heard, ""
    if task == "dictation":
        return _dictation(ctx, book, unit, heading)
    if task == "shadow":
        heard = _shadow(ctx, book, unit, heading)
        _log_heard(ctx, book, unit, task, heard)
        return heard, ""
    result = _sentence_look_back(ctx, book, unit, task, heading)
    if result is not None:
        return result
    entry = _translate(ctx, book, unit, task, heading, review=True)
    return not entry.get("skipped") and entry.get("self_grade") != NEEDS_WORK, entry.get("caught", "")


def review(ctx, book: Book, unit: Unit, item: dict, i: int, total: int) -> None:
    task = _review_task(ctx, item.get("last_task", ""))
    heading = f"Look back {i} of {total} · paragraph {unit.part}"
    _STOP_AFTER[0] = False
    while True:
        ok, caught = _look_back_task(ctx, book, unit, task, heading)
        if not caught:
            break
        # Pasted: this look back again now, and the paragraph comes back more often.
        item["sessions_left"] += CAUGHT_EXTRA_SESSIONS
        item["caught"] = item.get("caught", 0) + 1
        ctx.profile.save()
        _do_it_again(ctx, "this look back")
    ok = ok and not item.pop("prove_missed", False)  # a missed "prove it": it comes back next session
    item["last_task"] = task
    item["last_ok"] = ok
    learned = False
    if ok:  # one good look back counts for this session and every review day that has come
        item["sessions_left"] = max(0, item["sessions_left"] - 1)
        item["due_days"] = [d for d in item["due_days"] if d > ctx.today.isoformat()]
        if not item["sessions_left"] and not item["due_days"]:
            del ctx.profile.data["paragraph_reviews"][f"{book.id}:{unit.n}"]
            learned = True
    else:
        item["misses"] = item.get("misses", 0) + 1
    ctx.profile.count(ctx.today, reviews=1, reviews_missed=int(not ok), paragraphs_learned=int(learned))
    looked = resume.bookmark(ctx).setdefault("reading", {}).setdefault("looked_back", [])
    looked.append(f"{book.id}:{unit.n}")
    ctx.profile.save()
    if _STOP_AFTER[0]:  # they stopped on the last screen: now that it's recorded
        _STOP_AFTER[0] = False
        raise QuitSession


def look_back(ctx, reviews: list[tuple[Book, Unit, dict]], done: int = 0) -> None:
    """done: look backs already done in this session (before a stop), so the numbering carries on."""
    if not reviews:
        return
    ui.clear()
    ui.title(f"{ctx.step}Look back")
    console.print(f"Now {ui.plural(len(reviews), 'paragraph')} you read before. Repetition is how it sticks!")
    ui.keys({"": "start"})
    for i, (book, unit, item) in enumerate(reviews, done + 1):
        review(ctx, book, unit, item, i, done + len(reviews))


def run_reading(ctx) -> int:
    """New paragraphs until the daily amount is reached (and more if wanted), then a look back at the
    paragraphs of earlier sessions. Returns new paragraphs read."""
    mark = resume.part(ctx, "reading") or {}
    learned_now: set[str] = set(mark.get("learned_now", []))  # paragraphs learned in this session wait
    done = mark.get("done", 0)
    lessons = len(learned_now)
    looked_back = set(mark.get("looked_back", []))
    if (learned_now or looked_back) and not mark.get("rounds_done"):  # a paragraph left mid-way says so itself
        ui.clear()
        ui.title(f"{ctx.step}Reading")
        console.print("[good]Carrying on with today's reading where you stopped.[/]")
        ui.keys({"": "carry on"})
    reading_done = lessons >= ctx.settings["units_per_day"] and not mark.get("rounds_done")
    while not reading_done:
        book = current_book(ctx)
        if book is None:
            console.print("[good]You've read every paragraph we have! Ask for new texts.[/]")
            break
        done += lesson(ctx, book, learned_now)  # it keeps today's bookmark up to date
        lessons += 1
        if lessons >= ctx.settings["units_per_day"]:
            reviews = due_reviews(ctx, learned_now)
            ui.clear()
            ui.title(f"{ctx.step}Reading")
            console.print(f"{ui.plural(done, 'paragraph')} read."
                          + (" Then a look back at earlier ones." if reviews else "") + " Want another new one first?")
            if ui.keys({"": "go on" if reviews else "finish reading", "y": "one more paragraph"}) != "y":
                break
    look_back(ctx, due_reviews(ctx, learned_now | looked_back, len(learned_now), len(looked_back)), len(looked_back))
    resume.clear(ctx, "reading")
    ctx.profile.save()
    return done
