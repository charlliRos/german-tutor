"""Vocabulary warm-up: new-word cards, then a graded quiz with spaced repetition.

The daily warm-up grows from `warmup_start` words to `warmup_max` over about two months of practice.
It can be run again any time: later rounds that day are extra practice on words already started.
"""
from __future__ import annotations

import difflib
from dataclasses import asdict, dataclass, field

from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import attempts, genders, goals, grammar, repeats, resume, sentences, sfx, srs, ui, verbs
from .answers import (ALMOST, CORRECT, WRONG, Check, capital_message, capital_slip, check_english, check_german,
                      normalize)
from .config import DEFAULTS
from .content import BANK_LABELS, Word, words_sharing_english
from .sentences import Gap
from .verbs import VerbResult
from .speaking import hear, speak_and_compare, take_diagnostics
from .ui import QuitSession, console, icon

AUTO_NEXT = "auto_next"  # quiz(): correct, and no key press needed to continue
ONCE_MORE = "once_more"  # quiz(): "my answer was right too": counts as correct, but comes back once more today
PASTED = Check(WRONG, "No pasting! This one comes back until you type it yourself.", overridable=False)

POS_HINTS = {"noun": "noun: include der / die / das", "verb": "verb", "adj": "adjective", "adv": "adverb",
             "prep": "preposition", "conj": "conjunction", "pron": "pronoun", "num": "number",
             "phrase": "phrase", "other": ""}


@dataclass
class WarmupResult:
    extra_practice: bool = False
    correct: int = 0
    almost: int = 0
    to_practise: list[Word] = field(default_factory=list)
    spoken: int = 0
    verbs: VerbResult = field(default_factory=VerbResult)
    genders: VerbResult = field(default_factory=VerbResult)  # same shape: right, total, missed
    grammar: VerbResult = field(default_factory=VerbResult)

    @property
    def graded(self) -> int:
        return self.correct + self.almost + len(self.to_practise)


def word_details(word: Word, hook: str = "") -> Table:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="hint", justify="right")
    grid.add_column()
    grid.add_row("German", Text(word.de, style="de.word"))
    if word.pos == "noun" and word.plural and word.plural != "—":
        grid.add_row("plural", Text(word.plural, style="de"))
    grid.add_row("English", Text(", ".join(word.en), style="en"))
    if word.note:
        grid.add_row("note", Text(word.note, style="note"))
    if word.example_de:
        grid.add_row("example", Text(word.example_de, style="italic cyan"))
        if word.example_en:
            grid.add_row("", Text(word.example_en, style="hint"))
    if word.story_de and word.story_de != word.example_de:
        grid.add_row("in the book", Text(word.story_de, style="italic cyan"))
        grid.add_row("", Text(word.story_from, style="hint"))
    if hook:
        grid.add_row("your hook", Text(hook, style="bold magenta"))
    return grid


def hook_for(ctx, word: Word) -> str:
    return ctx.profile.data.get("hooks", {}).get(word.id, "")


def ask_hook(ctx, word: Word) -> None:
    """A word that keeps slipping away: the kid makes up their own memory hook (shown on every later miss)."""
    hooks = ctx.profile.data.setdefault("hooks", {})
    if word.id in hooks:
        return
    console.print(f"[note]{icon('almost')} {ui.escape(word.de)} keeps slipping away. Make up a memory hook: a "
                  "picture, a rhyme, a silly sentence. It shows up every time you miss this word.[/]")
    hook = ui.ask("Your hook (Enter = skip):", wait_for_quiet=False)
    if hook:
        hooks[word.id] = hook[:120]


def auto_seconds(ctx, kind: str) -> float:
    return float({**DEFAULTS["auto_next"], **ctx.settings.get("auto_next", {})}[kind])


def _listen_options(ctx, word: Word, options: dict[str, str], auto: float = 0) -> str:
    """Show options (plus replay ones when audio works); handle replays; return the other choice.
    auto: go on by itself after this many seconds, unless a key is pressed first."""
    if ctx.audio.can_speak:
        options = {**options, "r": "hear again", "s": "say it myself"}
        if word.example_de:
            options["e"] = "hear the example"
        if word.story_de and word.story_de != word.example_de:
            options["b"] = "hear the book sentence"
    while True:
        choice = ui.timed_keys(options, auto) if auto else ui.keys(options)
        auto = 0  # after a replay, wait for the kid
        if choice == "r":
            hear(ctx, word.de)
        elif choice == "s":
            speak_and_compare(ctx, word.de)
        elif choice == "e":
            hear(ctx, word.example_de, slow=False)
        elif choice == "b":
            hear(ctx, word.story_de.strip("… "), slow=False)
        else:
            return choice


def show_card(ctx, word: Word, i: int, total: int) -> None:
    ui.clear()
    ui.title(f"{ctx.step}New word {i} of {total}", f"{BANK_LABELS.get(word.bank, word.bank)} · {word.topic}")
    ui.todo("memorise", what="Learn this word. No typing yet: that comes after the new words.")
    console.print(Panel(word_details(word, hook_for(ctx, word)), border_style="magenta", padding=(1, 2)))
    hear(ctx, word.de)
    if ctx.audio.can_speak and ctx.rng.random() < ctx.settings["speak_chance"]:
        ui.todo("say", what=f"{icon('mic')} Now repeat the word after Fritz.")
        speak_and_compare(ctx, word.de)
    else:
        _listen_options(ctx, word, {"": "next"})
    ctx.profile.word_state(word.id)  # box stays 0 until the quiz grades it


def _synonym_check(ctx, answer: str, word: Word, check: Check) -> Check:
    if check.outcome != WRONG or not normalize(answer):
        return check
    for other in words_sharing_english(ctx.content, word):
        forms = [other.de, *other.de_alt]
        if normalize(answer) in {normalize(d) for d in forms}:
            # Capitals as for the word's own forms: as written, first letter capital or small, or ALL CAPS.
            if capital_slip(answer, forms):
                return Check(ALMOST, capital_message(answer, next(d for d in forms if normalize(d) == normalize(answer))))
            return Check(CORRECT, f"{other.de} means that too. We were thinking of {word.de}: good to know both!")
    return check


def quiz(ctx, word: Word, direction: str, second_chance: bool = False) -> str:
    pastes = ui.paste_count()
    if direction == "en2de":
        ui.todo("type", what="Type the German word." + (" Include der / die / das." if word.pos == "noun" else ""))
        console.print(Panel(Text(", ".join(word.en[:2]), style="bold green"), title="English → German",
                            subtitle=POS_HINTS.get(word.pos, "") or None, border_style="green", padding=(1, 2)))
        console.print(ui.umlaut_tip())
        answer = ui.ask_answer("German:")
        check = _synonym_check(ctx, answer, word, check_german(answer, word, ctx.content.real_de))
    else:
        ui.todo("type", what="Type what it means in English.")
        console.print(ui.german(word.de, "German → English", word=True))
        hear(ctx, word.de)
        answer = ui.ask_answer("English:")
        check = check_english(answer, word, ctx.content.real_en)
    if ui.paste_count() > pastes:
        check = PASTED
        ctx.profile.count(ctx.today, caught=1)
    return _result(ctx, word, answer, check, second_chance, word.de if direction == "en2de" else "", direction)


def gap_quiz(ctx, word: Word, gap: Gap, second_chance: bool = False) -> str:
    """The word's example sentence with the word blanked out: type it in the right form."""
    pastes = ui.paste_count()
    ui.todo("type", what="Fill the gap: the word in the form the sentence needs.")
    console.print(Panel(Text(gap.blanked, style="de"), title="Fill the gap", subtitle=word.example_en or None,
                        border_style="cyan", padding=(1, 2)))
    console.print(Text.assemble(("The missing word means: ", "hint"), (", ".join(word.en[:2]), "en")))
    console.print(ui.umlaut_tip())
    answer = ui.ask_answer("Missing word:")
    check = sentences.check_gap(answer, gap, word)
    if ui.paste_count() > pastes:
        check = PASTED
        ctx.profile.count(ctx.today, caught=1)
    return _result(ctx, word, answer, check, second_chance, gap.sentence, "gap")


DICTATION_RIGHT, DICTATION_ALMOST = 0.6, 0.4  # share of the sentence's words right, with the word itself right


def dictation_quiz(ctx, word: Word, second_chance: bool = False) -> str:
    """Hear the word's example sentence and type it. Graded on the word itself, with most of the rest right."""
    from .reading import mark_words
    sentence = word.example_de
    pastes = ui.paste_count()
    ui.todo("listen", "type", what="Listen and type the whole sentence.")
    console.print(Text.assemble(("It has the word for ", "hint"), (f"„{word.en[0]}“", "en"), (" in it.", "hint")))
    console.print(ui.umlaut_tip())
    hear(ctx, sentence, slow=False)
    while (answer := ui.ask_answer("Type it (r = hear again, ? = show me):")).lower() == "r":
        hear(ctx, sentence, slow=False)
    gap = sentences.find_gap(word)
    if ui.paste_count() > pastes:
        check = PASTED
        ctx.profile.count(ctx.today, caught=1)
    elif not answer:
        check = Check(WRONG, overridable=False)
    else:
        marked, score = mark_words(answer, sentence)
        word_right = gap is None or normalize(gap.form) in normalize(answer).split()
        console.print(Panel(marked, title=f"The sentence · {round(score * 100)}% right", border_style="cyan",
                            padding=(0, 2)))
        if word_right and score >= DICTATION_RIGHT:
            check = Check(CORRECT)
        elif word_right and score >= DICTATION_ALMOST:
            check = Check(ALMOST, "The word is right; some of the sentence isn't yet.", overridable=False)
        else:
            check = Check(WRONG, f"Listen for {gap.form if gap else word.de}.", overridable=False)
    return _result(ctx, word, answer, check, second_chance, sentence, "dictation")


# The last answer: was it skipped ("?") or a guess? The warm-up reads it to reward effort (warmup.run_warmup).
LAST_TRY = {"skipped": False, "guessed": False}


def _result(ctx, word: Word, answer: str, check: Check, second_chance: bool, say: str, task: str) -> str:
    """Show how it went and the word card, say `say` (if any), and ask to go on. Returns the outcome."""
    attempts.note(answer, check.outcome, check.message, task, pasted=check is PASTED)
    guessed = check is PASTED  # every typed answer is a serious try; only a paste counts against effort
    LAST_TRY.update(skipped=not answer, guessed=guessed)
    if not answer:
        console.print("[hint]Here it is:[/]")
        style = "bad"
    else:
        style, label = {CORRECT: ("good", f"{icon('ok')} Correct!"), ALMOST: ("almost", f"{icon('almost')} Almost"),
                        WRONG: ("bad", f"{icon('bad')} Not quite")}[check.outcome]
        console.print(f"[{style}]{label}[/] {ui.escape(check.message)}")
        sfx.play(ctx.audio, {CORRECT: "right", ALMOST: "almost", WRONG: "wrong"}[check.outcome])
        if guessed and not second_chance:
            console.print(f"[warn]Pasted answers don't count, so this word comes back once more. Pasting makes "
                          f"the warm-up longer; {ui.DONT_KNOW} is fine when you really don't know.[/]")
    border = {"good": "green", "almost": "dark_orange", "bad": "red"}[style]
    console.print(Panel(word_details(word, hook_for(ctx, word) if check.outcome != CORRECT else ""),
                        border_style=border, padding=(0, 2)))
    with ui.graded(check.outcome):
        if say:
            hear(ctx, say, slow=say == word.de)

        if check.outcome == CORRECT and ctx.settings.get("auto_next_on_correct", True):
            console.print("[hint]Next one in a moment… (Enter = go now)[/]")
            return AUTO_NEXT  # the caller saves the result first, then pauses a moment and goes straight on
        options = {"": "next"}
        if check.overridable and answer and check.outcome != CORRECT:
            options[ui.CLAIM_KEY] = ui.CLAIM_LABEL
            ui.claim_line()
        if _listen_options(ctx, word, options, auto=auto_seconds(ctx, "wrong")) == ui.CLAIM_KEY:
            LAST_TRY["guessed"] = False  # a claim ("my answer was right too") is not a guess
            console.print("[good]OK, counted as correct.[/]" + ("" if second_chance else
                          " [hint]It comes back once more at the end.[/]"))
            sfx.play(ctx.audio, "right")
            return ONCE_MORE
        return check.outcome


def read_aloud(ctx, word: Word) -> bool:
    """A speaking turn from memory: the English is the cue, the German is shown only after it was said.
    True if the speech check heard the word (or can't check)."""
    ui.todo("say", what="Say the German word out loud, from memory. Nothing to type.")
    console.print(Panel(Text(", ".join(word.en[:2]), style="bold green"), title=f"{icon('mic')} Say it in German",
                        subtitle=POS_HINTS.get(word.pos, "") or None, border_style="red", padding=(1, 2)))
    return speak_and_compare(ctx, word.de, must_say=True, reveal=True)


def confusable(ctx, word: Word) -> Word | None:
    """The bank word most likely to be mixed up with this one: one with a shared English meaning (leihen / borgen),
    else one spelled almost the same (the same kind of word, nearly the same length and letters)."""
    same = [w for w in words_sharing_english(ctx.content, word) if w.pos == word.pos and w.bank == word.bank
            and normalize(w.de) != normalize(word.de)]
    if same:
        return min(same, key=lambda w: (w.rank, w.id))
    me = normalize(word.de)
    near = [w for w in ctx.content.words.values()
            if w.pos == word.pos and w.bank == word.bank and w.id != word.id and abs(len(w.de) - len(word.de)) <= 2
            and normalize(w.de)[:1] == me[:1] and difflib.SequenceMatcher(a=me, b=normalize(w.de)).ratio() >= 0.8]
    return min(near, key=lambda w: (w.rank, w.id)) if near else None


def discrimination_quiz(ctx, word: Word, other: Word, second_chance: bool = False) -> str:
    """A leech paired with the word it is mixed up with: both shown, which one means this? (learning design 3.4)"""
    ui.todo("type", what="Two words that are easy to mix up: pick the one that fits.")
    options = [word, other]
    ctx.rng.shuffle(options)
    console.print(Panel(Text(", ".join(word.en[:2]), style="bold green"), title="Which one means this?",
                        subtitle=POS_HINTS.get(word.pos, "") or None, border_style="magenta", padding=(1, 2)))
    picked = ui.keys({"1": options[0].de, "2": options[1].de, ui.DONT_KNOW: "I don't know"})
    answer = "" if picked == ui.DONT_KNOW else options[int(picked) - 1].de
    if not answer:
        check = Check(WRONG, overridable=False)
    elif normalize(answer) == normalize(word.de):
        check = Check(CORRECT)
    else:
        check = Check(WRONG, f"It's {word.de}; {other.de} means {', '.join(other.en[:2])}.", overridable=False)
    return _result(ctx, word, answer, check, second_chance, word.de, "discrimination")


def ambiguous_prompt(word: Word) -> bool:
    """A short particle or adverb (mal, doch, nur, da) has no clear one-word English prompt ("just, once"): it is
    always asked in its example sentence, once the kid has met it."""
    return (len(word.de) <= 4 and " " not in word.de and word.pos in ("adv", "other", "prep", "conj", "pron")
            and len(word.en) >= 2 and bool(word.example_de))


def ask_word(ctx, word: Word, kind: str, second_chance: bool = False) -> str:
    """A question about a word: usually a quiz either way; for words already met, sometimes the gap in its
    example sentence or listening to that sentence (settings: sentence_tasks). A leech (missed again and
    again) gets the sentence cue: a different way in works better than the same bare word."""
    state = ctx.profile.data["vocab"].get(word.id, {})
    if kind != "new" and srs.is_leech(state) and ctx.rng.random() < 0.5 and (other := confusable(ctx, word)):
        return discrimination_quiz(ctx, word, other, second_chance)
    if kind != "new" and (srs.is_leech(state) or ambiguous_prompt(word)) and (gap := sentences.find_gap(word)):
        return gap_quiz(ctx, word, gap, second_chance)
    if kind != "new" and word.example_de:
        shares = {**DEFAULTS["sentence_tasks"], **ctx.settings.get("sentence_tasks", {})}
        roll = ctx.rng.random()
        if roll < shares["gap"] and (gap := sentences.find_gap(word)):
            return gap_quiz(ctx, word, gap, second_chance)
        if shares["gap"] <= roll < shares["gap"] + shares["dictation"] and ctx.audio.can_speak:
            return dictation_quiz(ctx, word, second_chance)
    return quiz(ctx, word, ctx.rng.choice(("en2de", "de2en")), second_chance)


def todays_size(ctx) -> int:
    """Questions in today's warm-up: what fits in the day's minutes at this kid's pace, growing slowly with
    the days practised."""
    minutes = srs.session_minutes(ctx.settings, ctx.profile.data, ctx.today)
    return srs.warmup_size(ctx.settings, minutes, attempts.seconds_per_item(ctx.profile),
                           srs.practised_days(ctx.profile.data["days"], ctx.today))


def log_word(ctx, word: Word, context: str, outcome: str, schedule: str | None = None, claimed: bool = False) -> None:
    """Keep a typed answer about a word in the answer log (attempts.py). schedule: what it did to the word's box."""
    task = attempts.pending_task()
    attempts.record(ctx.profile, ctx.today, item=word.id, item_version=attempts.word_version(word),
                    competency=attempts.WORD_TASKS.get(task, "vocabulary.production"),
                    subcompetency=attempts.word_subcompetency(word), context=context,
                    score=attempts.graded(outcome), grader=attempts.GRADER, schedule=schedule,
                    store="vocab" if schedule else None, counted=outcome if schedule else None,
                    claimed_correct=claimed or None)


def log_speaking(ctx, word: Word, context: str, heard: bool, schedule: str | None = None) -> None:
    attempts.note(task="say")
    attempts.record(ctx.profile, ctx.today, item=word.id, item_version=attempts.word_version(word),
                    competency="speaking.pronunciation", subcompetency=attempts.word_subcompetency(word),
                    context=context, score=attempts.right_or_wrong(heard), grader=attempts.speech_grader(ctx),
                    schedule=schedule, store="vocab" if schedule else None, **take_diagnostics(heard))


STREAK = 5            # right in a row (first try): one "strengthen" question less today
SKIPS_IN_A_ROW = 3    # this many "?" in a row: the word card again, and the word comes back once more
AGAIN_AFTER = 4       # a word brought back for a guess or a skip comes this many questions later


def _bookmark(ctx, mark: dict, queue: list, queue_total: int, streak: int, skips: int, result, not_yet: list) -> None:
    """Today's warm-up bookmark: the questions still to come, the counts so far, saved at once."""
    mark.update(queue=[list(q) for q in queue], queue_total=queue_total, streak=streak, skips=skips,
                correct=result.correct, almost=result.almost, spoken=result.spoken,
                to_practise=[w.id for w in result.to_practise], not_yet=[w.id for w in not_yet])
    ctx.profile.save()


def _drop_practice(queue: list) -> bool:
    """The reward for a streak: the last "strengthen" question still to come is dropped. False: none left."""
    for i in range(len(queue) - 1, -1, -1):
        if queue[i][1] == "practice":
            del queue[i]
            return True
    return False


def _look_again(ctx, word: Word, skips: int) -> None:
    """Many "?" in a row: a proper look at the word before going on (it comes back in a moment)."""
    ui.clear()
    ui.title(f"{ctx.step}{skips} × {ui.DONT_KNOW} in a row", "take a good look at this one")
    console.print(f"[warn]{ui.DONT_KNOW} is fine now and then, but not every time. Look at this word carefully: "
                  "it comes back in a moment.[/]")
    console.print(Panel(word_details(word, hook_for(ctx, word)), border_style="yellow", padding=(0, 2)))
    hear(ctx, word.de)
    ui.keys({"": "I've got it"})


def run_warmup(ctx) -> WarmupResult | None:
    words = ctx.content.words
    attempts.start(ctx.profile)
    if not words:
        console.print("[warn]The vocabulary bank is empty. Add words to content/vocab/.[/]")
        return None
    states = ctx.profile.data["vocab"]
    reading_queue = ctx.profile.data["reading_words"]
    mark = resume.part(ctx, "warmup")
    if mark:
        # A warm-up left unfinished today: carry on with the cards and questions still to come.
        first_today = mark["first_today"]
        result = WarmupResult(extra_practice=not first_today, correct=mark["correct"], almost=mark["almost"],
                              spoken=mark["spoken"])
        result.to_practise = [words[wid] for wid in mark["to_practise"] if wid in words]
        not_yet: list[Word] = [words[wid] for wid in mark["not_yet"] if wid in words]
        cards = [wid for wid in mark["cards"] if wid in words]
        cards_total = mark["cards_total"]
        queue = [(wid, kind) for wid, kind in mark["queue"] if wid in words]
        queue_total = mark["queue_total"]
        from_reading = mark["from_reading"]
        ui.clear()
        ui.title(f"{ctx.step}{'Extra practice' if result.extra_practice else 'Warm-up'}", ui.plural(queue_total, "word"))
        console.print(f"[good]Carrying on where you stopped: {queue_total - len(queue)} of {queue_total} words done.[/]")
        console.print(ui.umlaut_tip())
        ui.keys({"": "carry on"})
    else:
        today = ctx.profile.day(ctx.today)
        first_today = not today.get("warmups")
        size = todays_size(ctx)
        due_now = sum(1 for s in states.values() if s.get("box", 0) >= 1 and s.get("due") and s["due"] <= ctx.today.isoformat())
        new_cap, why = srs.new_words_today(ctx.settings, size, ctx.profile.data["days"], states, ctx.today, due_now)
        # A second round the same day: another batch of new words and only words not asked yet today.
        new_allowed = max(0, new_cap - today.get("new", 0)) if first_today else max(0, new_cap)
        plan = srs.plan_session(states, words, goals.settings_for(ctx.settings, ctx.profile.data), ctx.today, size,
                                new_allowed, goals.allowed_words(words, ctx.profile.data), goals.topics(ctx.profile.data),
                                skip_asked_today=not first_today)
        # Key words of paragraphs already read come on top, in the day's first warm-up: new ones as new words,
        # known ones once more (extra practice) even if they aren't due.
        if not ctx.profile.data.get("reading_words_filled"):  # profiles from before: their paragraphs' words too
            books = ctx.profile.data["books"]
            for book in ctx.content.books:
                for unit in book.units:
                    if unit.kind == "text" and unit.n < books.get(book.id, {}).get("next", 1):
                        reading_queue.extend(wid for wid in unit.word_ids if wid not in reading_queue)
            ctx.profile.data["reading_words_filled"] = True
        reading_queue[:] = [wid for wid in reading_queue if wid in words]
        from_reading = srs.reading_words_due(words, reading_queue, int(ctx.settings["reading_words_per_day"])
                                             if first_today else 0)
        fresh = [wid for wid in from_reading if states.get(wid, {}).get("box", 0) == 0]
        again = [wid for wid in from_reading if wid not in fresh]
        # The day's new-word limit holds for reading words too: the rest wait in the queue for another day.
        fresh = fresh[:new_allowed]
        from_reading = fresh + again
        plan.new = (fresh + [wid for wid in plan.new if wid not in fresh])[:new_allowed]
        plan.reviews = [wid for wid in plan.reviews if wid not in again]
        plan.practice = [wid for wid in plan.practice if wid not in again]
        if plan.total + len(again) == 0:
            console.print("[warn]Nothing to practise yet. Do a normal warm-up first.[/]" if first_today else
                          "[good]You have practised every word that fits today. Come back tomorrow![/]")
            return None

        result = WarmupResult(extra_practice=not first_today)
        not_yet = []  # wrong or almost: they come back until they're right
        ui.clear()
        ui.title(f"{ctx.step}{'Extra practice' if result.extra_practice else 'Warm-up'}",
                 ui.plural(plan.total + len(again), "word"))
        parts = [f"{len(plan.new)} new" + (f" ({len(fresh)} from your reading)" if fresh else ""),
                 f"{len(plan.reviews)} to review", f"{len(plan.practice)} to strengthen",
                 f"{len(again)} again from your reading"]
        if plan.waiting and first_today:
            parts.append(f"{plan.waiting} more wait for tomorrow")
        if why and first_today:
            parts.append(why)
        console.print(" · ".join(p for p in parts if not p.startswith("0 ")))
        console.print(("First you [bold]memorise[/] the new words (no typing), then you [bold]type[/] every word."
                       if plan.new else "You [bold]type[/] every word.")
                      + " Each screen says what to do at the top.")
        if result.extra_practice:
            console.print("[hint]You've already done today's warm-up, so this is a second round: other words than "
                          "this morning, no word comes back. Words you miss come back sooner.[/]")
        console.print(ui.umlaut_tip())
        ui.keys({"": "start"})
        cards, cards_total = list(plan.new), len(plan.new)
        queue = ([(wid, "new") for wid in plan.new] + [(wid, "review") for wid in plan.reviews]
                 + [(wid, "practice") for wid in plan.practice] + [(wid, "reading") for wid in again])
        ctx.rng.shuffle(queue)
        known = [i for i, (wid, kind) in enumerate(queue) if kind != "new" and states.get(wid, {}).get("box", 0) >= srs.LEARNED_BOX]
        if known:
            queue.append(queue.pop(known[0]))  # end on a word they know: a good last moment
        queue_total = len(queue)
        mark = {"first_today": first_today, "cards": list(cards), "cards_total": cards_total,
                "queue": [list(q) for q in queue], "queue_total": queue_total, "from_reading": list(from_reading),
                "correct": 0, "almost": 0, "spoken": 0, "to_practise": [], "not_yet": []}
        resume.set_part(ctx, "warmup", mark)
        ctx.profile.save()

    for i, wid in enumerate(list(cards), cards_total - len(cards) + 1):
        show_card(ctx, words[wid], i, cards_total)
        mark["cards"].remove(wid)
        ctx.profile.save()

    streak, skips = mark.get("streak", 0), mark.get("skips", 0)
    while queue:
        wid, kind = queue[0]
        pos = queue_total - len(queue) + 1
        word, state = words[wid], ctx.profile.word_state(wid)
        auto = None
        ui.clear()  # a fresh screen per question, so earlier cards and answers can't be copied
        sub = ("once more: no guessing" if kind == "again" else "from your reading" if wid in from_reading
               else "a word to strengthen" if kind == "practice" else "")
        ui.title(f"{ctx.step}Word {pos} of {queue_total}", sub)
        spoken = False
        if kind not in ("new", "again") and ctx.audio.can_speak and ctx.rng.random() < ctx.settings["speak_chance"]:
            spoken = read_aloud(ctx, word)
            practised = spoken and kind == "review"
            if practised:
                srs.mark_practised(state, ctx.today)
            log_speaking(ctx, word, f"warmup.{kind}", spoken, "practised" if practised else None)
            if spoken:
                result.spoken += 1
            else:  # not heard: it's practised by typing instead
                console.print("[hint]I didn't hear it, so let's type it instead.[/]")
                ui.timed_keys({"": "type it"}, 2)
                ui.clear()
                ui.title(f"{ctx.step}Word {pos} of {queue_total}", sub)
        queue.pop(0)
        stopped = None  # a stop on the result screen: the grade is saved first
        if not spoken:
            LAST_TRY.update(skipped=False, guessed=False)
            try:
                outcome = auto = ask_word(ctx, word, kind)
            except QuitSession as stop:
                if not hasattr(stop, "outcome"):
                    raise  # stopped before answering
                stopped, outcome, auto = stop, stop.outcome, None
            claimed = outcome == ONCE_MORE
            if claimed and word not in not_yet:
                not_yet.append(word)  # an answer the app didn't know: one more go, so it can't skip a word
            if outcome in (AUTO_NEXT, ONCE_MORE):
                outcome = CORRECT
            # A word brought back for a guess or a skip ("again") was graded already: practice only.
            schedule = None if kind == "again" else "practice" if kind in ("practice", "reading") else "result"
            if schedule:
                (srs.apply_practice if schedule == "practice" else srs.apply_result)(state, outcome, ctx.today)
            log_word(ctx, word, f"warmup.{kind}", outcome, schedule, claimed)
            if kind != "again":  # a word brought back for a guess or a skip doesn't count twice
                result.correct += outcome == CORRECT
                result.almost += outcome == ALMOST
                ctx.profile.count(ctx.today, words=1, right=int(outcome == CORRECT), almost=int(outcome == ALMOST),
                                  new=int(kind == "new"))
            if outcome == WRONG and kind != "again":
                result.to_practise.append(word)
            if outcome != CORRECT and word not in not_yet:
                not_yet.append(word)
            skips = skips + 1 if LAST_TRY["skipped"] else 0
            streak = streak + 1 if outcome == CORRECT and not claimed else 0
            _bookmark(ctx, mark, queue, queue_total, streak, skips, result, not_yet)  # graded: never asked twice
            if outcome == WRONG and kind != "again":
                if srs.is_leech(state) and not stopped:
                    ask_hook(ctx, word)
            # Effort: right answers in a row make the warm-up shorter; guesses and many "?" make it longer.
            if streak and streak % STREAK == 0 and _drop_practice(queue):
                queue_total -= 1
                console.print(f"[good]{icon('party')} {STREAK} in a row! One question less today.[/]")
            if kind != "again" and (LAST_TRY["guessed"] or skips >= SKIPS_IN_A_ROW):
                queue.insert(min(len(queue), AGAIN_AFTER), (wid, "again"))
                queue_total += 1
                _bookmark(ctx, mark, queue, queue_total, streak, skips, result, not_yet)  # kept if they quit now
                if skips >= SKIPS_IN_A_ROW and not stopped:
                    _look_again(ctx, word, skips)
        if wid in reading_queue:
            reading_queue.remove(wid)  # met again: done (it stays in the normal repetition schedule)
        # The bookmark moves past this word and keeps the counts so far (and any drop or requeue).
        _bookmark(ctx, mark, queue, queue_total, streak, skips, result, not_yet)
        if stopped:
            raise stopped
        if auto == AUTO_NEXT:
            ui.pause(auto_seconds(ctx, "right"), skippable=True)

    resume.clear(ctx, "warmup")
    # Every word is graded: the warm-up counts now, even if they stop during the repeats.
    if first_today:  # extra practice never uses up the next day's first warm-up
        resume.finishing_day(ctx)
    ctx.profile.count(ctx.today, warmups=1)
    ctx.profile.save()
    if not_yet:  # bookmarked before the extras: stopping in them must not forget the missed words
        resume.set_part(ctx, "repeats", {"words": [w.id for w in not_yet]})
        ctx.profile.save()
    run_extras(ctx, result, first_today)
    repeat_missed(ctx, result, not_yet)
    return result


def run_extras(ctx, result: WarmupResult, first_today: bool) -> None:
    """The day's verbs, der/die/das and grammar, after the words. The first warm-up's extras are kept in today's
    bookmark until they're done: a kid who stops halfway gets the rest (and only the rest) on the next warm-up
    the same day. Graded before the practice-only repeats, so stopping during the repeats loses nothing."""
    owed = first_today or resume.part(ctx, "extras") is not None
    if first_today:
        resume.set_part(ctx, "extras", {})
        ctx.profile.save()
    result.verbs = verbs.run_verbs(ctx, owed)
    result.genders = genders.run_genders(ctx, owed)
    result.grammar = grammar.run_grammar(ctx, owed)
    resume.clear(ctx, "extras")
    ctx.profile.save()


def finish_extras(ctx) -> None:
    """Back the same day after stopping in the first warm-up's extras: just the rest of them."""
    result = WarmupResult(extra_practice=True)
    if resume.part(ctx, "extras") is not None:
        run_extras(ctx, result, False)
    repeat_missed(ctx, result, [])


def repeat_missed(ctx, result: WarmupResult, words: list[Word]) -> None:
    """Everything missed, again until it sticks. What is still owed is bookmarked, with anything left over from
    a lesson stopped during the repeats."""
    before = resume.part(ctx, "repeats") or {}
    owed = {"words": [w.id for w in words], "verbs": list(result.verbs.missed),
            "genders": list(result.genders.missed), "grammar": [asdict(i) for i in result.grammar.missed]}
    for kind, items in owed.items():
        items[:0] = [i for i in before.get(kind, []) if i not in items]
    if not any(owed.values()):
        return
    resume.set_part(ctx, "repeats", owed)
    ctx.profile.save()
    words = [ctx.content.words[w] for w in owed["words"] if w in ctx.content.words]
    verb_keys = [k for k in owed["verbs"] if k.split("|")[0] in ctx.content.verbs]
    nouns = [w for w in owed["genders"] if w in ctx.content.words and genders.eligible(ctx.content.words[w])]
    items = [grammar.Item(**d) for d in owed["grammar"]]
    for kind, left, again, stored in (("words", words, repeat_until_right, lambda w: w.id),
                                      ("verbs", verb_keys, verbs.repeat_verbs, str),
                                      ("genders", nouns, genders.repeat_genders, str),
                                      ("grammar", items, grammar.repeat_grammar, asdict)):
        try:
            again(ctx, left)  # takes off what sticks
        finally:
            owed[kind] = [stored(i) for i in left]
            ctx.profile.save()
        owed[kind] = []  # the rounds are over: anything still missed comes back on its schedule
    resume.clear(ctx, "repeats")
    ctx.profile.save()


def repeat_until_right(ctx, words: list[Word]) -> None:
    """Missed words come back, shuffled, round after round until each one sticks (repeats.py has the limits:
    5 rounds, about 10 minutes in all). Kind to the kid: almost right (a small slip) counts as stuck, and from
    round SHOW_FROM_ROUND a word still missed shows its answer first. Just for practice: the score and the
    schedule were already saved."""
    def ask(word: Word, round_no: int, i: int, n: int) -> bool:
        title = f"{ctx.step}Again until it sticks · round {round_no} · {i} of {n}"
        if round_no >= repeats.SHOW_FROM_ROUND:
            repeats.show_first(ctx, title, word_details(word, hook_for(ctx, word)), word.de)
        ui.clear()
        ui.title(title, "just for practice, no score")
        outcome = quiz(ctx, word, ctx.rng.choice(("en2de", "de2en")), second_chance=True)
        log_word(ctx, word, "warmup.repeat", CORRECT if outcome in (AUTO_NEXT, ONCE_MORE) else outcome,
                 claimed=outcome == ONCE_MORE)
        if outcome == AUTO_NEXT:
            ui.pause(auto_seconds(ctx, "right"), skippable=True)
        return outcome in (AUTO_NEXT, CORRECT, ALMOST, ONCE_MORE)  # a claim counts here too (it's logged for review)

    repeats.run(ctx, words, ask, lambda w: f"{w.de} = {', '.join(w.en[:2])}")