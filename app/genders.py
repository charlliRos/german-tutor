"""der, die or das? A quick drill on the nouns the kid has already started, on the words' ladder.

A noun joins once its word has been answered in the warm-up (most common first). Misses come back at the
end until they're right. A wrong answer shows the ending rule when there is one (-ung is always die).
"""
from __future__ import annotations

from rich.panel import Panel
from rich.text import Text

from . import attempts, repeats, resume, sfx, srs, ui
from .answers import CORRECT, WRONG, normalize
from .speaking import hear
from .ui import QuitSession, console, icon
from .verbs import NEXT_SECONDS, WRONG_SECONDS, VerbResult

ARTICLES = ("der", "die", "das")
CHOICES = {"1": "der", "2": "die", "3": "das"}

# (endings, article, how sure): shown after a wrong answer when the noun follows the rule.
RULES = [
    (("ung", "heit", "keit", "schaft"), "die", "always"),
    (("chen", "lein"), "das", "always"),
    (("ion", "tät", "ik", "ei", "ie", "ur", "enz", "anz", "ade", "age", "ette"), "die", "usually"),
    (("ment", "um", "ma", "nis", "tum"), "das", "usually"),
    (("ling", "ismus", "or", "ig", "ich", "ant", "ent", "ist", "eur"), "der", "usually"),
    (("e",), "die", "often"),
]


def gender_progress(states: dict) -> str:
    """"40 started · 12 learned"."""
    learned = sum(1 for s in states.values() if s.get("box", 0) >= srs.LEARNED_BOX)
    return f"{len(states)} nouns started · [good]{learned} learned[/]" if states else "[hint]none yet[/]"


def split(de: str) -> tuple[str, str] | None:
    """('der', 'Tisch') for a single noun with one clear gender, else None."""
    parts = de.split()
    if len(parts) != 2 or parts[0] not in ARTICLES:
        return None
    return parts[0], parts[1]


def eligible(word) -> bool:
    """A noun with one gender and a singular (not die Eltern, not der/das Joghurt)."""
    if word.pos != "noun" or not split(word.de):
        return False
    article, noun = split(word.de)
    if word.plural and normalize(word.plural) == normalize(word.de):
        return False  # plural only: die Leute
    if "plural" in word.note.lower() and "only" in word.note.lower():
        return False
    return not any(alt.split()[-1] == noun and alt.split()[0] != article for alt in word.de_alt if split(alt))


def _ending_rule(noun: str) -> str:
    """The ending rule a noun falls under, e.g. "-ung", or "" (the subcompetency in the answer log)."""
    for endings, _, _ in RULES:
        if ending := next((e for e in endings if noun.lower().endswith(e)), None):
            return f"-{ending}"
    return ""


def rule_tip(noun: str, article: str) -> str:
    for endings, rule_article, sure in RULES:
        ending = next((e for e in endings if noun.lower().endswith(e)), None)
        if ending and rule_article == article:
            return f"Tip: nouns ending in -{ending} are {sure} {article}."
    return ""


def plan(ctx, first_today: bool) -> list[str]:
    """Word ids for today: due ones, then (in the day's first warm-up) nouns started but not drilled yet."""
    states, vocab, words = ctx.profile.data["genders"], ctx.profile.data["vocab"], ctx.content.words
    today = ctx.today.isoformat()
    due = sorted((wid for wid, s in states.items()
                  if wid in words and s.get("box", 0) >= 1 and s.get("due") and s["due"] <= today),
                 key=lambda wid: states[wid]["due"])
    due = due[:int(ctx.settings.get("due_cards_max", 30))]  # most overdue first: the rest waits
    new = []
    if first_today:
        started = [w for wid, s in vocab.items() if s.get("box", 0) >= 1 and wid not in states
                   and (w := words.get(wid)) and eligible(w)]
        room = int(ctx.settings["genders_per_day"])
        if ctx.settings.get("new_item_budget"):  # new words and new verb cards use the day's budget first
            used = ctx.profile.day(ctx.today).get("new", 0) + 2 * int(ctx.settings.get("verbs_per_day", 0))
            room = min(room, max(1, int(ctx.settings["new_item_budget"]) - used))
        new = [w.id for w in sorted(started, key=lambda w: (w.rank, w.id))][:room]
    return due + new


def card(ctx, word, heading: str, repeat: bool = False) -> str:
    """One noun: der, die or das? Returns CORRECT or WRONG."""
    article, noun = split(word.de)
    ui.clear()
    ui.title(f"{ctx.step}{heading}", "just for practice, no score" if repeat else "der, die or das?")
    ui.todo("type", what="Choose der, die or das: type 1, 2 or 3 (or the word).")
    console.print(Panel(Text.assemble(("___ ", "de.word"), (noun, "de.word"), ("  ·  " + ", ".join(word.en[:2]), "en")),
                        border_style="cyan", padding=(1, 2)))
    while True:
        answer = ui.ask_answer("1 der · 2 die · 3 das:").lower()
        chosen = CHOICES.get(answer, answer if answer in ARTICLES else "" if answer else "?")
        if chosen:
            break
        console.print("[warn]Type 1, 2 or 3 (or der, die, das).[/]")
    right = chosen == article
    attempts.note(chosen if chosen != "?" else "", CORRECT if right else WRONG, task="gender")
    plural = f", {word.plural}" if word.plural and word.plural != "—" else ""
    if right:
        console.print(f"[good]{icon('ok')} Correct![/]")
        sfx.play(ctx.audio, "right")
    else:
        console.print(f"[bad]{icon('bad')} Not quite.[/]" if chosen != "?" else "[hint]Here it is:[/]")
        sfx.play(ctx.audio, "wrong")
    with ui.graded(CORRECT if right else WRONG):
        console.print(Panel(Text(word.de + plural, style="de.word"), border_style="green" if right else "red",
                            padding=(0, 2)))
        if not right and (tip := rule_tip(noun, article)):
            console.print(f"[note]{tip}[/]")
        hear(ctx, word.de)
        if right:
            console.print("[hint]Next one in a moment… (Enter = go now)[/]")
            ui.pause(NEXT_SECONDS, skippable=True)
        else:
            ui.timed_keys({"": "next"}, WRONG_SECONDS)
        return CORRECT if right else WRONG


def log(ctx, word, context: str, outcome: str, scheduled: bool = False) -> str:
    """Keep the answer in the answer log (attempts.py); returns the outcome."""
    _, noun = split(word.de)
    attempts.record(ctx.profile, ctx.today, item=word.id, item_version=attempts.version(word.de, word.pos),
                    competency="grammar.noun_gender", subcompetency=_ending_rule(noun) or "no-rule",
                    context=context, score=attempts.right_or_wrong(outcome == CORRECT), grader=attempts.GRADER,
                    schedule="result" if scheduled else None, store="genders" if scheduled else None,
                    counted=outcome if scheduled else None)
    return outcome


def run_genders(ctx, first_today: bool) -> VerbResult:
    """Today's noun genders, graded and on the ladder. Misses go into result.missed for repeat_genders()."""
    result = VerbResult()
    attempts.start(ctx.profile)
    ids = [wid for wid in plan(ctx, first_today) if eligible(ctx.content.words[wid])]
    states = ctx.profile.data["genders"]
    ctx.rng.shuffle(ids)
    ids = [wid for wid in resume.extras_todo(ctx, "genders", ids)
           if wid in ctx.content.words and eligible(ctx.content.words[wid])]
    for i, wid in enumerate(ids, 1):
        stopped = None
        try:
            outcome = card(ctx, ctx.content.words[wid], f"der, die, das {i} of {len(ids)}")
        except QuitSession as stop:
            if not hasattr(stop, "outcome"):
                raise  # stopped before answering
            stopped, outcome = stop, stop.outcome
        srs.apply_result(states.setdefault(wid, srs.new_state()), outcome, ctx.today)
        log(ctx, ctx.content.words[wid], "genders.due", outcome, scheduled=True)
        result.total += 1
        result.right += outcome == CORRECT
        if outcome != CORRECT:
            result.missed.append(wid)
        ctx.profile.count(ctx.today, genders=1, genders_right=int(outcome == CORRECT))
        resume.extras_done(ctx, "genders", wid)
        ctx.profile.save()
        if stopped:
            raise stopped
    return result


def repeat_genders(ctx, not_yet: list[str]) -> None:
    """Missed genders again until each is right (practice only, no score; limits in repeats.py)."""
    def ask(wid: str, round_no: int, i: int, n: int) -> bool:
        word = ctx.content.words[wid]
        title = f"der, die, das again until they stick · round {round_no} · {i} of {n}"
        if round_no >= repeats.SHOW_FROM_ROUND:
            repeats.show_first(ctx, ctx.step + title, Panel(Text(word.de, style="de.word"), border_style="green",
                                                            padding=(1, 2)), word.de)
        return log(ctx, word, "genders.repeat", card(ctx, word, title, repeat=True)) == CORRECT

    repeats.run(ctx, not_yet, ask, lambda wid: ctx.content.words[wid].de)
