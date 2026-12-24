"""Gap cards from a writing task's model answer (learning design 4): after a writing part, three sentences of the
model answer come back as fill-the-gap cards, the next day and then three days later."""
from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta

from . import attempts, ui
from .answers import CORRECT, WRONG, normalize
from .ui import console

HOW_MANY = 3        # sentences taken from one model answer
PER_DAY = 6         # cards at most in one day
STEPS = (1, 3)      # days until the card comes back, after the first and the second right answer
SENTENCE_WORDS = (4, 14)


def _cards(profile) -> dict:
    return profile.data.setdefault("phrase_cards", {})


def _pick(model: str) -> list[str]:
    """Up to HOW_MANY sentences of the model answer of a useful length, spread over the text."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", model.replace("\n", " ")) if s.strip()]
    fit = [s for s in sentences if SENTENCE_WORDS[0] <= len(s.split()) <= SENTENCE_WORDS[1]]
    if len(fit) <= HOW_MANY:
        return fit
    step = (len(fit) - 1) / (HOW_MANY - 1)
    return [fit[round(i * step)] for i in range(HOW_MANY)]


def _blank(sentence: str) -> tuple[str, str] | None:
    """(sentence with one word replaced by ____, the word): the longest word that isn't the first one."""
    words = sentence.split()
    best = None
    for i, raw in enumerate(words):
        core = raw.strip(".,;:!?„“\"'()–-")
        if i and len(core) >= 4 and (best is None or len(core) > len(best[1])):
            best = (i, core)
    if best is None:
        return None
    i, core = best
    shown = list(words)
    shown[i] = words[i].replace(core, "____", 1)
    return " ".join(shown), core


def add_from_model(profile, today: date, model: str, where: str) -> int:
    """Keep gap cards from a model answer, due tomorrow. Returns how many were new."""
    added = 0
    for sentence in _pick(model):
        card_id = hashlib.sha1(sentence.encode("utf-8")).hexdigest()[:10]
        blanked = _blank(sentence)
        if card_id in _cards(profile) or blanked is None:
            continue
        _cards(profile)[card_id] = {"sentence": sentence, "blank": blanked[0], "form": blanked[1], "where": where,
                                    "due": (today + timedelta(days=STEPS[0])).isoformat(), "step": 0}
        added += 1
    return added


def due(profile, today: date) -> list[str]:
    return sorted((cid for cid, c in _cards(profile).items() if c["due"] <= today.isoformat()),
                  key=lambda cid: _cards(profile)[cid]["due"])[:PER_DAY]


def _right(answer: str, form: str) -> bool:
    given, want = normalize(answer), normalize(form)
    return given == want


def run_due(ctx) -> int:
    """The cards due today, one by one. Returns how many were asked."""
    ids = due(ctx.profile, ctx.today)
    for n, card_id in enumerate(ids, 1):
        card = _cards(ctx.profile)[card_id]
        ui.clear()
        ui.title(f"{ctx.step}Phrase from your writing", f"{n} of {len(ids)}")
        ui.todo("type", what="Fill the gap: a phrase from the model answer you saw.")
        console.print(f"[de]{ui.escape(card['blank'])}[/]")
        console.print(ui.umlaut_tip())
        answer = ui.ask_answer("Missing word:")
        ok = bool(answer) and _right(answer, card["form"])
        if ok:
            console.print(f"[good]{ui.icon('ok')} Correct![/]")
        else:
            console.print(f"[bad]{ui.icon('bad')} It's: {ui.escape(card['form'])}[/]")
        console.print(f"[de]{ui.escape(card['sentence'])}[/]")
        attempts.record(ctx.profile, ctx.today, item=f"phrase.{card_id}", item_version=attempts.version(card["sentence"]),
                        competency="writing.phrases", subcompetency=card["where"], context="phrase_cards",
                        score=attempts.graded(CORRECT if ok else WRONG), grader=attempts.GRADER, response=answer)
        if ok:
            card["step"] += 1
            if card["step"] >= len(STEPS):
                del _cards(ctx.profile)[card_id]  # asked right twice: done
            else:
                card["due"] = (ctx.today + timedelta(days=STEPS[card["step"]])).isoformat()
        else:
            card["due"] = (ctx.today + timedelta(days=1)).isoformat()
        ctx.profile.save()
        ui.keys({"": "next"})
    return len(ids)
