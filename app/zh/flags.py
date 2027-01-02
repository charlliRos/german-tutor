"""The "this looks wrong" key: most of the Chinese content was never read by a native speaker, so anyone can mark
a word, sentence or question while studying. Marks are kept in the profile (the parent report lists them) and
logged for upload. Each carries a fingerprint of what was shown, so it drops off once that content changes."""
from __future__ import annotations

from dataclasses import asdict, is_dataclass

from .. import attempts, speaking, telemetry, ui
from . import quiz
from .words import load

KEY = "w"
LABEL = "this looks wrong"


def _data(thing) -> object:
    return asdict(thing) if is_dataclass(thing) else thing


def _words_of(value) -> list[str]:
    if isinstance(value, dict):
        return [s for k, v in value.items() if k not in ("id", "pos", "level") for s in _words_of(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _words_of(v)]
    return [value] if isinstance(value, str) else []


def mark(ctx, where: str, item: str, thing) -> None:
    """Save the flag first (a stop at the note keeps it), then ask what is wrong."""
    flag = {"item": item, "where": where, "text": " | ".join(_words_of(_data(thing))),
            "version": attempts.version(_data(thing)), "date": ctx.today.isoformat(), "note": ""}
    ctx.profile.data.setdefault("zh", {}).setdefault("flags", {})[f"{item}|{flag['version']}"] = flag
    ctx.profile.save()
    try:
        flag["note"] = ui.ask("What looks wrong? (Enter to skip)")
    finally:
        ctx.profile.save()
        telemetry.log_event(ctx.profile, "content_flag", **flag)
    ui.console.print("[good]Marked, thank you.[/]")


def keys(ctx, options: dict[str, str], where: str, item: str, thing, sounds: dict | None = None) -> str:
    """ui.keys with the flag key added. Flagging doesn't answer or move on: the same choice is offered again.
    sounds: keys that replay something (speaking.keys_with_sound)."""
    choice = speaking.keys_with_sound({**options, KEY: LABEL}, sounds or {})
    if choice != KEY:
        return choice
    mark(ctx, where, item, thing)
    return speaking.keys_with_sound(options, sounds or {})


def _current() -> set[str]:
    """The fingerprints of everything that can be flagged, as it is now."""
    things: list = [asdict(w) for w in load()]
    for point in quiz.content("grammar"):
        things += [point, *point["items"]]
    for story in quiz.content("stories"):
        things += [*story["sentences"], *story["questions"]]
    for exam in quiz.content("exams"):
        things += [q for part in ("listening", "reading", "order") for q in exam.get(part, [])]
    return {attempts.version(t) for t in things}


def live(profile) -> list[dict]:
    """The flags whose content hasn't changed since, oldest first."""
    flags = (profile.data.get("zh") or {}).get("flags") or {}
    if not flags:
        return []
    current = _current()
    return sorted((f for f in flags.values() if f["version"] in current), key=lambda f: f["date"])
