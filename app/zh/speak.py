"""Speaking practice: hear a word or sentence, say it, compare. The computer checks the words, never the tones, so
this is practice only: nothing moves in the review schedule and nothing counts into accuracy."""
from __future__ import annotations

from rich.markup import escape

from .. import attempts, speaking, ui
from ..ui import console, icon
from . import heard, lesson, pinyin

WORDS = 6      # learned words in a round
SENTENCES = 4  # and example sentences of learned words
NO_TONES = "Tones aren't checked: listen to both and compare them yourself."


def _seconds(said: str) -> float:
    """Long enough for a learner: half a second a syllable on top of two."""
    return float(min(10.0, 2.0 + 0.5 * len(heard.syllables(said))))


def _say(ctx, word, text: str, said: str, english: str, play, sentence: bool) -> None:
    ui.console.print(f"  [bold]{escape(text)}[/]   [key]{escape(pinyin.marks(said))}[/]\n  [en]{escape(english)}[/]\n"
                     f"  [hint]{NO_TONES}[/]")
    play()
    while True:
        recording = speaking._record(ctx, text, long_text=False, seconds=_seconds(said))
        ok = None
        if recording is not None and ctx.audio.can_check_speech:
            with ui.console.status("[hint]Listening to your recording…[/]"):
                got = ctx.audio.heard(*recording, text)
            ok = heard.said_it(got, text, said)
            if ok:
                ui.console.print(f"[good]{icon('ok')} I heard the words.[/] [hint]Now check your tones by ear.[/]")
            elif got:
                ui.console.print(f"[warn]{icon('almost')} I heard something else: {escape(got)}[/]")
            else:
                ui.console.print(f"[warn]{icon('bad')} I didn't catch any words.[/] [hint]Close to the mic.[/]")
            speaking._quiet_warning(ctx, ok)
        if recording is not None:
            ui.console.print(f"[magenta]{icon('play')} Your recording[/]")
            ctx.audio.play(*recording, stop_when=ui.key_pressed)
            ui.flush_input()
        ui.console.print(f"[cyan]{icon('play')} How it should sound[/]")
        play()
        if ok is not None:
            attempts.record(ctx.profile, ctx.today, item=f"{word.id}.say" if sentence else word.id,
                            item_version=attempts.version(text, said), competency="zh.speaking",
                            subcompetency=f"hsk{word.level}", context="zh.speaking", task="say",
                            score={"kind": "dichotomous", "correct": ok}, grader="unchecked",
                            mic_peak=round(float(ctx.audio.last_peak or 0.0), 2))
        while True:
            choice = ui.keys({"": "next", "r": "play again", "a": "try again"})
            if choice != "r":
                break
            if recording is not None:
                ctx.audio.play(*recording, stop_when=ui.key_pressed)
            play()
        if choice != "a":
            return


def run(ctx: lesson.ZhContext) -> None:
    ui.clear()
    ui.title("Speaking practice")
    if not ctx.audio.can_record:
        console.print("[warn]Speaking practice needs a microphone.[/]")
        ui.keys({"": "back"})
        return
    states = lesson.state(ctx.profile)["words"]
    learned = [w for w in ctx.words if states.get(w.id, {}).get("box", 0) >= 1]
    if not learned:
        console.print("[hint]Do today's lesson first: you practise saying the words you've learned.[/]")
        ui.keys({"": "back"})
        return
    picked = ctx.rng.sample(learned, min(WORDS, len(learned)))
    with_sentence = [w for w in learned if w.example]
    sentences = ctx.rng.sample(with_sentence, min(SENTENCES, len(with_sentence)))
    total = len(picked) + len(sentences)
    for n, (word, sentence) in enumerate([(w, False) for w in picked] + [(w, True) for w in sentences], 1):
        ui.clear()
        ui.title("Speaking practice", f"{n} of {total}")
        if sentence:
            text, said, english = word.example
            _say(ctx, word, text, said, english, lambda: speaking.hear(ctx, text), True)
        else:
            _say(ctx, word, word.hanzi, word.pinyin, word.en, lambda: lesson.hear(ctx, word), False)
    console.print(f"[good]Done![/] You said {total} things out loud.")
    ui.keys({"": "back to the menu"})
