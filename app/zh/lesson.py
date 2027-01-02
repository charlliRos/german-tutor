"""Today's Chinese lesson: the words that are due, a few new ones, then the misses again until right.

Progress lives in profile.data["zh"]: {"words": {word id: srs state}, "days": {date: counts}}. It is kept apart
from the German course. Only the first answer of a day moves a word's box.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta

from rich.markup import escape
from rich.panel import Panel

from .. import attempts, config, sfx, speaking, srs, ui
from ..mascot import celebration
from ..answers import ALMOST, CORRECT, WRONG
from . import flags, hanzi, pinyin, quiz, recordings
from .words import Word

KNOWN_WORDS = 200   # first words of the list a kid already knows on starting (config "zh_known_words")
KNOWN_BOX = 2
KNOWN_SPREAD = 20   # their first reviews are spread over this many days
LESSON_WORDS = 90   # words in a daily lesson (config "zh_lesson_words")
NEW_PER_DAY = 8     # new words on the first days (config "zh_new_words")
NEW_MAX = 12        # ... one more every 3 days practised, up to this many (config "zh_new_words_max")
FOLLOW_UPS = 2      # a new word is asked again this many times in other ways, later in the same lesson
MAX_ROUNDS = 3      # most times the lesson goes through its words (config "zh_lesson_max_rounds")
IDLE_CAP = 120      # seconds: a longer wait at one question is time away, not practice
PART_CAP = 600      # ... the same for a whole grammar review, story or exam part
MAX_TRIES = 5   # a missed word comes back at most this often in one lesson
CHOICES = 4
GRADER = "zh-v1"


@dataclass
class ZhContext:
    settings: dict
    words: list[Word]
    profile: object
    rng: object
    today: date
    audio: object = None
    clock: Callable[[], date] | None = None  # the day a finished lesson counts for (None: today)
    last: dict = field(default_factory=dict)  # extra facts about the last answer, for its log line
    timer: Callable[[], float] = time.monotonic  # seconds, to measure the lesson


def state(profile) -> dict:
    zh = profile.data.setdefault("zh", {})
    zh.setdefault("words", {})
    zh.setdefault("days", {})
    return zh


def streak(profile, today: date) -> int:
    """Days in a row with a finished Chinese lesson (today may still be open)."""
    return profile.chinese_streak(today)


def day_counts(ctx: ZhContext) -> dict:
    return state(ctx.profile)["days"].setdefault(ctx.today.isoformat(), {"new": 0, "answered": 0, "right": 0})


def start_known(ctx: ZhContext) -> None:
    """Once for each kid: the first words of the list count as known already (the kids are past the beginning).
    They are reviewed like any other known word, so one that isn't known after all drops back and is practised.
    Words the kid had started keep their own state."""
    zh = state(ctx.profile)
    if "known" in zh:
        return
    zh["known"] = int(ctx.settings.get("zh_known_words", KNOWN_WORDS))
    for i, word in enumerate(ctx.words[:zh["known"]]):
        due = ctx.today + timedelta(days=i % KNOWN_SPREAD)
        zh["words"].setdefault(word.id, {**srs.new_state(), "box": KNOWN_BOX, "due": due.isoformat()})
    ctx.profile.save()


def follow_up_kinds(ctx: ZhContext, word: Word) -> list[str]:
    """Other ways to ask a word that was just taught as a meaning, different from each other."""
    kinds = kinds_for(ctx, word, 2)
    ctx.rng.shuffle(kinds)
    out: list[str] = []
    for k in kinds:
        if k not in out:
            out.append(k)
    return out[:FOLLOW_UPS]


def lesson_size(ctx: ZhContext) -> int:
    """Words in a lesson. The same every day, so the lesson doesn't grow with the words known."""
    return int(ctx.settings.get("zh_lesson_words", LESSON_WORDS))


def new_per_day(ctx: ZhContext) -> int:
    """New words a day: `zh_new_words` to begin with, one more every 3 days practised, up to `zh_new_words_max`."""
    start = int(ctx.settings.get("zh_new_words", NEW_PER_DAY))
    today = ctx.today.isoformat()
    practised = sum(1 for d, c in state(ctx.profile)["days"].items() if d < today and c.get("done"))
    return max(start, min(int(ctx.settings.get("zh_new_words_max", NEW_MAX)), start + practised // 3)) if start else 0


def plan(ctx: ZhContext) -> tuple[list[Word], list[Word]]:
    """(words due for review, new words still to teach today). Due words come first (most overdue first); new
    words only take the room they leave, as in the German warm-up."""
    states, today = state(ctx.profile)["words"], ctx.today.isoformat()
    due = sorted((w for w in ctx.words if w.id in states and states[w.id]["due"] <= today),
                 key=lambda w: states[w.id]["due"])
    room = max(0, new_per_day(ctx) - day_counts(ctx)["new"])
    new = [w for w in ctx.words if w.id not in states][:min(room, max(0, lesson_size(ctx) - len(due)))]
    return due[:max(0, lesson_size(ctx) - len(new))], new


def extra_practice(ctx: ZhContext, due: list[Word], new: list[Word]) -> list[Word]:
    """Words already started but not due, to fill the lesson up to its size: the ones that keep slipping and
    the least recent first. Only in the day's first lesson. They never move a word's box up (srs.apply_practice)."""
    if day_counts(ctx).get("done"):
        return []
    states, today = state(ctx.profile)["words"], ctx.today.isoformat()
    taken = {w.id for w in due}
    rest = [w for w in ctx.words if w.id in states and w.id not in taken]
    rest.sort(key=lambda w: (states[w.id].get("last") == today, not srs.is_leech(states[w.id]),
                             states[w.id].get("box", 0), states[w.id].get("last") or ""))
    return rest[:max(0, lesson_size(ctx) - len(due) - len(new))]


def bonus_plan(ctx: ZhContext) -> tuple[list[Word], list[Word], list[Word]]:
    """A second lesson on the same day: (due words not asked yet today, other known words not asked yet today,
    a new batch of unseen words). Nothing asked earlier today comes back."""
    states, today = state(ctx.profile)["words"], ctx.today.isoformat()
    size = lesson_size(ctx)
    fresh = [w for w in ctx.words if w.id in states and states[w.id].get("last") != today]
    new = [w for w in ctx.words if w.id not in states][:min(new_per_day(ctx), size)]
    due = sorted((w for w in fresh if states[w.id]["due"] <= today), key=lambda w: states[w.id]["due"])
    due = due[:max(0, size - len(new))]
    taken = {w.id for w in due}
    rest = [w for w in fresh if w.id not in taken and w.id not in {n.id for n in new}]
    rest.sort(key=lambda w: (not srs.is_leech(states[w.id]), states[w.id].get("box", 0), states[w.id].get("last") or ""))
    return due, rest[:max(0, size - len(due) - len(new))], new


# ----- one question -------------------------------------------------------------------------------------------

def kind_for(ctx: ZhContext, word: Word, box: int) -> str:
    """New words are recognised; known ones are recalled, typed in pinyin, heard, put back in their sentence, or
    given a measure word."""
    if box <= 1:
        return "meaning"
    return ctx.rng.choice(kinds_for(ctx, word, box))


def kinds_for(ctx: ZhContext, word: Word, box: int) -> list[str]:
    """The kinds of question a word of this box can be asked."""
    kinds = ["recall", "pinyin"]
    if word.measure:
        kinds.append("measure")
    if can_listen(ctx, word):
        kinds += ["listen", "pinyin"]
    if word.example:
        kinds.append("gap")
        if ctx.audio is not None and ctx.audio.can_speak:
            kinds.append("sentence")
    if state(ctx.profile).get("can_type"):
        kinds.append("write")
        if box >= 3 and word.example and ctx.audio is not None and ctx.audio.can_speak:
            kinds.append("dictation")
    return kinds


def senses(word: Word) -> set[str]:
    return {s.strip().lower() for s in word.en.split(";")}


def choices(ctx: ZhContext, word: Word, field: str) -> list[str]:
    """The right `field` and three others from words of the same level and kind where there are enough."""
    right, mine = getattr(word, field), senses(word)
    other = [w for w in ctx.words if w.level == word.level and not senses(w) & mine]  # nothing that is also right
    alike = [w for w in other if w.pos == word.pos and len(w.hanzi) == len(word.hanzi)]
    pool = sorted({getattr(w, field) for w in alike} - {right})
    if len(pool) < CHOICES - 1:
        pool = sorted({getattr(w, field) for w in other} - {right})
    options = ctx.rng.sample(pool, CHOICES - 1) + [right]
    ctx.rng.shuffle(options)
    return options


def can_listen(ctx: ZhContext, word: Word) -> bool:
    """A real recording and somewhere to play it. Questions about sound and tones are only asked then: the
    computer voice says tones 1 and 4 alike."""
    return getattr(ctx.audio, "sd", None) is not None and word.id in recordings.index()


def hear(ctx: ZhContext, word: Word) -> None:
    """The recording; the computer voice only when there is none."""
    clip = recordings.load(word) if getattr(ctx.audio, "sd", None) is not None else None
    if clip is None:
        speaking.hear(ctx, word.hanzi)
        return
    try:
        ctx.audio.play(*clip, stop_when=ui.key_pressed)
    except KeyboardInterrupt:
        ui.console.print("[hint](stopped)[/]")
    ui.drop_enters()


def word_sound(ctx: ZhContext, word: Word):
    """What plays the word again, or None without sound."""
    if can_listen(ctx, word) or ctx.audio is not None and ctx.audio.can_speak:
        return lambda: hear(ctx, word)
    return None


def example_sound(ctx: ZhContext, word: Word) -> dict:
    """The e key for a screen that shows the word's example sentence."""
    play = quiz.sound(ctx, word.example[0]) if word.example else None
    return {"e": ("hear the example", play)} if play else {}


def details(word: Word) -> str:
    lines = [f"[bold]{escape(word.hanzi)}[/]   [key]{escape(pinyin.marks(word.pinyin))}[/]   [hint]{escape(word.pinyin)}[/]",
             escape(word.en)]
    if word.measure:
        lines.append(f"[hint]measure word:[/] {escape(' / '.join(word.measure))}")
    if word.example:
        sentence, said, english = word.example
        lines += ["", escape(sentence), f"[hint]{escape(pinyin.marks(said))}[/]", escape(english)]
    return "\n".join(lines)


def _pick(options: list[str], play=None) -> str:
    return quiz.pick(options, play=play)


def _type_pinyin() -> str:
    while True:
        typed = hanzi.ask_pinyin("Pinyin with tone numbers (like ni3 hao3):")
        if typed:
            return "" if typed == ui.DONT_KNOW else typed
        ui.console.print(f"[hint]Type your answer, or {ui.DONT_KNOW} if you don't know.[/]")


def ask(ctx: ZhContext, word: Word, kind: str, heading: str) -> str:
    """Ask, show whether it was right, and return CORRECT, ALMOST (only a tone wrong) or WRONG."""
    ctx.last = {}
    asked = None  # what r plays on the result screen when the question was a sentence; otherwise the word
    ui.clear()
    ui.title(heading)
    shown = f"[bold]{escape(word.hanzi)}[/]"
    if kind == "meaning":
        ui.console.print(Panel(f"{shown}   {escape(pinyin.marks(word.pinyin))}", expand=False, padding=(1, 3)))
        hear(ctx, word)
        ui.console.print("What does it mean?")
        outcome = CORRECT if _pick(choices(ctx, word, "en"), word_sound(ctx, word)) == word.en else WRONG
    elif kind == "recall":
        ui.console.print(f"Which one means [bold]{escape(word.en)}[/]?")
        outcome = CORRECT if _pick(choices(ctx, word, "hanzi")) == word.hanzi else WRONG
    elif kind == "gap":
        sentence, _, english = word.example
        ui.console.print(f"[hint]{escape(english)}[/]\n  [bold]{escape(sentence.replace(word.hanzi, '___'))}[/]")
        options = [o for o in choices(ctx, word, "hanzi") if o == word.hanzi or o not in sentence]
        outcome = CORRECT if _pick(options) == word.hanzi else WRONG
    elif kind == "sentence":
        sentence, _, english = word.example
        others = sorted({w.example[2] for w in ctx.words if w.example and w.level == word.level} - {english})
        options = ctx.rng.sample(others, min(CHOICES - 1, len(others))) + [english]
        ctx.rng.shuffle(options)
        ui.console.print("Listen to the sentence. What does it mean?")
        speaking.hear(ctx, sentence)
        asked = quiz.sound(ctx, sentence)
        outcome = CORRECT if _pick(options, asked) == english else WRONG
    elif kind == "write":
        play = (lambda: hear(ctx, word)) if can_listen(ctx, word) else None
        ui.console.print(f"Write it in characters: [bold]{escape(word.en)}[/]")
        if play:
            ui.console.print(f"[hint]r or Enter = hear it again · {ui.DONT_KNOW} = don't know[/]")
            play()
        else:
            ui.console.print(f"[key]{escape(pinyin.marks(word.pinyin))}[/]")
        typed = hanzi.read(play)
        ctx.last = {"task": kind, "response": typed}
        outcome = hanzi.grade_word(ctx.words, typed, word)
    elif kind == "dictation":
        sentence, _, english = word.example
        ui.console.print(f"Listen, and write the sentence in characters.\n[hint]{escape(english)}[/]")
        ui.console.print(f"[hint]r or Enter = hear it again · {ui.DONT_KNOW} = don't know[/]")
        speaking.hear(ctx, sentence)
        asked = quiz.sound(ctx, sentence)
        typed = hanzi.read(lambda: speaking.hear(ctx, sentence))
        ctx.last = {"task": kind, "response": typed}
        outcome = hanzi.grade_sentence(typed, sentence)
    elif kind == "measure":
        ui.console.print(f"Which measure word goes with {shown} ({escape(word.en)})?\n  一 ___ {escape(word.hanzi)}")
        others = sorted({m for w in ctx.words for m in w.measure} - set(word.measure) - {"个"})  # 个 goes with nearly any noun
        options = ctx.rng.sample(others, CHOICES - 1) + [word.measure[0]]
        ctx.rng.shuffle(options)
        outcome = CORRECT if _pick(options) in word.measure else WRONG
    else:
        again = None
        if kind == "listen":
            ui.console.print("Listen, and type what you hear.  [hint]r = hear it again[/]")
            hear(ctx, word)
            again = word_sound(ctx, word)
        else:
            ui.console.print(Panel(f"{shown}\n[hint]{escape(word.en)}[/]", expand=False, padding=(1, 3)))
        outcome = pinyin.check(speaking.ask_with_sound(_type_pinyin, again), word.pinyin)

    message = {CORRECT: f"[good]{ui.icon('ok')} Right![/]",
               ALMOST: f"[warn]{ui.icon('almost')} Right sounds, but check the tones.[/]",
               WRONG: f"[bad]{ui.icon('bad')} Not quite.[/]"}[outcome]
    written = kind in ("write", "dictation")
    if written and outcome == ALMOST:
        message = f"[warn]{ui.icon('almost')} Same sound, but a different character.[/]"
    ui.console.print(message)
    ui.console.print(Panel(details(word), expand=False, padding=(0, 2),
                           border_style="green" if outcome == CORRECT else "red"))
    hear(ctx, word)
    with ui.graded(outcome):
        if outcome == CORRECT:
            ui.pause(1.5, skippable=True)
        else:
            options = {"": "next"}
            if written:
                options[ui.CLAIM_KEY] = ui.CLAIM_LABEL
                ui.claim_line("then it counts")
            sounds = speaking.replay(asked or word_sound(ctx, word))
            if kind != "sentence" and kind != "dictation":  # there r already plays a sentence
                sounds |= example_sound(ctx, word)
            if flags.keys(ctx, options, f"lesson.{kind}", word.id, word, sounds) == ui.CLAIM_KEY:
                ctx.last.update(claimed_correct=True, machine_verdict=outcome)
                outcome = CORRECT
    return outcome


def show_card(ctx: ZhContext, word: Word, heading: str) -> None:
    """A new word: look, listen, say it after the voice."""
    ui.clear()
    ui.title(heading, "New word")
    ui.console.print(Panel(details(word), expand=False, padding=(1, 3), border_style="cyan"))
    hear(ctx, word)
    options = {"": "next"}
    if ctx.audio.can_record:
        options["s"] = "say it and compare"
    options[flags.KEY] = flags.LABEL
    sounds = speaking.replay(word_sound(ctx, word)) | example_sound(ctx, word)
    while True:
        choice = speaking.keys_with_sound(options, sounds)
        if choice == flags.KEY:
            flags.mark(ctx, "card", word.id, word)
            del options[flags.KEY]
        elif choice == "s":
            recording = speaking.record_for(ctx, speaking.record_seconds_for(ctx, word.hanzi))
            if recording is not None:
                ctx.audio.play(*recording)
                hear(ctx, word)
        else:
            return


# ----- the lesson ---------------------------------------------------------------------------------------------

def _answer(ctx: ZhContext, word: Word, kind: str, outcome: str, first: bool, context: str,
            practice: bool = False) -> None:
    states = state(ctx.profile)["words"]
    if first:
        if practice:
            srs.apply_practice(states.setdefault(word.id, srs.new_state()), outcome, ctx.today)
        else:
            srs.apply_result(states.setdefault(word.id, srs.new_state()), outcome, ctx.today)
        counts = day_counts(ctx)
        counts["answered"] += 1
        counts["right"] += outcome == CORRECT
    attempts.record(ctx.profile, ctx.today, item=word.id, item_version=attempts.version(word.pinyin, word.en),
                    competency=f"zh.{kind}", subcompetency=f"hsk{word.level}", context=context,
                    score=attempts.graded(outcome), grader=GRADER, **ctx.last)
    ctx.profile.save()


CHEERS = [  # (Chinese, English): the Chinese class's party page, with Fritz & Pip as in the German class
    ("做得好！", "Great work today!"),
    ("太棒了！", "You were wonderful!"),
    ("真厉害！", "That was impressive!"),
    ("加油，你做到了！", "You did it!"),
    ("今天学完了！", "Today's lesson is done!"),
]


def celebrate(ctx: ZhContext) -> None:
    """The party page after the whole daily lesson (words, grammar, story and exam practice) is done."""
    ui.clear()
    days = streak(ctx.profile, ctx.today)
    facts = [f"{ui.icon('fire')} {ui.plural(days, 'day')} in a row"] if days else []
    ui.console.print(celebration(getattr(ctx.profile, "name", ""), facts, width=ui.console.width, cheers=CHEERS))
    sfx.play(ctx.audio, "right")
    ui.keys({"": "see today's results"})


@contextmanager
def timed(ctx: ZhContext, counts: dict, cap: int = IDLE_CAP):
    """Add the time spent inside to the day's practice seconds."""
    began = ctx.timer()
    try:
        yield
    finally:
        counts["seconds"] = counts.get("seconds", 0) + round(min(ctx.timer() - began, cap))


def practise_again(ctx: ZhContext, mark: dict, words: dict[str, Word], counts: dict) -> None:
    """The lesson's words again, for a lesson of about the day's minutes: it stops after MAX_ROUNDS times through,
    or sooner once those minutes are used, so it doesn't grow with the words known. Each round has another order,
    and each word is asked in another way than the time before. Practice only: the first answer of the day has
    already moved the box."""
    goal = 60 * srs.session_minutes({**config.DEFAULTS, **ctx.settings}, ctx.profile.data, ctx.today)
    repeats = mark.setdefault("repeats", {"round": 1, "left": [], "before": {}})
    before = repeats["before"]
    while counts.get("seconds", 0) < goal:
        if not repeats["left"]:
            if repeats["round"] >= int(ctx.settings.get("zh_lesson_max_rounds", MAX_ROUNDS)):
                return
            repeats["round"] += 1
            repeats["left"] = [i for i in mark["words"] if i in words]
            if not repeats["left"]:
                return
            ctx.rng.shuffle(repeats["left"])
        word = words.get(repeats["left"][0])
        if word is None:  # no longer in the word list
            repeats["left"].pop(0)
            continue
        box = state(ctx.profile)["words"].get(word.id, {}).get("box", 0)
        kinds = kinds_for(ctx, word, max(box, 2))
        kind = ctx.rng.choice([k for k in kinds if k != before.get(word.id)] or kinds)
        try:
            with timed(ctx, counts):
                outcome, stopped = ui.ask_graded(lambda: ask(ctx, word, kind, f"Practice round {repeats['round']}"))
        except ui.QuitSession:
            ctx.profile.save()
            raise
        repeats["left"].pop(0)
        before[word.id] = kind
        _answer(ctx, word, kind, outcome, False, "zh.lesson")  # saves the bookmark too
        if stopped:
            raise stopped


def bookmark(ctx: ZhContext) -> dict | None:
    """Today's unfinished lesson, to carry on where the kid stopped. Another day's is dropped."""
    mark = state(ctx.profile).get("resume")
    if mark and mark.get("date") != ctx.today.isoformat():
        state(ctx.profile).pop("resume")
        return None
    return mark


def new_lesson(ctx: ZhContext) -> dict | None:
    """Plan a lesson and bookmark it. None: there is nothing to give."""
    bonus = bool(day_counts(ctx).get("done"))  # today's lesson is finished: a second one gives other words
    if bonus:
        due, more, new = bonus_plan(ctx)
    else:
        due, new = plan(ctx)
        more = extra_practice(ctx, due, new)
    ctx.rng.shuffle(due)
    queue = [[w.id, False, None] for w in due + more] + [[w.id, True, None] for w in new]
    if not queue:
        ui.console.print("[good]Nothing is due. Come back tomorrow![/]")
        if bonus:  # nothing left that was not asked today: no second helping of stories and exams
            ui.keys({"": "back to the menu"})
            return None
    mark = {"date": ctx.today.isoformat(), "bonus": bonus, "stage": "words", "queue": queue,
            "words": [w.id for w in due + more + new], "practice": [w.id for w in more], "tries": {}, "done": 0}
    state(ctx.profile)["resume"] = mark
    return mark


def word_round(ctx: ZhContext, mark: dict, words: dict[str, Word], today: dict) -> None:
    """The day's words. The bookmark is up to date before every save, so nothing is asked twice and nothing is
    lost when the kid stops or closes the window."""
    queue, tries = mark["queue"], mark["tries"]
    while queue:
        wid, is_new, forced = queue[0]
        word = words.get(wid)
        if word is None:  # no longer in the word list
            queue.pop(0)
            continue
        heading = f"Question {mark['done'] + 1} of {mark['done'] + len(queue)}"
        first = word.id not in tries
        if is_new and first:
            with timed(ctx, today):
                show_card(ctx, word, heading)
            day_counts(ctx)["new"] += 1
        box = state(ctx.profile)["words"].get(word.id, {}).get("box", 0)
        kind = forced or kind_for(ctx, word, box)
        try:
            with timed(ctx, today):
                outcome, stopped = ui.ask_graded(lambda: ask(ctx, word, kind, heading))
        except ui.QuitSession:  # stopped before answering
            if is_new and first:
                day_counts(ctx)["new"] -= 1  # shown but never asked: it is new again next time
            ctx.profile.save()
            raise
        queue.pop(0)
        if not forced:
            tries[word.id] = tries.get(word.id, 0) + 1
        if is_new and first:  # the same word again later, asked in other ways
            for n, k in enumerate(follow_up_kinds(ctx, word)):
                queue.insert(min(len(queue), 4 + 5 * n), [word.id, False, k])
        if outcome != CORRECT and tries[word.id] < MAX_TRIES:
            queue.insert(min(len(queue), 3), [word.id, False, None])
        else:
            mark["done"] += 1
        _answer(ctx, word, kind, outcome, first, "zh.lesson", word.id in mark["practice"])  # saves the bookmark too
        if stopped:
            raise stopped


def run_lesson(ctx: ZhContext) -> None:
    mark = bookmark(ctx) or new_lesson(ctx)
    if mark is None:
        return
    from . import daily, grammar  # they build on this module
    words = {w.id: w for w in ctx.words}
    today = lesson_counts = day_counts(ctx)  # lesson_counts: what this lesson's words are counted in

    def reach(stage: str) -> None:
        mark["stage"] = stage
        ctx.profile.save()

    if mark["stage"] == "words":
        word_round(ctx, mark, words, today)
        if ctx.clock:
            ctx.today = ctx.clock()  # a lesson finished after midnight counts for the new day
        if today is not day_counts(ctx):  # the time already spent comes along
            day_counts(ctx)["seconds"] = today.get("seconds", 0)
            lesson_counts, today = today, day_counts(ctx)
        mark["date"] = ctx.today.isoformat()
        day_counts(ctx)["done"] = True
        reach("review")
    if mark["stage"] == "review":
        with timed(ctx, today, PART_CAP):
            grammar.review(ctx)
        reach("point")
    if mark["stage"] == "point":
        if not mark["bonus"]:
            with timed(ctx, today, PART_CAP):
                grammar.todays_point(ctx)
        reach("story")
    for part, after in (("story", "exam"), ("exam", "repeats")):
        if mark["stage"] == part:
            with timed(ctx, today, PART_CAP):
                daily.extras(ctx, part)
            reach(after)
    if not mark["bonus"]:  # a second lesson is a voluntary extra and stays short
        practise_again(ctx, mark, words, today)  # the day is already marked done: quitting here keeps it
    state(ctx.profile).pop("resume", None)
    ctx.profile.save()
    celebrate(ctx)
    ui.console.print(f"[good]Lesson done![/] {lesson_counts['right']} of {lesson_counts['answered']} right the first time. "
                     f"Days in a row: {streak(ctx.profile, ctx.today)}")
    ui.keys({"": "back to the menu"})
