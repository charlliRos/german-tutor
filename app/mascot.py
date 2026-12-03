"""Startup banner: Fritz the Dackel (German) with Pip the robin (English) on his back."""
from __future__ import annotations

import random

from rich.align import Align
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

# "bold" without a colour keeps the eyes visible on dark and light terminals.
DOG, BIRD, BREAST, EYE = "#c8894a", "#8a6a4f", "#ff6b3d", "bold"
EAR, NOSE = "#8b5a2b", "bold #3b2a1a"

# Each line is a list of (text, style) pieces so the dog and the bird get their own colours.
ART = [
    [("                    ", ""), (",_", BIRD)],
    [("                   ", ""), ("(", BIRD), ("o", EYE), (" >", BIRD)],
    [("                   ", ""), ("/", BIRD), (")", BREAST), ("_)", BIRD), ("      __", EAR)],
    [(" (\\,----------------", DOG), ('""', BIRD), ("------'", DOG), ("()", EAR), ("'--", DOG), ("o", NOSE)],
    [("  (_     _______________     /~\"", DOG)],
    [("   (_)_)                (_)_)", DOG)],
]

GREETINGS = [
    ("Hallo, {name}!", "Hello, {name}!"),
    ("Schön, dich zu sehen, {name}!", "Nice to see you, {name}!"),
    ("Na, {name}, bereit?", "Well, {name}, ready?"),
    ("Los geht's, {name}!", "Let's go, {name}!"),
    ("Guten Tag, {name}!", "Good day, {name}!"),
]


def flag() -> Text:
    return Text.assemble(("━━━", "#555555"), ("━━━", "#dd0000"), ("━━━", "#ffce00"))


def banner(name: str | None = None, facts: list[str] | None = None, width: int = 100,
           heading: tuple[str, str] | None = None) -> Panel:
    """Fritz & Pip with a greeting (or `heading` = (German, English)) and a few facts.
    The drawing is left out in narrow windows."""
    side = Text()
    side.append("Deutsch mit Fritz & Pip\n", style="bold")
    side.append_text(flag())
    side.append("\n\n")
    if heading:
        de, en = heading
    elif name:
        de, en = (s.format(name=name) for s in random.choice(GREETINGS))
    else:
        de, en = "Wer lernt heute?", "Who's learning today?"
    side.append(de + "\n", style="bold cyan")
    side.append(en + "\n", style="green")
    for fact in facts or []:
        side.append("\n")
        side.append_text(Text.from_markup(fact))

    if width < 75:
        return Panel(side, border_style=DOG, padding=(0, 1), expand=False)
    art = Text("\n").join(Text.assemble(*line) for line in ART)
    grid = Table.grid(padding=(0, 3))
    grid.add_column(no_wrap=True)
    grid.add_column()
    grid.add_row(art, side)
    return Panel(grid, border_style=DOG, padding=(1, 2), expand=False)


CHEERS = [
    ("Geschafft!", "You finished today's grind!"),
    ("Super gemacht!", "Great work today!"),
    ("Fantastisch!", "Today's lesson is done!"),
    ("Das war stark!", "That was strong!"),
    ("Toll, toll, toll!", "Wonderful, wonderful, wonderful!"),
]
CONFETTI = "*✦·.+˚'"
CONFETTI_STYLES = ["bold #ff6b3d", "bold #ffce00", "bold cyan", "bold magenta", "bold green", "bold #dd0000"]
CONFETTI_PLAIN = "*+.·'"
HAT = [("                   ", ""), ("/\\", "bold magenta")]


def _confetti(rng: random.Random, width: int, plain: bool = False) -> Text:
    line = Text()
    for _ in range(width):
        if rng.random() < 0.22:
            line.append(rng.choice(CONFETTI_PLAIN if plain else CONFETTI), style=rng.choice(CONFETTI_STYLES))
        else:
            line.append(" ")
    return line


def celebration(name: str, facts: list[str] | None = None, width: int = 100,
                rng: random.Random | None = None, cheers: list[tuple[str, str]] | None = None,
                proud: str | None = None) -> Panel:
    """The page for finishing the whole daily lesson: Fritz and Pip (Pip in a party hat) in the confetti.
    cheers (pairs of lines, one picked) and proud replace the German/English ones (the OSN classes)."""
    rng = rng or random.Random()
    de, en = rng.choice(cheers or CHEERS)
    inner = min(max(width - 8, 30), 60)
    message = Text(justify="center")
    message.append(f"{de}\n", style="bold cyan")
    message.append(f"{en}\n", style="green")
    message.append(f"{name}, ", style="bold")
    message.append(f"{proud or 'Fritz & Pip are proud of you!'}\n", style="bold")
    for fact in facts or []:
        message.append("\n")
        message.append_text(Text.from_markup(fact))
    rows = [_confetti(rng, inner)]
    if width >= 75:
        art = [Text.assemble(*HAT)] + [Text.assemble(*line) for line in ART]
        drawing = Text("\n", justify="left").join(art)
        rows += [Align.center(drawing), _confetti(rng, inner)]  # centred as one block, so it keeps its shape
    rows += [message, _confetti(rng, inner)]
    grid = Table.grid()
    grid.add_column(justify="center", width=inner)
    for row in rows:
        grid.add_row(row)
    return Panel(grid, border_style="#ffce00", padding=(1, 2), expand=False,
                 title="[bold #ffce00]★ ★ ★[/]")
