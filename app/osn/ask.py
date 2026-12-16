"""Asking one OSN question and the feedback after it (spec 5.2-5.3). All text the kid sees is Indonesian.

ask_item: the stem, the answer (bs: B/S letters; mc: a letter; calc: a number with an optional unit), then
confidence (1 = yakin, 2 = ragu; skipped in exam mode and after "?"), then the feedback. Outcomes per atom use
the German ladder's CORRECT / ALMOST / WRONG: right + yakin = CORRECT, right + ragu = ALMOST, wrong = WRONG
(in a B/S set only the atoms of the wrong statements are WRONG).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from rich.markup import escape

from .. import ui
from ..answers import ALMOST, CORRECT, WRONG
from .answers import check_bs, check_number, parse_number, unit_factor
from .content import LETTERS, Card, Item, Subject
from .evaluate import instantiate

DONT_KNOW = "?"
NUMBER_HINT = ("Ketik angkanya (satuan boleh ditulis). Desimal pakai koma atau titik (1,5 atau 1.5); "
               "pangkat sepuluh pakai ×10^ atau e (1,5×10^-3 atau 1.5e-3). ? = tidak tahu")
CONFIDENCE = {"1": "yakin", "2": "ragu"}
QUIT_HINT = "[hint](q = berhenti)[/]"
NOT_OPTION = "Pilihan itu tidak ada di sini."


def keys(options: dict[str, str], hint: str | None = None) -> str:
    """ui.keys with Indonesian stop hint and "not an option" text."""
    return ui.keys(options, hint, quit_hint=QUIT_HINT, not_option=NOT_OPTION)


@dataclass
class Result:
    item_id: str
    right: bool
    sure: bool
    per_atom: dict[str, str]
    response: str
    drawn: dict | None = field(default=None)  # calc: instantiate()'s numbers, so feedback shows what the kid saw


# ---- numbers -----------------------------------------------------------------------------------------------

def _indonesian(text: str) -> str:
    """A plain number string ("-1234.5") the Indonesian way: thousands dot, decimal comma ("-1.234,5")."""
    sign = "-" if text.startswith("-") else ""
    whole, _, frac = text.lstrip("-").partition(".")
    whole = f"{int(whole):,}".replace(",", ".")
    return sign + whole + ("," + frac if frac else "")


def fmt_number(value: float) -> str:
    """A computed value the Indonesian way, 4 significant figures: 0,25 · 1,5×10^-5 · 1.200."""
    if value == 0:
        return "0"
    text = f"{value:.4g}"
    mantissa, _, exponent = text.partition("e")
    mantissa = _indonesian(mantissa)
    return f"{mantissa}×10^{int(exponent)}" if exponent else mantissa


def _fmt_var(value, decimals) -> str:
    if isinstance(decimals, int) and decimals > 0:
        return _indonesian(f"{value:.{decimals}f}")
    text = f"{value:.10g}"  # no float noise: 0.1 + 0.2 shows as 0,3
    if "e" in text:
        return text.replace(".", ",")
    return _indonesian(text)


def fill(text: str, template: dict, values: dict) -> str:
    """`{name}` in a stem or step replaced by the drawn value (as the kid sees it: 2,5 not 2.5)."""
    for name, value in values.items():
        spec = template.get("vars", {}).get(name)
        decimals = spec[2] if isinstance(spec, list) and len(spec) == 3 else None
        text = text.replace("{" + name + "}", _fmt_var(value, decimals))
    return text


# ---- asking ------------------------------------------------------------------------------------------------

def _ask(prompt: str, hint: str) -> str:
    """One typed answer (paste-aware). '?' = tidak tahu (returns ''); a bare Enter asks again."""
    while True:
        value = ui.ask(prompt, typed=True, lang="id")
        if value == DONT_KNOW:
            return ""
        if value:
            return value
        ui.console.print(f"[hint]Ketik jawabanmu dulu, atau {DONT_KNOW} kalau tidak tahu. {escape(hint)}[/]")


def _show_stem(item: Item, stem: str) -> None:
    ui.console.print()
    ui.console.print(f"[bold]{escape(stem)}[/]")
    if item.kind == "bs":
        for n, s in enumerate(item.statements, 1):
            ui.console.print(f"  {n}. {escape(s.text)}")
    elif item.kind == "mc":
        for letter, option in zip(LETTERS, item.options):
            ui.console.print(f"  {letter}. {escape(option['text'])}")


def _ask_bs(item: Item) -> tuple[str, list[bool] | None]:
    n = len(item.statements)
    hint = f"Ketik {n} huruf, B (benar) atau S (salah), mis. {'BS' * (n // 2)}{'B' * (n % 2)}. ? = tidak tahu"
    ui.console.print(f"[hint]{escape(hint)}[/]")
    while True:
        text = _ask("Jawaban:", hint)
        if not text:
            return "", None
        marks = check_bs(text, [s.truth for s in item.statements])
        if marks is not None:
            return re.sub(r"[\s,;]", "", text).upper().replace("T", "B").replace("F", "S"), marks
        ui.console.print(f"[warn]Belum bisa dibaca.[/] [hint]{escape(hint)}[/]")


def _ask_mc(item: Item) -> str:
    letters = LETTERS[:len(item.options)]
    hint = f"Ketik satu huruf ({letters[0]}–{letters[-1]}). ? = tidak tahu"
    ui.console.print(f"[hint]{escape(hint)}[/]")
    while True:
        text = _ask("Jawaban:", hint).upper()
        if not text or text in letters:
            return text
        ui.console.print(f"[warn]Pilih salah satu huruf {letters[0]}–{letters[-1]}.[/]")


def _ask_number(prompt: str) -> str:
    while True:
        text = _ask(prompt, NUMBER_HINT)
        if not text or parse_number(text) is not None:
            return text
        ui.console.print(f"[warn]Angkanya belum bisa dibaca.[/] [hint]{escape(NUMBER_HINT)}[/]")


def _apology(item: Item) -> Result:
    ui.console.print("[warn]Maaf, soal ini sedang bermasalah. Kita lanjut ke soal berikutnya.[/]")
    return Result(item.id, False, False, {}, "")


def _step_line(step: dict, template: dict, values: dict, with_value: bool = True) -> str:
    text = escape(fill(step["text"], template, values))
    return f"{text} = {fmt_number(step['value'])}" if with_value else f"{text} = ?"


def _right_in_unit(text: str, value: float, drawn: dict) -> bool:
    """check_number for a value given in the answer's unit: the unit's power of ten may be typed with it."""
    return any(check_number(text, v, drawn["tolerance"]) for v in (value, value * unit_factor(drawn["unit"])))


def _ask_calc(item: Item, drawn: dict, faded: int) -> tuple[str, bool]:
    """The kid's answer and whether it is right. With `faded` the last steps are blank and are the questions."""
    steps = drawn["steps"]
    faded = min(max(faded, 0), len(steps))
    if not faded:
        ui.console.print(f"[hint]{escape(NUMBER_HINT)}[/]")
        text = _ask_number(f"Jawaban ({drawn['unit']}):" if drawn["unit"] else "Jawaban:")
        return text, bool(text) and _right_in_unit(text, drawn["answer"], drawn)
    ui.console.print("[bold]Lengkapi langkahnya:[/]")
    for n, step in enumerate(steps[:len(steps) - faded], 1):
        ui.console.print(f"  {n}. {_step_line(step, item.template, drawn['values'])}")
    ui.console.print(f"[hint]{escape(NUMBER_HINT)}[/]")
    typed, right = [], True
    for n, step in enumerate(steps[len(steps) - faded:], len(steps) - faded + 1):
        ui.console.print(f"  {n}. {_step_line(step, item.template, drawn['values'], with_value=False)}")
        text = _ask_number(f"Langkah {n}:")
        typed.append(text)
        in_unit = math.isclose(step["value"], drawn["answer"])  # only then is the step in the answer's unit
        if text and (_right_in_unit(text, step["value"], drawn) if in_unit
                     else check_number(text, step["value"], drawn["tolerance"])):
            ui.console.print(f"     [good]{ui.icon('ok')}[/]")
        else:
            right = False
            ui.console.print(f"     [bad]{ui.icon('bad')}[/] Yang benar: {fmt_number(step['value'])}")
    return " | ".join(typed), right


def _outcomes(item: Item, right: bool, sure: bool, marks: list[bool] | None) -> dict[str, str]:
    good = CORRECT if sure else ALMOST
    overall = good if right else WRONG
    if item.kind != "bs" or marks is None:
        return {atom: overall for atom in item.atoms}
    per_atom = {}
    for atom in item.atoms:
        own = [ok for s, ok in zip(item.statements, marks) if s.atom == atom]
        per_atom[atom] = overall if not own else (good if all(own) else WRONG)
    return per_atom


def ask_item(item: Item, subj: Subject, rng, feedback: bool = True, faded: int = 0,
             settings: dict | None = None, on_result=None) -> Result:
    """Ask one question. feedback=False is exam mode: no confidence question and no feedback (a right answer
    counts as sure, so CORRECT). A calc template that can't be worked out gives an apology and a Result with
    an empty per_atom (nothing to schedule). on_result(result) is called once the answer (and confidence) is
    in, before the feedback: a q on the feedback screen can't lose the answer."""
    drawn, marks, stem = None, None, item.stem
    if item.kind == "calc":
        try:
            drawn = instantiate(item.template, rng)
        except ValueError:
            result = _apology(item)
            if on_result:
                on_result(result)
            return result
        stem = fill(item.stem, item.template, drawn["values"])
    _show_stem(item, stem)
    if item.kind == "bs":
        response, marks = _ask_bs(item)
        right = marks is not None and all(marks)
    elif item.kind == "mc":
        response = _ask_mc(item)
        right = response == item.answer
    else:
        response, right = _ask_calc(item, drawn, faded)
        drawn = {**drawn, "faded": min(max(faded, 0), len(drawn["steps"]))}
    if not response:
        sure = False  # "tidak tahu": asking how sure makes no sense
    elif not feedback:
        sure = True
    else:
        sure = keys(CONFIDENCE, hint="[bold]Seberapa yakin?[/]   [key]\\[1][/] yakin   [key]\\[2][/] ragu") == "1"
    result = Result(item.id, right, sure, _outcomes(item, right, sure, marks), response, drawn)
    if on_result:
        on_result(result)
    if feedback:
        show_feedback(item, result, subj, settings)
    return result


# ---- feedback ----------------------------------------------------------------------------------------------

def _full(item: Item, result: Result) -> None:
    c = ui.console
    if result.right and result.sure:
        c.print(f"[good]{ui.icon('ok')} Benar.[/]")
    elif result.right:
        c.print(f"[almost]{ui.icon('ok')} Benar[/] [hint](tapi kamu ragu: baca penjelasannya)[/]")
    elif not result.response:
        c.print(f"[bad]{ui.icon('bad')} Tidak dijawab.[/] Ini penjelasannya:")
    else:
        c.print(f"[bad]{ui.icon('bad')} Salah.[/]")
    if item.kind == "bs":
        said = result.response if len(result.response) == len(item.statements) else ""
        for n, s in enumerate(item.statements, 1):
            key = "B" if s.truth else "S"
            if said:
                mark = f"[good]{ui.icon('ok')}[/]" if said[n - 1] == key else f"[bad]{ui.icon('bad')}[/]"
                yours = f" [hint](jawabanmu {said[n - 1]})[/]" if said[n - 1] != key else ""
            else:
                mark, yours = "-", ""
            c.print(f"{mark} {n}. {escape(s.text)} [bold]{key}[/]{yours}")
            c.print(f"     {escape(s.why)}")
            if not s.truth and s.true_version:
                c.print(f"     [good]Yang benar:[/] {escape(s.true_version)}")
    elif item.kind == "mc":
        right = item.options[LETTERS.index(item.answer)]
        c.print(f"Jawaban benar: [bold]{item.answer}. {escape(right['text'])}[/]")
        c.print(escape(item.explanation))
        if result.response and result.response != item.answer and result.response in LETTERS[:len(item.options)]:
            chosen = item.options[LETTERS.index(result.response)]
            why = chosen.get("misconception") or "Pilihan ini tidak sesuai dengan penjelasan di atas."
            c.print(f"Kamu memilih [bold]{result.response}. {escape(chosen['text'])}[/]")
            c.print(f"     [bad]Kenapa salah:[/] {escape(why)}")
    else:
        _calc_full(item, result)
        return
    if item.kind == "bs":
        c.print(escape(item.explanation))


def _calc_full(item: Item, result: Result) -> None:
    c = ui.console
    drawn = result.drawn
    if not drawn:
        c.print(escape(item.explanation))
        return
    unit = f" {drawn['unit']}" if drawn["unit"] else ""
    c.print("[bold]Cara mengerjakan:[/]")
    for n, step in enumerate(drawn["steps"], 1):
        c.print(f"  {n}. {_step_line(step, item.template, drawn['values'])}")
    c.print(f"Jawaban: [bold]{fmt_number(drawn['answer'])}{escape(unit)}[/]")
    if result.response and not drawn.get("faded"):
        c.print(f"Jawabanmu: {escape(result.response)}")
        if not result.right:  # the kid's number is an intermediate value: they stopped at that step
            for n, step in enumerate(drawn["steps"][:-1], 1):
                if check_number(result.response, step["value"], drawn["tolerance"]):
                    c.print(f"[hint]Jawabanmu sama dengan hasil langkah {n}: lanjutkan dari situ.[/]")
                    break
    c.print(escape(item.explanation))


def _cards(item: Item, subj: Subject) -> list[Card]:
    return [subj.cards[a] for a in item.atoms if a in subj.cards]


def show_feedback(item: Item, result: Result, subj: Subject, settings: dict | None = None,
                  full: bool = False) -> None:
    """Spec 5.3: right + yakin -> one line, full explanation [p] and card [k] one key away; otherwise the
    full explanation at once. full=True (the practice exam's review): the full explanation always."""
    cards = _cards(item, subj)
    if result.right and result.sure and not full:
        ui.console.print(f"[good]{ui.icon('ok')} Benar![/]")
        options = {"": "lanjut", "p": "penjelasan"}
    else:
        _full(item, result)
        options = {"": "lanjut"}
    if cards:
        options["k"] = "kartu"
    while True:
        choice = keys(options)
        if choice == "p":
            _full(item, result)
            options.pop("p")
        elif choice == "k":
            for card in cards:
                show_card(card, settings or {})
        else:
            return


def review(item: Item, result: Result, subj: Subject, settings: dict | None = None) -> None:
    """A question answered earlier (the practice exam's review): the stem as the kid saw it (a calc with its
    drawn numbers), then the full feedback with the card one key away."""
    stem = item.stem
    if item.kind == "calc" and result.drawn and "values" in result.drawn:
        stem = fill(item.stem, item.template, result.drawn["values"])
    _show_stem(item, stem)
    show_feedback(item, result, subj, settings, full=True)


def show_card(card: Card, settings: dict) -> None:
    """One study card: title, picture (when it can be shown) and text."""
    ui.console.print()
    ui.title(f"Kartu: {card.title}")
    if card.picture:
        from .. import pictures
        pictures.show_row(ui.console, settings, [("", pictures.IMAGES_DIR / card.picture)])
    ui.console.print(escape(card.body))
    ui.console.print()


# ---- twins and worked examples -----------------------------------------------------------------------------

LEVEL_ORDER = ("K", "P")  # OSN-K atoms before OSN-P stretch atoms


def level_rank(subj: Subject, atom_id: str) -> int:
    """The atom's place in LEVEL_ORDER (an unknown atom counts as the highest level)."""
    lvl = level(subj, atom_id)
    return LEVEL_ORDER.index(lvl) if lvl in LEVEL_ORDER else len(LEVEL_ORDER)


def level(subj: Subject, atom_id: str) -> str:
    atom = subj.atoms.get(atom_id)
    return atom.level if atom else "P"  # "K" < "P"


def twin(item: Item, subj: Subject, used: set[str]) -> Item | None:
    """Another lesson question on the same atom: one sharing the primary atom first, else any shared atom.
    Never the same item, an exam_only item, one in `used`, or one with an atom above the primary (missed)
    atom's level (a K atom's twin tests K atoms only)."""
    top = level_rank(subj, item.atoms[0]) if item.atoms else len(LEVEL_ORDER)
    candidates = [o for o in subj.items.values()
                  if o.id != item.id and not o.exam_only and o.id not in used and set(o.atoms) & set(item.atoms)
                  and all(level_rank(subj, a) <= top for a in o.atoms)]
    for other in candidates:
        if item.atoms and item.atoms[0] in other.atoms:
            return other
    return candidates[0] if candidates else None


def worked_example(item: Item, rng) -> dict | None:
    """The full worked solution of a calc template with fresh numbers (spec 5.2). Returns the drawn numbers,
    or None when the template can't be worked out (an apology is shown)."""
    try:
        drawn = instantiate(item.template, rng)
    except ValueError:
        ui.console.print("[warn]Maaf, contoh soal ini sedang bermasalah. Kita lanjut.[/]")
        return None
    ui.console.print()
    ui.console.print("[note]Contoh soal[/]")
    ui.console.print(f"[bold]{escape(fill(item.stem, item.template, drawn['values']))}[/]")
    ui.console.print("[bold]Cara mengerjakan:[/]")
    for n, step in enumerate(drawn["steps"], 1):
        ui.console.print(f"  {n}. {_step_line(step, item.template, drawn['values'])}")
    unit = f" {drawn['unit']}" if drawn["unit"] else ""
    ui.console.print(f"Jawaban: [bold]{fmt_number(drawn['answer'])}{escape(unit)}[/]")
    ui.console.print(escape(item.explanation))
    keys({"": "lanjut"})
    return drawn
