"""The "again until it sticks" rounds, shared by words, verbs, genders and grammar.

Missed items come back, shuffled, round after round. To keep the day finishable, the rounds have limits:
  * at most MAX_ROUNDS rounds for each list of missed items,
  * at most REPEAT_MINUTES for all repeat rounds of one run of the app together,
  * from round SHOW_FROM_ROUND a still-missed item shows its answer first (see show_first).
When a limit is reached, the items that are still missed are shown once with their answers and the rounds
end. Nothing is lost: the score and the schedule were saved when the item was first answered, so a missed
item is due again in a later session. The punishments themselves (a caught paste is redone, with extra
repetition) are not changed. There is no limit on the whole session.
"""
from __future__ import annotations

import time
from typing import Callable

from . import ui
from .ui import console

MAX_ROUNDS = 3
SHOW_FROM_ROUND = 2
REPEAT_MINUTES = 10


def seconds_used(ctx) -> float:
    return getattr(ctx, "repeat_seconds", 0.0)


def time_is_up(ctx) -> bool:
    return seconds_used(ctx) >= REPEAT_MINUTES * 60


def show_first(ctx, title: str, shown, say: str | None = None) -> None:
    """From round SHOW_FROM_ROUND: the answer is shown (and read aloud) before the item is asked."""
    from .speaking import hear, keys_with_sound, replay
    ui.clear()
    ui.title(title, "look at it once more, then type it")
    console.print(shown)
    if say:
        hear(ctx, say)
    again = (lambda: hear(ctx, say)) if say and ctx.audio.can_speak else None
    keys_with_sound({"": "I've got it"}, replay(again))


def run(ctx, items: list, ask: Callable[[object, int, int, int], bool], describe: Callable[[object], str]) -> list:
    """Repeat rounds for `items`. ask(item, round_no, i, n) shows one item and says whether it stuck;
    describe(item) is its answer as one line, for the closing screen. Returns the items still missed
    when a limit ended the rounds (empty: everything stuck). What sticks is taken off the list given, so a
    caller that keeps it (a bookmark) has what is still owed."""
    owed = items
    items = list(items)
    round_no = 0
    while items:
        if round_no >= MAX_ROUNDS or time_is_up(ctx):
            break
        round_no += 1
        ctx.rng.shuffle(items)
        missed = []
        for i, item in enumerate(items, 1):
            if time_is_up(ctx):
                missed.extend(items[i - 1:])
                break
            began = time.monotonic()
            stuck = ask(item, round_no, i, len(items))
            ctx.repeat_seconds = seconds_used(ctx) + time.monotonic() - began
            if not stuck:
                missed.append(item)
            elif item in owed:
                owed.remove(item)
        items = missed
    if items:
        _closing_screen(ctx, items, describe)
    return items


def _closing_screen(ctx, items: list, describe: Callable[[object], str]) -> None:
    ui.clear()
    ui.title(f"{ctx.step}Enough repeating for now", "these come back in a later session")
    console.print("[hint]You worked hard on these. They will come back on another day, until they stick:[/]\n")
    for item in items:
        console.print("  • " + ui.escape(describe(item)))
    console.print()
    ui.keys({"": "continue"})
