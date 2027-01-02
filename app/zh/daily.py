"""What follows the words in the daily lesson: a story (a new one, or a look back at one already read) and a few
practice-exam questions. The day already counts as done, so quitting here loses nothing."""
from __future__ import annotations

from datetime import timedelta

from .. import attempts, speaking, ui
from ..answers import CORRECT, WRONG
from . import exam, flags, lesson, quiz, stories

STORY_FROM = 40    # words started before the lesson brings stories
EXAM_FROM = 150    # ... and exam questions
LOOK_BACKS = (1, 3, 7, 16, 35)  # days after the look before, as for the German paragraphs
EXAM_QUESTIONS = 5
HEARD = 3          # sentences in a listening look-back


def level(ctx) -> int:
    """The level of the words the kid is on: the highest one started."""
    started = lesson.state(ctx.profile)["words"]
    top = max(e["level"] for e in quiz.content("exams"))  # higher words have no stories or exams yet
    return min(top, max((w.level for w in ctx.words if w.id in started), default=1))


def _done(ctx) -> dict:
    return lesson.state(ctx.profile).setdefault("stories", {})


def due_look_back(ctx, all_stories: list[dict]) -> dict | None:
    today = ctx.today.isoformat()
    due = [s for s in all_stories if _done(ctx).get(s["id"], {}).get("due", "9999") <= today]
    return min(due, key=lambda s: _done(ctx)[s["id"]]["due"], default=None)


def new_story(ctx, all_stories: list[dict]) -> dict | None:
    fresh = [s for s in all_stories if s["id"] not in _done(ctx) and s["level"] <= level(ctx)]
    return min(fresh, key=lambda s: s["level"], default=None)


def schedule(ctx, story: dict) -> None:
    """Set when this story comes back after being looked at today."""
    state = _done(ctx)[story["id"]]
    step = state.get("step", 0)
    state["due"] = (ctx.today + timedelta(days=LOOK_BACKS[step])).isoformat() if step < len(LOOK_BACKS) else "9999"
    state["step"] = step + 1
    ctx.profile.save()


def hear_back(ctx, story: dict) -> None:
    """Hear a few of the story's sentences and say what each means."""
    sentences = story["sentences"]
    picked = ctx.rng.sample(sentences, min(HEARD, len(sentences)))
    for n, s in enumerate(picked, 1):
        ui.clear()
        ui.title(story["title"]["zh"], f"Look back: listen {n} of {len(picked)}")
        quiz.say(ctx, s["zh"])
        others = [o["en"] for o in sentences if o["en"] != s["en"]]
        options = quiz.shuffled(ctx, ctx.rng.sample(others, min(3, len(others))) + [s["en"]])
        again = quiz.sound(ctx, s["zh"])
        given = quiz.pick(options, play=again)
        quiz.verdict(given == s["en"])
        ui.console.print(f"[bold]{s['zh']}[/]  {s['en']}")
        attempts.record(ctx.profile, ctx.today, item=f"zh.{story['id']}.heard", item_version=attempts.version(s),
                        competency="zh.listening", subcompetency=f"hsk{story['level']}", context="zh.lookback",
                        score=attempts.graded(CORRECT if given == s["en"] else WRONG), grader=lesson.GRADER,
                        response=given)
        flags.keys(ctx, {"": "next"}, "story.lookback", f"zh.{story['id']}.heard", s, speaking.replay(again))


def story_part(ctx) -> None:
    all_stories = quiz.content("stories")
    back = due_look_back(ctx, all_stories)
    if back:
        # turn about: read it again with its questions, or hear it
        if _done(ctx)[back["id"]].get("step", 0) % 2 and ctx.audio.can_speak:
            hear_back(ctx, back)
        else:
            stories.run_story(ctx, back)
        schedule(ctx, back)
        return
    fresh = new_story(ctx, all_stories)
    if fresh:
        stories.run_story(ctx, fresh)
        schedule(ctx, fresh)


def exam_part(ctx) -> None:
    """A few questions of one kind from the exams of the kid's level, unseen ones first, answered one by one."""
    seen = lesson.state(ctx.profile).setdefault("exam_seen", [])
    pool = [(e, part, i, q) for e in quiz.content("exams") if e["level"] == level(ctx) for part in exam.PARTS
            if part != "listening" or ctx.audio.can_speak for i, q in enumerate(e.get(part, []), 1)]
    if not pool:
        return
    fresh = [p for p in pool if f"{p[0]['id']}.{p[1]}.{p[2]}" not in seen]
    if not fresh:  # everything has been asked: start over
        seen.clear()
        fresh = pool
    part = ctx.rng.choice(sorted({p[1] for p in fresh}))
    chosen = [p for p in fresh if p[1] == part][:EXAM_QUESTIONS]
    for n, (e, part, i, q) in enumerate(chosen, 1):
        ui.clear()
        ui.title(f"Exam practice · {exam.PARTS[part]}", f"Question {n} of {len(chosen)}")
        given = exam._ask(ctx, part, q)
        ok = exam._right(part, q, given)
        quiz.verdict(ok)
        if not ok:
            ui.console.print(f"It's: [bold]{q['answers'][0] if part == 'order' else q['answer']}[/]")
        seen.append(f"{e['id']}.{part}.{i}")
        attempts.record(ctx.profile, ctx.today, item=f"zh.{e['id']}.{part}.{i}", item_version=attempts.version(q),
                        competency=f"zh.exam.{part}", subcompetency=f"hsk{e['level']}", context="zh.lesson",
                        score=attempts.graded(CORRECT if ok else WRONG), grader=lesson.GRADER, response=given)
        ctx.profile.save()
        again = None
        if part == "listening" and ctx.audio.can_speak:
            again = lambda q=q: [quiz.say(ctx, line["zh"]) for line in q["lines"]]
        flags.keys(ctx, {"": "next"}, f"exam.{part}", f"zh.{e['id']}.{part}.{i}", q, speaking.replay(again))


def extras(ctx, part: str) -> None:
    """The lesson's "story" or "exam" part, once the kid knows enough words for it."""
    started = len(lesson.state(ctx.profile)["words"])
    if part == "story" and started >= STORY_FROM:
        story_part(ctx)
    if part == "exam" and started >= EXAM_FROM:
        exam_part(ctx)
