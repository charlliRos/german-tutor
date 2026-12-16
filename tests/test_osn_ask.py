"""OSN questions (app/osn/ask.py): answering, confidence, per-atom outcomes, feedback, cards, twins, worked examples."""
import random
import unittest
from pathlib import Path
from unittest import mock

from app.answers import ALMOST, CORRECT, WRONG
from app.osn import ask
from app.osn.content import Item, load_subject
from app import ui
from app.ui import console

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"


def fake_keys(confidence="1", choices=()):
    """A ui.keys stand-in: answers the confidence question with `confidence`, other screens with the next of
    `choices` (if it is offered) or Enter. Records every option set it was shown."""
    queue = list(choices)
    shown = []

    def keys(options, hint=None, **_):
        shown.append(dict(options))
        if "1" in options and "2" in options:
            return confidence
        if queue and queue[0] in options:
            return queue.pop(0)
        return ""
    keys.shown = shown
    return keys


def calc_item(answer="m / 40", steps=None, vars_=None):
    template = {"vars": vars_ or {"m": [10, 10, 0]}, "answer": answer,
                "steps": steps if steps is not None else [{"text": "n = {m} / 40", "expr": "m / 40"}],
                "unit": "mol", "tolerance": 0.01}
    return Item("x.calc.01", "calc", "mol", ["demo.mol.konsep_mol"], "Berapa mol dalam {m} g NaOH?", [], [],
                None, template, "n = m / Mr.")


class AskCase(unittest.TestCase):
    def setUp(self):
        self.subj = load_subject("demo", root=FIXTURES)
        self.rng = random.Random(1)

    def run_item(self, item, answers, confidence="1", choices=(), **kw):
        answers = list(answers)
        keys = fake_keys(confidence, choices)
        with mock.patch("app.ui.ask", lambda *a, **k: answers.pop(0)), mock.patch("app.ui.keys", keys), \
                console.capture() as cap:
            result = ask.ask_item(item, self.subj, self.rng, **kw)
        self.keys = keys
        return result, " ".join(cap.get().split())


class BsTest(AskCase):
    def test_all_right_and_sure_gives_short_feedback(self):
        item = self.subj.items["demo.sel.membran.01"]  # BSBS
        result, out = self.run_item(item, ["bsbs"])
        self.assertTrue(result.right)
        self.assertTrue(result.sure)
        self.assertNotIn("Salah", out)
        self.assertNotIn(item.statements[1].true_version, out)  # the full explanation is one key away
        self.assertIn({"": "lanjut", "p": "penjelasan", "k": "kartu"}, self.keys.shown)
        self.assertEqual(result.per_atom, {"demo.sel.membran": CORRECT, "demo.sel.osmosis": CORRECT})

    def test_p_opens_the_full_explanation(self):
        item = self.subj.items["demo.sel.membran.01"]
        _, out = self.run_item(item, ["BSBS"], choices=["p"])
        self.assertIn(item.statements[1].true_version, out)
        self.assertNotIn("ragu", out.replace("yakin 2 ragu", ""))  # sure: no "tapi kamu ragu"

    def test_one_wrong_shows_full_feedback_with_true_version(self):
        item = self.subj.items["demo.sel.membran.01"]
        # statement 4 is false (S); answering B makes only it wrong
        result, out = self.run_item(item, ["BSBB"])
        self.assertFalse(result.right)
        self.assertIn("Salah", out)
        self.assertIn(item.statements[3].true_version, out)
        self.assertIn(item.statements[3].why, out)
        self.assertEqual(result.per_atom, {"demo.sel.membran": CORRECT, "demo.sel.osmosis": WRONG})

    def test_bad_letters_are_asked_again(self):
        item = self.subj.items["demo.sel.membran.01"]
        result, out = self.run_item(item, ["BSB", "BXBS", "BSBS"])
        self.assertTrue(result.right)
        self.assertEqual(result.response, "BSBS")

    def test_dont_know_is_wrong_without_confidence_question(self):
        item = self.subj.items["demo.sel.membran.01"]
        result, _ = self.run_item(item, ["?"])
        self.assertFalse(result.right)
        self.assertFalse(result.sure)
        self.assertNotIn({"1": "yakin", "2": "ragu"}, self.keys.shown)
        self.assertEqual(set(result.per_atom.values()), {WRONG})

    def test_card_key_shows_the_card(self):
        item = self.subj.items["demo.mol.konsentrasi.02"]
        _, out = self.run_item(item, ["BBSS"], choices=["k"])
        self.assertIn("Molaritas M = n / V", out)


class OnResultTest(AskCase):
    def test_on_result_is_called_before_the_feedback(self):
        item = self.subj.items["demo.sel.membran.01"]
        seen = []

        def keys(options, hint=None, **_):
            if "1" in options and "2" in options:
                return "1"
            raise ui.QuitSession  # q on the feedback screen
        with mock.patch("app.ui.ask", lambda *a, **k: "BSBS"), mock.patch("app.ui.keys", keys), console.capture():
            with self.assertRaises(ui.QuitSession):
                ask.ask_item(item, self.subj, self.rng, on_result=seen.append)
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].right and seen[0].sure)

    def test_on_result_called_for_a_broken_template(self):
        item = calc_item(answer="m / 0")
        seen = []
        with mock.patch("app.ui.keys", fake_keys()), console.capture():
            result = ask.ask_item(item, self.subj, self.rng, on_result=seen.append)
        self.assertEqual(seen, [result])
        self.assertEqual(result.per_atom, {})


class LevelTest(AskCase):
    def test_levels_compare_by_explicit_order(self):
        self.assertEqual(ask.level(self.subj, "demo.sel.membran"), "K")
        self.assertEqual(ask.level(self.subj, "demo.sel.transport_aktif"), "P")
        self.assertEqual(ask.level(self.subj, "no.such.atom"), "P")
        self.assertLess(ask.level_rank(self.subj, "demo.sel.membran"), ask.level_rank(self.subj, "demo.sel.transport_aktif"))
        with mock.patch("app.osn.ask.LEVEL_ORDER", ("P", "K")):  # the order list decides, not string comparison
            self.assertGreater(ask.level_rank(self.subj, "demo.sel.membran"),
                               ask.level_rank(self.subj, "demo.sel.transport_aktif"))

    def test_keys_is_public(self):
        with mock.patch("app.ui.keys", fake_keys()) as _:
            self.assertEqual(ask.keys({"": "lanjut"}), "")


class McTest(AskCase):
    def test_wrong_shows_chosen_misconception_and_right_option(self):
        item = self.subj.items["demo.mol.massa_molar.01"]  # D right
        result, out = self.run_item(item, ["b"])
        self.assertFalse(result.right)
        self.assertEqual(result.response, "B")
        self.assertIn(item.options[1]["misconception"], out)
        self.assertIn(item.explanation, out)
        self.assertIn("36 g", out)
        self.assertEqual(result.per_atom, {"demo.mol.massa_molar": WRONG, "demo.mol.konsep_mol": WRONG})

    def test_right_but_unsure_is_almost_with_full_feedback(self):
        item = self.subj.items["demo.mol.massa_molar.01"]
        result, out = self.run_item(item, ["D"], confidence="2")
        self.assertTrue(result.right)
        self.assertFalse(result.sure)
        self.assertEqual(result.per_atom, {"demo.mol.massa_molar": ALMOST, "demo.mol.konsep_mol": ALMOST})
        self.assertIn(item.explanation, out)

    def test_letter_outside_options_is_asked_again(self):
        item = self.subj.items["demo.mol.massa_molar.01"]
        result, _ = self.run_item(item, ["F", "D"])
        self.assertTrue(result.right)

    def test_exam_mode_asks_no_confidence_and_prints_no_feedback(self):
        item = self.subj.items["demo.mol.massa_molar.01"]
        result, out = self.run_item(item, ["B"], feedback=False)
        self.assertEqual(self.keys.shown, [])
        self.assertNotIn(item.options[1]["misconception"], out)
        self.assertNotIn(item.explanation, out)
        self.assertEqual(set(result.per_atom.values()), {WRONG})
        right, _ = self.run_item(item, ["D"], feedback=False)
        self.assertEqual(set(right.per_atom.values()), {CORRECT})


class CalcTest(AskCase):
    def test_accepts_comma_decimal(self):
        result, out = self.run_item(calc_item(), ["0,25"])
        self.assertTrue(result.right)
        self.assertEqual(result.per_atom, {"demo.mol.konsep_mol": CORRECT})
        self.assertIn("Berapa mol dalam 10 g NaOH?", out)

    def test_number_hint_mentions_comma_point_and_powers(self):
        _, out = self.run_item(calc_item(), ["0,25"])
        self.assertIn("koma", out)
        self.assertIn("titik", out)
        self.assertIn("×10^", out)
        self.assertIn("1.5e-3", out)

    def test_unreadable_number_is_asked_again(self):
        result, _ = self.run_item(calc_item(), ["dua", "0.25 mol"])
        self.assertTrue(result.right)

    def test_wrong_shows_worked_steps_with_the_drawn_numbers(self):
        result, out = self.run_item(calc_item(), ["4"])
        self.assertFalse(result.right)
        self.assertIn("n = 10 / 40", out)
        self.assertIn("0,25", out)
        self.assertEqual(result.per_atom, {"demo.mol.konsep_mol": WRONG})

    def test_answer_matching_a_step_says_where_it_stopped(self):
        item = calc_item(answer="m / 40 / 2", steps=[{"text": "n = {m} / 40", "expr": "m / 40"},
                                                      {"text": "M = n / 2", "expr": "m / 40 / 2"}])
        _, out = self.run_item(item, ["0,25"])
        self.assertIn("langkah 1", out)

    def test_unit_with_a_power_of_ten_may_be_typed_with_it(self):
        item = calc_item(answer="4.97", steps=[{"text": "E", "expr": "4.97"}])
        item.template["unit"] = "× 10⁻¹⁹ J"
        for text, right in (("4,97", True), ("4,97 × 10⁻¹⁹ J", True), ("4,97×10^-19", True),
                            ("4.97e-19 J", True), ("4,97 × 10⁻¹⁸ J", False), ("5,97×10^-19", False)):
            with self.subTest(text):
                result, _ = self.run_item(item, [text])
                self.assertEqual(result.right, right)

    def test_faded_final_step_takes_the_unit_power_but_earlier_steps_do_not(self):
        item = calc_item(answer="2", steps=[{"text": "a", "expr": "7"}, {"text": "b", "expr": "2"}])
        item.template["unit"] = "10⁹ s⁻¹"
        result, _ = self.run_item(item, ["7", "2×10^9 s⁻¹"], faded=2)
        self.assertTrue(result.right)
        result, _ = self.run_item(item, ["7×10^9", "2"], faded=2)
        self.assertFalse(result.right)

    def test_bad_template_does_not_crash(self):
        item = calc_item(answer="m / 0")
        result, out = self.run_item(item, [])
        self.assertFalse(result.right)
        self.assertEqual(result.per_atom, {})
        self.assertIn("Maaf", out)

    def test_fixture_items_fill_their_stems(self):
        item = self.subj.items["demo.mol.konsentrasi.01"]
        answers = iter(["1"])
        with mock.patch("app.ui.ask", lambda *a, **k: next(answers)), mock.patch("app.ui.keys", fake_keys()), \
                console.capture() as cap:
            result = ask.ask_item(item, self.subj, random.Random(3))
        self.assertNotIn("{", cap.get())
        self.assertIsNotNone(result.drawn)

    def test_faded_blanks_last_steps_and_checks_each(self):
        item = calc_item(answer="m / 40 / 2", steps=[{"text": "n = {m} / 40", "expr": "m / 40"},
                                                      {"text": "M = n / 2", "expr": "m / 40 / 2"}])
        result, out = self.run_item(item, ["0,25", "0,125"], faded=2)
        self.assertTrue(result.right)
        result, out = self.run_item(item, ["9"], faded=1)  # only step 2 is blank
        self.assertFalse(result.right)
        self.assertIn("n = 10 / 40", out)

    def test_worked_example_shows_every_step_and_the_answer(self):
        item = calc_item()
        with mock.patch("app.ui.keys", fake_keys()), console.capture() as cap:
            ask.worked_example(item, self.rng)
        out = " ".join(cap.get().split())
        self.assertIn("n = 10 / 40", out)
        self.assertIn("0,25 mol", out)


class TwinTest(AskCase):
    def test_never_same_item_nor_exam_only_nor_used(self):
        for item in self.subj.items.values():
            for _ in range(2):
                other = ask.twin(item, self.subj, set())
                if other is None:
                    continue
                self.assertNotEqual(other.id, item.id)
                self.assertFalse(other.exam_only)
                self.assertTrue(set(other.atoms) & set(item.atoms))

    def test_prefers_primary_atom_and_skips_used(self):
        item = self.subj.items["demo.sel.osmosis.01"]
        first = ask.twin(item, self.subj, set())
        self.assertIn("demo.sel.osmosis", first.atoms)
        second = ask.twin(item, self.subj, {first.id})
        self.assertNotEqual(second.id, first.id)
        everything = set(self.subj.items)
        self.assertIsNone(ask.twin(item, self.subj, everything))

    def test_k_atom_twin_never_has_a_p_atom(self):
        levels = {a.id: a.level for a in self.subj.atoms.values()}
        for item in self.subj.items.values():
            if levels[item.atoms[0]] != "K":
                continue
            used = set()
            while (other := ask.twin(item, self.subj, used)) is not None:
                self.assertTrue(all(levels[a] == "K" for a in other.atoms), other.id)
                used.add(other.id)

    def test_only_exam_only_twin_gives_none(self):
        items = dict(self.subj.items)
        lone = Item("demo.mol.konsentrasi.90", "mc", "mol", ["demo.mol.konsentrasi"], "?", [],
                    [{"text": "a"}, {"text": "b"}], "A", None, "x")
        exam = Item("demo.mol.konsentrasi.91", "mc", "mol", ["demo.mol.konsentrasi"], "?", [],
                    [{"text": "a"}, {"text": "b"}], "A", None, "x", exam_only=True)
        self.subj.items = {lone.id: lone, exam.id: exam,
                           **{k: v for k, v in items.items() if "demo.mol.konsentrasi" not in v.atoms}}
        self.assertIsNone(ask.twin(lone, self.subj, set()))


class FormatTest(unittest.TestCase):
    def test_var_without_decimals_has_no_float_noise(self):
        self.assertEqual(ask.fill("{v} L", {"vars": {"v": "x"}}, {"v": 0.1 + 0.2}), "0,3 L")
        self.assertEqual(ask.fill("{v} L", {"vars": {}}, {"v": 2.0}), "2 L")
        self.assertEqual(ask.fill("{v} L", {"vars": {"v": [0, 1, 2]}}, {"v": 0.5}), "0,50 L")

    def test_thousands_get_a_dot(self):
        self.assertEqual(ask.fill("{k} cm⁻¹", {"vars": {"k": [500, 4000, 0]}}, {"k": 3500}), "3.500 cm⁻¹")
        self.assertEqual(ask.fill("{k}", {"vars": {"k": [0, 1e6, 2]}}, {"k": 1234567.5}), "1.234.567,50")
        self.assertEqual(ask.fill("{k}", {"vars": {}}, {"k": -1312.0}), "-1.312")
        self.assertEqual(ask.fill("{k}", {"vars": {}}, {"k": 999.0}), "999")
        self.assertEqual(ask.fmt_number(1312.0), "1.312")
        self.assertEqual(ask.fmt_number(-5248.0), "-5.248")
        self.assertEqual(ask.fmt_number(0.25), "0,25")
        self.assertEqual(ask.fmt_number(1.5e-5), "1,5×10^-5")
        self.assertEqual(ask.fmt_number(6.02e23), "6,02×10^23")


class KeysTest(unittest.TestCase):
    def run_keys(self, answers, **kw):
        answers = iter(answers)
        with mock.patch("app.ui._read", lambda *a, **k: next(answers)), console.capture() as cap:
            choice = ui.keys({"": "lanjut"}, **kw)
        return choice, cap.get()

    def test_german_default_unchanged(self):
        _, out = self.run_keys(["x", ""])
        self.assertIn("(q = stop)", out)
        self.assertIn("'x' isn't an option here.", out)

    def test_indonesian_texts(self):
        _, out = self.run_keys(["x", ""], quit_hint=ask.QUIT_HINT, not_option=ask.NOT_OPTION)
        self.assertIn("(q = berhenti)", out)
        self.assertIn("Pilihan itu tidak ada di sini.", out)
        self.assertNotIn("stop", out)
        self.assertNotIn("isn't", out)

    def test_osn_feedback_keys_are_indonesian(self):
        subj = load_subject("demo", root=FIXTURES)
        reads = iter(["BSBS", "1", "x", ""])
        with mock.patch("app.ui._read", lambda *a, **k: next(reads)), console.capture() as cap:
            ask.ask_item(subj.items["demo.sel.membran.01"], subj, random.Random(1))
        out = cap.get()
        self.assertNotIn("(q = stop)", out)
        self.assertNotIn("isn't an option", out)
        self.assertIn("(q = berhenti)", out)


class CardTest(unittest.TestCase):
    def test_show_card_prints_title_and_body(self):
        subj = load_subject("demo", root=FIXTURES)
        card = subj.cards["demo.mol.konsentrasi"]
        with console.capture() as cap:
            ask.show_card(card, {"pictures": "off"})
        out = " ".join(cap.get().split())
        self.assertIn("Molaritas", out)
        self.assertIn("250 mL = 0,25 L", out)


if __name__ == "__main__":
    unittest.main()
