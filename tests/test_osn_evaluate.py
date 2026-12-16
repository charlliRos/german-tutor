"""OSN safe evaluator, calculation templates (app/osn/evaluate.py) and answer checking (app/osn/answers.py)."""
import math
import random
import unittest
from pathlib import Path

from app.osn.answers import check_bs, check_number, normalize_formula, parse_number
from app.osn.content import load_subject
from app.osn.evaluate import evaluate, instantiate

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"


class EvaluateTests(unittest.TestCase):
    def test_log_is_base_10(self):
        self.assertEqual(evaluate("log(x)", {"x": 100}), 2)

    def test_arithmetic_and_functions(self):
        self.assertAlmostEqual(evaluate("(a + b) * 2 - c / 4", {"a": 1, "b": 2, "c": 8}), 4)
        self.assertAlmostEqual(evaluate("-x ** 2", {"x": 3}), -9)
        self.assertAlmostEqual(evaluate("ln(e)", {}), 1)
        self.assertAlmostEqual(evaluate("exp(0) + sqrt(16) + abs(-2)", {}), 7)
        self.assertEqual(evaluate("round(2.567, 2)", {}), 2.57)
        self.assertEqual(evaluate("round(2.5)", {}), 2)

    def test_constants(self):
        self.assertAlmostEqual(evaluate("R", {}), 8.314)
        self.assertAlmostEqual(evaluate("F", {}), 96485)
        self.assertAlmostEqual(evaluate("NA", {}), 6.022e23)
        self.assertAlmostEqual(evaluate("Kw", {}), 1e-14)
        self.assertAlmostEqual(evaluate("pi", {}), math.pi)
        self.assertAlmostEqual(evaluate("-log(Kw)", {}), 14)

    def test_returns_float(self):
        self.assertIsInstance(evaluate("1 + 1", {}), float)

    def test_rejects_unsafe_or_unknown(self):
        bad = [
            "__import__('os')", "x.real", "(1).__class__", "lambda: 1", "[1, 2]", "x[0]",
            "[i for i in (1, 2)]", "'abc'", "y + 1", "open('f')", "round(x, ndigits=1)",
            "x if x else 1", "x < 2", "1 // 2", "5 % 2", "True", "1j", "f(1)", "log", "log(1, 2)",
            "sqrt()", "", "1 +", "x = 1", "2 ** 10000", "10 ** -2000", "(-8) ** 0.5", "1 / 0",
            "log(0)", "sqrt(-1)", "exp(100000)", "1e308 * 10", "(1,)", "not 1", "~1", 42,
        ]
        for expr in bad:
            with self.subTest(expr=expr):
                with self.assertRaises(ValueError):
                    evaluate(expr, {"x": 4.0})

    def test_deep_nesting_is_value_error(self):
        with self.assertRaises(ValueError):
            evaluate("(" * 5000 + "1" + ")" * 5000, {})
        with self.assertRaises(ValueError):
            evaluate("-" * 100000 + "1", {})
        with self.assertRaises(ValueError):  # short enough to parse, deep enough to recurse
            evaluate("-" * 1990 + "1", {})
        with self.assertRaises(ValueError):
            evaluate("(" * 900 + "1" + ")" * 900, {})


class InstantiateTests(unittest.TestCase):
    TEMPLATE = {
        "vars": {"m": [1, 30, 1], "v": [0.1, 2, 2]},
        "answer": "m / 58.5 / v",
        "steps": [{"text": "n = {m} / 58,5", "expr": "m / 58.5"}, {"text": "M = n / {v}", "expr": "m / 58.5 / v"}],
        "unit": "M",
        "tolerance": 0.02,
    }

    def test_same_seed_same_values(self):
        a = instantiate(self.TEMPLATE, random.Random(7))
        b = instantiate(self.TEMPLATE, random.Random(7))
        self.assertEqual(a, b)

    def test_answer_and_steps_match_evaluate(self):
        for seed in range(50):
            got = instantiate(self.TEMPLATE, random.Random(seed))
            values = got["values"]
            self.assertTrue(1 <= values["m"] <= 30)
            self.assertTrue(0.1 <= values["v"] <= 2)
            self.assertEqual(values["m"], round(values["m"], 1))
            self.assertEqual(values["v"], round(values["v"], 2))
            self.assertEqual(got["answer"], evaluate("m / 58.5 / v", values))
            self.assertEqual([s["text"] for s in got["steps"]], ["n = {m} / 58,5", "M = n / {v}"])
            self.assertEqual(got["steps"][0]["value"], evaluate("m / 58.5", values))
            self.assertEqual(got["steps"][1]["value"], got["answer"])
            self.assertEqual(got["unit"], "M")
            self.assertEqual(got["tolerance"], 0.02)

    def test_defaults(self):
        got = instantiate({"vars": {"x": [2, 2, 0]}, "answer": "x * R"}, random.Random(1))
        self.assertEqual(got["values"], {"x": 2})
        self.assertAlmostEqual(got["answer"], 2 * 8.314)
        self.assertEqual(got["steps"], [])
        self.assertEqual(got["unit"], "")
        self.assertEqual(got["tolerance"], 0.01)

    def test_rounded_values_stay_in_range(self):
        for seed in range(200):
            got = instantiate({"vars": {"x": [0.15, 0.2, 1], "y": [0.5, 1.4, 0]}, "answer": "x + y"},
                              random.Random(seed))
            self.assertEqual(got["values"]["x"], 0.2)
            self.assertEqual(got["values"]["y"], 1)

        class AtLow:  # always draws the low end: round(0.15, 1) is 0.1, below the range
            def uniform(self, lo, hi):
                return lo

        got = instantiate({"vars": {"x": [0.15, 0.2, 1]}, "answer": "x"}, AtLow())
        self.assertEqual(got["values"]["x"], 0.2)
        for seed in range(200):
            got = instantiate({"vars": {"lo": [0.12, 0.2, 1], "hi": [0.1, 0.16, 1]}, "answer": "lo + hi"},
                              random.Random(seed))
            self.assertEqual(got["values"]["lo"], 0.2)
            self.assertEqual(got["values"]["hi"], 0.1)

    def test_no_value_with_those_decimals_in_range(self):
        with self.assertRaises(ValueError):
            instantiate({"vars": {"x": [0.11, 0.19, 1]}, "answer": "x"}, random.Random(0))

    def test_non_finite_tolerance_is_value_error(self):
        for tolerance in [float("nan"), float("inf")]:
            with self.subTest(tolerance=tolerance):
                with self.assertRaises(ValueError):
                    instantiate({"vars": {"x": [1, 2, 0]}, "answer": "x", "tolerance": tolerance},
                                random.Random(0))

    def test_bad_templates_are_value_error(self):
        bad = [
            {"vars": {"x": [1, 2]}, "answer": "x"},
            {"vars": {"x": [3, 1, 0]}, "answer": "x"},
            {"vars": {"x": ["a", 2, 0]}, "answer": "x"},
            {"vars": {"x": [1, 2, -1]}, "answer": "x"},
            {"vars": {"x": [1, 2, 0]}, "answer": "y"},
            {"vars": {"x": [1, 2, 0]}, "answer": "x", "steps": [{"text": "t", "expr": "x.y"}]},
            {"vars": {"x": [1, 2, 0]}, "answer": "x", "steps": ["nope"]},
            {"vars": {"x": [1, 2, 0]}},
            {"answer": "1"},
            "not a dict",
        ]
        for template in bad:
            with self.subTest(template=template):
                with self.assertRaises(ValueError):
                    instantiate(template, random.Random(0))

    def test_every_demo_calc_template_instantiates(self):
        subject = load_subject("demo", root=FIXTURES)
        calcs = [item for item in subject.items.values() if item.kind == "calc"]
        self.assertTrue(calcs)
        for item in calcs:
            for seed in range(20):
                with self.subTest(item=item.id, seed=seed):
                    got = instantiate(item.template, random.Random(seed))
                    self.assertTrue(math.isfinite(got["answer"]))


class ParseNumberTests(unittest.TestCase):
    def test_forms(self):
        cases = {
            "1,2×10^-3": 0.0012, "0,25 M": 0.25, "0.25": 0.25, "  42 ": 42, "-3,5": -3.5, "+2": 2,
            "1.2e-3": 0.0012, "1,2E3 mol": 1200, "1,2 x 10^-3": 0.0012, "1.2*10**3": 1200,
            "6,02 × 10^23 partikel": 6.02e23, "2×10⁻³": 0.002, "1,5·10^2": 150, ",5": 0.5,
            "10^-3": 0.001, "−7": -7, "1.234,5": 1234.5, "12 g": 12, "3 %": 3,
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertAlmostEqual(parse_number(text), want, delta=abs(want) * 1e-12)

    def test_indonesian_thousands_dots(self):
        cases = {
            "1.000": 1000, "12.500": 12500, "1.234.567": 1234567, "1.500 g": 1500, "-2.000": -2000,
            "1,5": 1.5, "1.000,5": 1000.5,
            "0.25": 0.25, "1.5": 1.5, "1.25": 1.25, "0.125": 0.125, "1.2345": 1.2345, "0.500": 0.5,
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertAlmostEqual(parse_number(text), want, delta=abs(want) * 1e-12)

    def test_unparseable_is_none(self):
        for text in ["", "   ", "abc", "M 0,25", "1 2", "1,2,3", "--1", "e5", "1e", "1×10^", None, 5,
                     "1e5000", "1,2×10^5000", "9" * 400, "1e" + "9" * 5000, "1" * 5000]:
            with self.subTest(text=text):
                self.assertIsNone(parse_number(text))


class CheckNumberTests(unittest.TestCase):
    def test_check_accepts_either_reading_of_a_dot_before_three_digits(self):
        for text, answer in (("4.745", 4.745), ("-4.745", -4.745), ("4.745 M", 4.745), ("4.745e-3", 0.004745),
                             ("4.745×10^-3", 0.004745), ("1.000", 1000), ("12.500", 12500),
                             ("1.234.567", 1234567)):
            with self.subTest(text):
                self.assertTrue(check_number(text, answer, 0.01))
        self.assertFalse(check_number("1.234.567", 1.234567, 0.01))
        self.assertFalse(check_number("1.234,5", 1.2345, 0.01))
        self.assertFalse(check_number("4.745", 47.45, 0.01))

    def test_unit_e_after_a_space_is_a_unit_but_a_half_typed_exponent_is_not(self):
        self.assertEqual(parse_number("0,76 e"), 0.76)
        self.assertEqual(parse_number("0,76 elektron"), 0.76)
        self.assertEqual(parse_number("1,5e-3"), 0.0015)
        for text in ("1,5e", "1,5e-", "1,5 e-3", "1,5 e-"):
            with self.subTest(text):
                self.assertIsNone(parse_number(text))

    def test_relative_tolerance(self):
        self.assertTrue(check_number("0,25 M", 0.2512, 0.01))
        self.assertTrue(check_number("0,2512", 0.2512, 0.01))
        self.assertFalse(check_number("0,24", 0.2512, 0.01))
        self.assertTrue(check_number("101", 100, 0.01))
        self.assertFalse(check_number("101,5", 100, 0.01))
        self.assertTrue(check_number("-99", -100, 0.01))

    def test_zero_answer_uses_absolute_tolerance(self):
        self.assertTrue(check_number("0,005", 0, 0.01))
        self.assertFalse(check_number("0,05", 0, 0.01))

    def test_unparseable_is_wrong(self):
        self.assertFalse(check_number("tidak tahu", 0.25, 0.01))


class NormalizeFormulaTests(unittest.TestCase):
    def test_sub_and_superscripts(self):
        self.assertEqual(normalize_formula("H₂SO₄"), normalize_formula("H2SO4"))
        self.assertEqual(normalize_formula("SO₄²⁻"), normalize_formula("SO4^2-"))
        self.assertEqual(normalize_formula("Fe³⁺"), "Fe3+")

    def test_non_text_is_empty(self):
        self.assertEqual(normalize_formula(None), "")
        self.assertEqual(normalize_formula(5), "")

    def test_spaces_underscores_carets_removed_case_kept(self):
        self.assertEqual(normalize_formula(" H_2 O "), "H2O")
        self.assertEqual(normalize_formula("Ca^2+"), "Ca2+")
        self.assertNotEqual(normalize_formula("CO"), normalize_formula("Co"))


class CheckBsTests(unittest.TestCase):
    TRUTHS = [True, False, False, True]

    def test_forms(self):
        for text in ["b s s b", "BSSB", "bssb", "B, S, S, B", "TFFT", "t f f t", " B S S B "]:
            with self.subTest(text=text):
                self.assertEqual(check_bs(text, self.TRUTHS), [True] * 4)

    def test_marks_each_statement(self):
        self.assertEqual(check_bs("BBSS", self.TRUTHS), [True, False, True, False])

    def test_wrong_count_or_letter_is_none(self):
        for text in ["BSS", "BSSBB", "BSXB", "", "1001", None]:
            with self.subTest(text=text):
                self.assertIsNone(check_bs(text, self.TRUTHS))


if __name__ == "__main__":
    unittest.main()
