"""The OSN menu of one class (spec 5.6), all in Indonesian: 1 Pelajaran hari ini, 2 Latihan ujian, 3 Kartu belajar,
4 Kemajuan saya, 5 Placement. Enter or q on the menu leaves; q inside an activity comes back to the menu.

No OSN-K date is asked (user decision 2026-12-03: the class is for long-term study), so state["exam_date"] stays
None and the new-atom cap uses its default.

preview (teacher preview, `gtutor --osn-preview`): every screen works on a copy; nothing is saved or logged.
"""
from __future__ import annotations

import copy
import random
from collections import Counter
from datetime import date

from rich.markup import escape

from .. import attempts, srs, ui
from . import ask, content, exam, lesson, placement, schedule
from .content import LETTERS

MENU = {"1": "Pelajaran hari ini", "2": "Latihan ujian", "3": "Kartu belajar", "4": "Kemajuan saya",
        "5": "Placement"}
LAST_EXAMS = 5
TOP_MISCONCEPTIONS = 3


def _state(ctx) -> dict:
    if ctx.preview:
        st = copy.deepcopy(ctx.profile.data.get("osn", {}).get(ctx.subject.name, {}))
        for key, default in (("atoms", {}), ("exam_date", None), ("days", {}), ("exams", [])):
            st.setdefault(key, default)
        return st
    return schedule.state(ctx.profile, ctx.subject)


def _day(iso: str) -> str:
    """2026-12-01 → 01-12-2026."""
    try:
        return date.fromisoformat(iso).strftime("%d-%m-%Y")
    except (TypeError, ValueError):
        return str(iso or "")


# ---- progress ----------------------------------------------------------------------------------------------

def misconceptions(ctx) -> list[tuple[str, int]]:
    """The misconceptions behind the kid's wrong answers (attempt log), most frequent first: a wrong multiple
    choice option's misconception; in a B/S set a false statement marked B (benar)."""
    subj = ctx.subject
    counts: Counter = Counter()
    for e in attempts.tail(ctx.profile):
        if e.get("type") != "attempt" or e.get("competency") != f"osn-{subj.name}":
            continue
        item = subj.items.get(e.get("item"))
        said = str(e.get("response") or "").upper()
        if item is None or not said:
            continue
        if item.kind == "mc" and said != item.answer and said in LETTERS[:len(item.options)]:
            text = item.options[LETTERS.index(said)].get("misconception")
            if text:
                counts[text] += 1
        elif item.kind == "bs" and len(said) == len(item.statements):
            for mark, s in zip(said, item.statements):
                if mark == "B" and not s.truth and s.misconception:
                    counts[s.misconception] += 1
    return counts.most_common(TOP_MISCONCEPTIONS)


def show_progress(ctx) -> None:
    subj, st = ctx.subject, _state(ctx)
    atoms = st["atoms"]
    c = ui.console
    c.print()
    ui.title("Kemajuan saya", subj.title)
    total_started = total_learned = total = 0
    for topic in subj.topics.values():
        ids = [a for a in topic.atoms if a in subj.atoms]
        started = sum(1 for a in ids if atoms.get(a, {}).get("box", 0) >= 1)
        learned = sum(1 for a in ids if atoms.get(a, {}).get("box", 0) >= srs.LEARNED_BOX)
        total_started, total_learned, total = total_started + started, total_learned + learned, total + len(ids)
        c.print(f"  {escape(topic.title)}: mulai {started} · dikuasai {learned} · dari {len(ids)} materi")
    c.print(f"[bold]Semua topik: mulai {total_started} · dikuasai {total_learned} · dari {total} materi[/]")
    c.print("[hint]dikuasai = sudah benar beberapa kali berturut-turut (kotak 3 ke atas)[/]")
    c.print()
    c.print("[bold]Latihan ujian[/]")
    if st["exams"]:
        for e in st["exams"][-LAST_EXAMS:]:
            c.print(f"  {escape(str(e.get('id', '')))} ({_day(e.get('date'))}): "
                    f"{exam._fmt(e.get('score', 0))} dari {exam._fmt(e.get('max', 0))}")
    else:
        c.print("  [hint]Belum ada.[/]")
    weak = misconceptions(ctx)
    if weak:
        c.print()
        c.print("[bold]Salah paham yang paling sering[/]")
        for text, n in weak:
            c.print(f"  • {escape(text)} [hint]({n}×)[/]")
    c.print()
    ask.keys({"": "kembali"})


# ---- study cards -------------------------------------------------------------------------------------------

def browse_cards(ctx) -> None:
    """Topic list → that topic's cards → one card. Enter goes back a step."""
    subj = ctx.subject
    topics = list(subj.topics.values())
    while True:
        ui.clear()
        ui.title("Kartu belajar", subj.title)
        for n, topic in enumerate(topics, 1):
            ui.console.print(f"[key]\\[{n}][/] {escape(topic.title)}")
        choice = ask.keys({**{str(n): "topik" for n in range(1, len(topics) + 1)}, "": "kembali"},
                          hint="[hint]Ketik nomor topiknya, Enter = kembali.[/]")
        if not choice:
            return
        topic = topics[int(choice) - 1]
        cards = [subj.cards[a] for a in topic.atoms if a in subj.cards]
        while True:
            ui.clear()
            ui.title(topic.title, "Kartu belajar")
            if not cards:
                ui.console.print("[hint]Belum ada kartu untuk topik ini.[/]")
            for n, card in enumerate(cards, 1):
                ui.console.print(f"[key]\\[{n}][/] {escape(card.title)}")
            pick = ask.keys({**{str(n): "kartu" for n in range(1, len(cards) + 1)}, "": "kembali"},
                            hint="[hint]Ketik nomor kartunya, Enter = kembali.[/]")
            if not pick:
                break
            ask.show_card(cards[int(pick) - 1], ctx.settings)
            ask.keys({"": "kembali"})


# ---- the menu ----------------------------------------------------------------------------------------------

def _show_menu(ctx) -> None:
    ui.clear()
    ui.title(ctx.subject.title, ctx.profile.name if hasattr(ctx.profile, "name") else "")
    if ctx.preview:
        ui.console.print("[warn]Pratinjau guru: tidak ada yang disimpan.[/]")
    day = _state(ctx)["days"].get(ctx.today.isoformat(), {})
    for key, label in MENU.items():
        mark = f"  [good]{ui.icon('ok')} selesai hari ini[/]" if key == "1" and day.get("done") else ""
        ui.console.print(f"  [key]{key}[/] {label}{mark}")
    ui.console.print()


def run(subject: str, profile, settings: dict, preview: bool, today: date | None = None, rng=None) -> None:
    """The OSN menu for `subject` ("biologi" / "kimia") until the kid leaves (Enter or q)."""
    subj = content.load_subject(subject, root=content.OSN_DIR)
    ctx = lesson.OsnContext(settings, subj, profile, rng or random.Random(), today or date.today(), preview)
    if not subj.atoms:
        ui.console.print(f"[warn]Materi {escape(subj.title or subject)} belum bisa dibuka. "
                         "Minta orang tua melihat content/osn/.[/]")
        ask.keys({"": "kembali"})
        return
    while True:
        _show_menu(ctx)
        choice = ask.keys({**MENU, "": "keluar", "q": "keluar"},
                          hint="[hint]Ketik nomornya (1–5), Enter = keluar.[/]")
        if choice in ("", "q"):
            return
        try:
            if choice == "1":
                lesson.run_lesson(ctx)
                ask.keys({"": "kembali ke menu"})
            elif choice == "2":
                chosen = exam.choose_exam(ctx)
                if chosen is not None:
                    exam.run_exam(ctx, chosen)
            elif choice == "3":
                browse_cards(ctx)
            elif choice == "4":
                show_progress(ctx)
            elif choice == "5":
                placement.run(ctx)
                ask.keys({"": "kembali ke menu"})
        except ui.QuitSession:
            pass  # q inside an activity: its progress is saved; back to the menu
