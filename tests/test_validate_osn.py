"""The OSN format check (tools/validate_osn.py) on the demo subject and broken copies of it."""
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import validate_osn  # noqa: E402
from validate_osn import check_subject  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"


class DemoIsValid(unittest.TestCase):
    def test_demo_has_no_errors(self):
        self.assertEqual(check_subject("demo", FIXTURES), [])

    def test_demo_has_no_errors_without_reviews(self):
        self.assertEqual(check_subject("demo", FIXTURES, require_reviews=False), [])


class BrokenCopy(unittest.TestCase):
    """Each test breaks one thing in a temp copy of the demo and expects exactly one error about it."""

    name = "demo"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        shutil.copytree(FIXTURES / "demo", self.tmp / self.name)

    def read(self, rel):
        return json.loads((self.tmp / self.name / rel).read_text(encoding="utf-8"))

    def write(self, rel, data):
        (self.tmp / self.name / rel).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def item(self, data, iid):
        return next(i for i in data["items"] if i["id"] == iid)

    def one_error(self, *parts, require_reviews=True):
        errors = check_subject(self.name, self.tmp, require_reviews=require_reviews)
        self.assertEqual(len(errors), 1, errors)
        for part in parts:
            self.assertIn(part, errors[0])
        return errors[0]


class Mutations(BrokenCopy):
    def test_prereq_cycle(self):
        syl = self.read("syllabus.json")
        syl["topics"][1]["atoms"][0]["prereqs"] = ["demo.mol.konsentrasi"]  # massa_molar <- konsentrasi
        self.write("syllabus.json", syl)
        self.one_error("demo/syllabus.json", "cycle", "demo.mol.massa_molar", "demo.mol.konsentrasi")

    def test_missing_card(self):
        cards = self.read("cards/mol.json")
        cards["cards"] = [c for c in cards["cards"] if c["atom"] != "demo.mol.konsep_mol"]
        self.write("cards/mol.json", cards)
        self.one_error("demo/cards/mol.json", "demo.mol.konsep_mol", "card")

    def test_false_statement_without_true_version(self):
        items = self.read("items/sel.json")
        del self.item(items, "demo.sel.membran.01")["statements"][1]["true_version"]
        self.write("items/sel.json", items)
        self.one_error("demo/items/sel.json", "demo.sel.membran.01", "statement 2", "true_version")

    def test_template_divides_by_zero_at_range_end(self):
        items = self.read("items/mol.json")
        self.item(items, "demo.mol.konsentrasi.01")["template"]["vars"]["v"] = [0, 2, 2]
        self.write("items/mol.json", items)
        self.one_error("demo/items/mol.json", "demo.mol.konsentrasi.01", "v=0")

    def test_exam_count_mismatch(self):
        exam = self.read("exams/k_01.json")
        exam["items"] = exam["items"][:3]
        self.write("exams/k_01.json", exam)
        self.one_error("demo/exams/k_01.json", "3", "4")

    def test_missing_review(self):
        rev = self.read("review/sel.json")
        rev["reviews"] = [r for r in rev["reviews"] if r["id"] != "demo.sel.osmosis.02"]
        self.write("review/sel.json", rev)
        self.one_error("demo/review/sel.json", "demo.sel.osmosis.02", "review")

    def test_missing_review_ignored_without_reviews(self):
        rev = self.read("review/sel.json")
        rev["reviews"] = [r for r in rev["reviews"] if r["id"] != "demo.sel.osmosis.02"]
        self.write("review/sel.json", rev)
        self.assertEqual(check_subject(self.name, self.tmp, require_reviews=False), [])


class MoreRules(BrokenCopy):
    def test_review_verdict_fix(self):
        rev = self.read("review/mol.json")
        rev["reviews"][0].update(verdict="fix", problem="Contoh salah")
        self.write("review/mol.json", rev)
        self.one_error("demo/review/mol.json", "demo.mol.massa_molar", "fix", "Contoh salah")

    def test_review_file_missing(self):
        (self.tmp / "demo" / "review" / "mol.json").unlink()
        self.one_error("demo/review/mol.json")

    def test_mc_wrong_option_without_misconception(self):
        items = self.read("items/sel.json")
        del self.item(items, "demo.sel.osmosis.01")["options"][0]["misconception"]
        self.write("items/sel.json", items)
        self.one_error("demo/items/sel.json", "demo.sel.osmosis.01", "option A", "misconception")

    def test_false_statement_without_misconception(self):
        items = self.read("items/sel.json")
        del self.item(items, "demo.sel.membran.01")["statements"][3]["misconception"]
        self.write("items/sel.json", items)
        self.one_error("demo/items/sel.json", "demo.sel.membran.01", "statement 4", "misconception")

    def test_duplicate_stem(self):
        items = self.read("items/sel.json")
        self.item(items, "demo.sel.membran.03")["stem"] = "  sel DARAH merah dimasukkan ke dalam air suling apa yang terjadi"
        self.write("items/sel.json", items)
        self.one_error("demo.sel.membran.03", "demo.sel.osmosis.01", "stem")

    def test_too_few_items_for_atom(self):
        items = self.read("items/mol.json")
        items["items"] = [i for i in items["items"] if i["id"] != "demo.mol.konsentrasi.03"]
        self.write("items/mol.json", items)
        rev = self.read("review/mol.json")
        rev["reviews"] = [r for r in rev["reviews"] if r["id"] != "demo.mol.konsentrasi.03"]
        self.write("review/mol.json", rev)
        self.one_error("demo/items/mol.json", "demo.mol.konsentrasi", "2", "3")

    def test_item_with_p_atom_does_not_count_for_k_atom(self):
        # demo.sel.membran.03 counts for the K atoms membran and osmosis; adding the P atom makes it count for neither
        items = self.read("items/sel.json")
        self.item(items, "demo.sel.membran.03")["atoms"].append("demo.sel.transport_aktif")
        self.write("items/sel.json", items)
        errors = check_subject("demo", self.tmp)
        self.assertEqual(len(errors), 2, errors)
        self.assertTrue(any("demo.sel.membran:" in e for e in errors), errors)
        self.assertTrue(any("demo.sel.osmosis:" in e for e in errors), errors)

    def test_exam_item_kind_not_in_exam_format(self):
        syl = self.read("syllabus.json")
        syl["exam_format"]["kinds"] = ["bs"]
        del syl["exam_format"]["scoring"]["mc"]
        self.write("syllabus.json", syl)
        errors = check_subject("demo", self.tmp)
        # demo.sel.transport_aktif's lesson items are mc + one bs (osmosis.02): still fine. Exams use mc items.
        self.assertTrue(any("demo/exams/k_01.json" in e and "mc" in e for e in errors), errors)

    def test_exam_kind_without_scoring_rule(self):
        syl = self.read("syllabus.json")
        del syl["exam_format"]["scoring"]["mc"]
        self.write("syllabus.json", syl)
        errors = check_subject("demo", self.tmp)
        self.assertTrue(any("demo/exams/k_01.json" in e and "scoring" in e for e in errors), errors)

    def test_exam_item_not_exam_only(self):
        exam = self.read("exams/k_01.json")
        exam["items"][0] = "demo.sel.membran.01"
        self.write("exams/k_01.json", exam)
        self.one_error("demo/exams/k_01.json", "demo.sel.membran.01", "exam_only")

    def test_exam_unknown_item(self):
        exam = self.read("exams/k_01.json")
        exam["items"].append("demo.sel.nope.01")
        self.write("exams/k_01.json", exam)
        errors = check_subject("demo", self.tmp)
        self.assertTrue(any("demo.sel.nope.01" in e for e in errors), errors)

    def test_bad_json_file_is_an_error_not_a_crash(self):
        (self.tmp / "demo" / "items" / "sel.json").write_text("{not json", encoding="utf-8")
        errors = check_subject("demo", self.tmp)
        self.assertTrue(any("demo/items/sel.json" in e for e in errors), errors)

    def test_missing_subject_is_an_error(self):
        errors = check_subject("nothing", self.tmp)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("nothing/syllabus.json", errors[0])

    def test_bad_template_is_an_error_not_a_crash(self):
        items = self.read("items/mol.json")
        self.item(items, "demo.mol.konsep_mol.01")["template"]["answer"] = "__import__('os')"
        self.write("items/mol.json", items)
        self.one_error("demo/items/mol.json", "demo.mol.konsep_mol.01")

    def test_template_var_range_overflow_is_an_error_not_a_crash(self):
        items = self.read("items/mol.json")
        self.item(items, "demo.mol.konsep_mol.01")["template"]["vars"]["m"] = [2, 1e308, 1]
        self.write("items/mol.json", items)
        errors = check_subject("demo", self.tmp)
        self.assertTrue(any("demo.mol.konsep_mol.01" in e for e in errors), errors)

    def test_stem_placeholder_not_a_var(self):
        items = self.read("items/mol.json")
        self.item(items, "demo.mol.konsep_mol.01")["stem"] += " ({x} kali)"
        self.write("items/mol.json", items)
        self.one_error("demo/items/mol.json", "demo.mol.konsep_mol.01", "{x}")

    def test_bs_needs_four_statements(self):
        items = self.read("items/sel.json")
        self.item(items, "demo.sel.membran.01")["statements"].pop()
        self.write("items/sel.json", items)
        self.one_error("demo/items/sel.json", "demo.sel.membran.01", "4 statements")

    def test_mc_needs_five_options(self):
        items = self.read("items/sel.json")
        self.item(items, "demo.sel.osmosis.01")["options"].pop()
        self.write("items/sel.json", items)
        self.one_error("demo/items/sel.json", "demo.sel.osmosis.01", "5 options")

    def test_item_id_names_primary_atom(self):
        items = self.read("items/sel.json")
        self.item(items, "demo.sel.membran.01")["atoms"].reverse()
        self.write("items/sel.json", items)
        self.one_error("demo/items/sel.json", "demo.sel.membran.01", "demo.sel.osmosis")

    def test_weight_out_of_range(self):
        syl = self.read("syllabus.json")
        syl["topics"][0]["atoms"][0]["weight"] = 5
        self.write("syllabus.json", syl)
        self.one_error("demo/syllabus.json", "demo.sel.membran", "weight")


class KimiaSkillAtoms(BrokenCopy):
    name = "kimia"

    def test_demo_as_kimia_is_valid(self):
        self.assertEqual(check_subject("kimia", self.tmp), [])

    def test_skill_atom_without_calc_template(self):
        syl = self.read("syllabus.json")
        syl["topics"][0]["atoms"][0]["kind"] = "skill"  # demo.sel.membran: no calc item lists it
        self.write("syllabus.json", syl)
        self.one_error("kimia/items/sel.json", "demo.sel.membran", "calc")


class Cli(unittest.TestCase):
    def test_clean_subject_exits_0(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = validate_osn.main(["demo"], root=FIXTURES)
        self.assertEqual(code, 0)

    def test_errors_are_printed_and_exit_1(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = validate_osn.main(["nothing"], root=FIXTURES)
        self.assertEqual(code, 1)
        self.assertIn("nothing/syllabus.json", out.getvalue())

    def test_no_reviews_flag(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        shutil.copytree(FIXTURES / "demo", tmp / "demo")
        shutil.rmtree(tmp / "demo" / "review")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(validate_osn.main(["demo"], root=tmp), 1)
            self.assertEqual(validate_osn.main(["demo", "--no-reviews"], root=tmp), 0)


if __name__ == "__main__":
    unittest.main()
