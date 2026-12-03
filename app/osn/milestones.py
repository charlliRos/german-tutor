"""Fritz & Pip celebrations for the OSN classes (spec 5.5), in Indonesian, on the German class's confetti page.

Milestones: today's lesson finished (to the end, not stopped with q); a topic mastered (every atom in it learned,
box >= srs.LEARNED_BOX); a practice exam finished (score shown, extra line for a personal best); 25/50/75/100 % of
the subject's K atoms learned; lesson streaks of 7, 30 and 100 days. Each is shown once per subject: its key goes
to osn["milestones"]. Several reached at once share one page.

Keys: lesson:<iso date>, topic:<topic id>, exam:<n>, coverage:<25|50|75|100>, streak:<7|30|100>. Only today's
lesson key is ever looked at, so older lesson keys are dropped (the list stays small).

osn["lesson_days"]: the days a lesson ran to the end (iso, sorted), the last KEEP_LESSON_DAYS of them; the
streak is counted from these.

The caller decides what is saved: in the teacher preview osn is a copy and nothing is written.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

from rich.markup import escape

from .. import srs, ui
from ..mascot import celebration
from .content import Subject

COVERAGE = (25, 50, 75, 100)
STREAKS = (7, 30, 100)
KEEP_LESSON_DAYS = 120  # enough for the 100-day streak
CHEERS = [
    ("Hebat!", "Kerja bagus hari ini!"),
    ("Luar biasa!", "Terus semangat, ya!"),
    ("Keren sekali!", "Kamu makin pintar!"),
    ("Mantap!", "Usahamu membuahkan hasil!"),
    ("Hore!", "Sedikit demi sedikit, lama-lama menjadi bukit!"),
]
PROUD = "Fritz & Pip bangga padamu!"
LESSON_LINE = "Semua bagian hari ini kamu kerjakan sampai akhir!"  # the lesson already printed "selesai"


def finish_lesson(osn: dict, today: date) -> None:
    """Today's lesson ran to the end: today goes into osn["lesson_days"] (once, sorted, the last 120 kept)."""
    days = set(osn.get("lesson_days") or [])
    days.add(today.isoformat())
    osn["lesson_days"] = sorted(days)[-KEEP_LESSON_DAYS:]


def streak(osn: dict, today: date) -> int:
    """Days in a row with a finished lesson, ending today (0 if today's isn't finished)."""
    days = set(osn.get("lesson_days") or [])
    n = 0
    while (today - timedelta(days=n)).isoformat() in days:
        n += 1
    return n


def bare_name(subject: Subject) -> str:
    """"OSN Biologi" → "Biologi" (the line already says OSN-K)."""
    title = subject.title or subject.name
    return title[4:] if title.upper().startswith("OSN ") else title


def _learned(osn: dict, atom_id: str) -> bool:
    return osn.get("atoms", {}).get(atom_id, {}).get("box", 0) >= srs.LEARNED_BOX


def reached(subject: Subject, osn: dict, today: date, exam_result: dict | None = None) -> list[str]:
    """Indonesian lines for the milestones newly reached; their keys are added to osn["milestones"].
    exam_result: run_exam's result, given right after a practice exam (already in osn["exams"])."""
    shown = osn.setdefault("milestones", [])
    today_key = f"lesson:{today.isoformat()}"
    shown[:] = [k for k in shown if not k.startswith("lesson:") or k == today_key]
    lines: list[str] = []

    def new(key: str, line: str) -> None:
        if key not in shown:
            shown.append(key)
            lines.append(line)

    if exam_result is not None:
        n = len(osn.get("exams") or [])
        from .exam import fmt_score  # here, not at the top: exam imports this module
        if f"exam:{n}" not in shown:
            new(f"exam:{n}", f"Latihan ujian ke-{n} selesai: skor [bold]{fmt_score(exam_result.get('score', 0))} "
                             f"dari {fmt_score(exam_result.get('max', 0))}[/].")
            if exam_result.get("personal_best"):
                lines.append("[good]Skor terbaikmu sejauh ini![/]")
    if today.isoformat() in (osn.get("lesson_days") or []):
        new(today_key, LESSON_LINE)
    for topic in subject.topics.values():
        ids = [a for a in topic.atoms if a in subject.atoms]
        if ids and all(_learned(osn, a) for a in ids):
            new(f"topic:{topic.id}", f"Topik [bold]{escape(topic.title)}[/] tuntas: semua materinya sudah kamu kuasai!")
    k_atoms = [a.id for a in subject.atoms.values() if a.level == "K"]
    if k_atoms:
        learned = sum(1 for a in k_atoms if _learned(osn, a))
        for t in COVERAGE:
            if learned * 100 >= t * len(k_atoms):
                what = "Semua" if t == 100 else f"{t}%"
                new(f"coverage:{t}", f"{what} materi OSN-K-mu untuk {escape(bare_name(subject))} sudah kamu kuasai!")
    days = streak(osn, today)
    for t in STREAKS:
        if days >= t:
            new(f"streak:{t}", f"{ui.icon('fire')} {t} hari berturut-turut belajar!")
    return lines


def celebrate(console, name: str, lines: list[str], width: int, rng: random.Random | None = None) -> None:
    """One confetti page with Fritz & Pip cheering in Indonesian and every line reached."""
    console.print(celebration(name, lines, width=width, rng=rng, cheers=CHEERS, proud=PROUD))
