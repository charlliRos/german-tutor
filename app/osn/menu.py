"""The OSN menu of one class (spec 5.6), all in Indonesian: 1 Pelajaran hari ini, 2 Latihan ujian, 3 Kartu belajar,
4 Kemajuan saya, 5 Placement. Enter or q on the menu leaves; q inside an activity comes back to the menu.

No OSN-K date is asked (user decision 2026-12-03: the class is for long-term study), so state["exam_date"] stays
None and the new-atom cap uses its default.

preview (teacher preview, `gtutor --osn-preview`): every screen works on a copy; nothing is saved or logged.

Progressive release: outside the preview, a topic without an `ok` review on every card and item is held back
(content.for_kids); topics with no material yet are left out of progress and the card list.
"""
from __future__ import annotations

import random
from collections import Counter
from datetime import date

from rich.markup import escape
from rich.align import Align
from rich.console import Group
from rich.panel import Panel
from rich.text import Text

from .. import attempts, mascot, srs, ui
from . import ask, content, exam, lesson, placement, schedule
from .content import LETTERS

MENU = {"1": "Pelajaran hari ini", "2": "Latihan ujian", "3": "Kartu belajar", "4": "Kemajuan saya",
        "5": "Placement"}
WELCOME_MENU = {"1": "mengulang materi, topik baru dan soal ujian untuk hari ini",
                "2": "ujian OSN-K lengkap dengan waktu, skornya per topik",
                "3": "baca lagi kartu belajar per topik",
                "4": "seberapa banyak materi yang sudah kamu kuasai",
                "5": "tes singkat: yang sudah kamu tahu tidak perlu diulang"}
LAST_EXAMS = 5
TOP_MISCONCEPTIONS = 3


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
    subj, st = ctx.subject, schedule.state(ctx.profile, ctx.subject, preview=ctx.preview)
    atoms = st["atoms"]
    c = ui.console
    c.print()
    ui.title("Kemajuan saya", subj.title)
    total_started = total_learned = total = 0
    written = [t for t in subj.topics.values() if content.has_material(subj, t.id)]
    for topic in written:
        ids = [a for a in topic.atoms if a in subj.atoms]
        started = sum(1 for a in ids if atoms.get(a, {}).get("box", 0) >= 1)
        learned = sum(1 for a in ids if atoms.get(a, {}).get("box", 0) >= srs.LEARNED_BOX)
        total_started, total_learned, total = total_started + started, total_learned + learned, total + len(ids)
        c.print(f"  {escape(topic.title)}: mulai {started} · dikuasai {learned} · dari {len(ids)} materi")
    c.print(f"[bold]Semua topik: mulai {total_started} · dikuasai {total_learned} · dari {total} materi[/]")
    c.print("[hint]dikuasai = sudah benar beberapa kali berturut-turut (kotak 3 ke atas)[/]")
    if len(written) < len(subj.topics):
        c.print("[hint]Topik lain segera hadir.[/]")
    c.print()
    c.print("[bold]Latihan ujian[/]")
    if st["exams"]:
        for e in st["exams"][-LAST_EXAMS:]:
            c.print(f"  {escape(str(e.get('id', '')))} ({_day(e.get('date'))}): "
                    f"{exam.fmt_score(e.get('score', 0))} dari {exam.fmt_score(e.get('max', 0))}")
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
    topics = [t for t in subj.topics.values() if any(a in subj.cards for a in t.atoms)]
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
    day = schedule.state(ctx.profile, ctx.subject, preview=ctx.preview)["days"].get(ctx.today.isoformat(), {})
    for key, label in MENU.items():
        mark = f"  [good]{ui.icon('ok')} selesai hari ini[/]" if key == "1" and day.get("done") else ""
        ui.console.print(f"  [key]{key}[/] {label}{mark}")
    ui.console.print()


def welcome(ctx) -> None:
    """The first visit to this class: Fritz & Pip say hello and explain a day and the menu. Shown once per
    subject (state["welcomed"]); q goes on to the menu too. Preview: shown every time, nothing saved. No
    placement offer here: placement is menu option 5."""
    st = schedule.state(ctx.profile, ctx.subject, preview=ctx.preview)
    if st.get("welcomed"):
        return
    name = getattr(ctx.profile, "name", "") or ""
    minutes = srs.session_minutes(ctx.settings, ctx.profile.data, ctx.today)
    text = Text()
    text.append(f"{ctx.subject.title} bersama Fritz & Pip\n\n", style="bold")
    text.append(f"Halo{', ' + name if name else ''}! Selamat datang!\n", style="bold cyan")
    text.append("Kami Fritz si anjing dan Pip si burung. Kami menemanimu belajar untuk OSN.\n", style="green")
    body = Text.from_markup(
        f"\n[bold]Satu hari belajar kira-kira {minutes} menit:[/]\n"
        "  • Mengulang materi: soal dari topik yang sudah kamu pelajari sebelumnya.\n"
        "  • Topik baru: kartu belajar dulu, lalu beberapa soal singkat.\n"
        "  • Soal seperti ujian OSN-K.\n"
        "Tekan [key]q[/] kapan saja untuk berhenti. Kemajuanmu disimpan, dan di hari yang sama "
        "kamu bisa melanjutkan dari situ.\n"
        "Sudah selesai tapi masih mau belajar? Pelajaran kedua di hari yang sama memberi topik dan soal baru.\n\n"
        "[bold]Di menu:[/]\n"
        + "".join(f"  [key]{key}[/] {escape(label)}: {escape(WELCOME_MENU[key])}\n" for key, label in MENU.items()).rstrip("\n"))
    text.append_text(body)
    parts = [text]
    if ui.console.width >= 75:  # the drawing above the text; left out in narrow windows
        art = Text("\n", justify="left").join(Text.assemble(*line) for line in mascot.ART)
        parts = [Align.center(art), Text(), text]
    ui.clear()
    ui.console.print(Panel(Group(*parts), border_style=mascot.DOG, padding=(1, 2), expand=False))
    if not ctx.preview:
        st["welcomed"] = True
        ctx.profile.save()
    try:
        ask.keys({"": "ke menu"})
    except ui.QuitSession:
        pass


def run(subject: str, profile, settings: dict, preview: bool, today: date | None = None, rng=None) -> None:
    """The OSN menu for `subject` ("biologi" / "kimia") until the kid leaves (Enter or q)."""
    subj = content.for_kids(content.load_subject(subject, root=content.OSN_DIR), content.OSN_DIR, preview)
    ctx = lesson.OsnContext(settings, subj, profile, rng or random.Random(), today or date.today(), preview,
                            None if today else date.today)
    if not subj.atoms:
        ui.console.print(f"[warn]Materi {escape(subj.title or subject)} belum bisa dibuka. "
                         "Minta orang tua melihat content/osn/.[/]")
        ask.keys({"": "kembali"})
        return
    welcome(ctx)
    while True:
        _show_menu(ctx)
        choice = ask.keys({**MENU, "": "keluar", "q": "keluar"},
                          hint="[hint]Ketik nomornya (1–5), Enter = keluar.[/]")
        if choice in ("", "q"):
            return
        ctx.today = today or date.today()  # after the wait: the menu may have been left open overnight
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
