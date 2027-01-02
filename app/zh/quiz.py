"""Pieces shared by grammar, stories and exam practice: the content files, picking an option, putting chunks in
order, playing a sentence."""
from __future__ import annotations

import json

from rich.markup import escape

from .. import speaking, ui
from .words import ZH_DIR


def content(name: str) -> list[dict]:
    return json.loads((ZH_DIR / f"{name}.json").read_text(encoding="utf-8"))


def say(ctx, text: str) -> None:
    """A sentence is read by the computer voice (single words come from recordings, see lesson.hear)."""
    speaking.hear(ctx, text)


def shuffled(ctx, options: list[str]) -> list[str]:
    out = list(options)
    ctx.rng.shuffle(out)
    return out


def sound(ctx, text: str):
    """What plays a sentence again, or None without a voice."""
    return (lambda: say(ctx, text)) if ctx.audio is not None and ctx.audio.can_speak else None


def pick(options: list[str], extra: dict[str, str] | None = None, play=None) -> str:
    """The chosen option, '' for "don't know", or a key of `extra`. With `play`, r hears the question again."""
    for i, option in enumerate(options, 1):
        ui.console.print(f"  [key]{i}[/] {escape(option)}")
    numbers = {str(i): o for i, o in enumerate(options, 1)}
    sounds = speaking.replay(play)
    labels = {**(extra or {}), **{k: label for k, (label, _) in sounds.items()}}
    hint = "".join(f"   [key]{k}[/] {escape(v)}" for k, v in labels.items())
    key = speaking.keys_with_sound(
        {**{n: "" for n in numbers}, **(extra or {}), "?": ""}, sounds,
        ask=lambda shown: ui.keys(shown, hint=f"[hint]Type 1–{len(options)}, or ? if you don't know.[/]{hint}"))
    return numbers.get(key, key if key in (extra or {}) else "")


def level_menu(ctx, title: str, items: list[dict], done: dict, word: str) -> int:
    """Pick an HSK level, showing how much of it is done; 0 to go back."""
    ui.clear()
    ui.title(title)
    levels = sorted({i["level"] for i in items})
    for level in levels:
        ids = [i["id"] for i in items if i["level"] == level]
        ui.console.print(f"  [key]{level}[/] HSK {level}  [hint]{sum(i in done for i in ids)} of {len(ids)} {word}[/]")
    choice = ui.keys({**{str(n): "" for n in levels}, "": "back"},
                     hint="[hint]Pick a level, or Enter to go back.[/]")
    return int(choice or 0)


def put_in_order(ctx, chunks: list[str]) -> str:
    """Show the chunks mixed up and numbered; the sentence the kid builds from the numbers ('' for "don't know")."""
    mixed = shuffled(ctx, chunks)
    while mixed == chunks and len(set(chunks)) > 1:
        mixed = shuffled(ctx, chunks)
    ui.console.print("  " + "    ".join(f"[key]{i}[/] {escape(c)}" for i, c in enumerate(mixed, 1)))
    wanted = [str(i) for i in range(1, len(mixed) + 1)]
    while True:
        typed = ui.ask(f"Type the numbers in order, like {' '.join(wanted[::-1])} (? = don't know):")
        if typed == ui.DONT_KNOW:
            return ""
        numbers = [c for c in typed if c.isdecimal()]
        if sorted(numbers) == wanted:
            return "".join(mixed[int(n) - 1] for n in numbers)
        ui.console.print(f"[hint]Use each number from 1 to {len(mixed)} once.[/]")


def verdict(ok: bool) -> None:
    ui.console.print(f"[good]{ui.icon('ok')} Right![/]" if ok else f"[bad]{ui.icon('bad')} Not quite.[/]")
