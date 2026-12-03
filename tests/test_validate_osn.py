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
from app.osn.content import content_hash, load_subject  # noqa: E402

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

    def write(self, rel, data, restamp=True):
        """Write one file. A changed card or item would also make its ok review stale (an extra error); restamp
        moves the review hashes to the new content, so each test sees only the rule it breaks."""
        (self.tmp / self.name / rel).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        if restamp and rel.startswith(("cards/", "items/")):
            subj = load_subject(self.name, self.tmp)
            for path in (self.tmp / self.name / "review").glob("*.json"):
                rev = json.loads(path.read_text(encoding="utf-8"))
                for r in rev.get("reviews", []):
                    if isinstance(r, dict) and "hash" in r:
                        r["hash"] = content_hash(subj, r.get("id"))
                path.write_text(json.dumps(rev, ensure_ascii=False), encoding="utf-8")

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

    def test_duplicate_mc_item(self):
        # same stem (after normalising) and the same options, in another order: a true duplicate
        items = self.read("items/sel.json")
        first, second = self.item(items, "demo.sel.osmosis.01"), self.item(items, "demo.sel.membran.03")
        second["stem"] = "  sel DARAH merah dimasukkan ke dalam air suling apa yang terjadi"
        second["options"] = first["options"][1:] + first["options"][:1]
        second["answer"] = "A"
        self.write("items/sel.json", items)
        self.one_error("demo.sel.membran.03", "demo.sel.osmosis.01", "same")

    def test_same_stem_different_options_is_fine(self):
        items = self.read("items/sel.json")
        self.item(items, "demo.sel.membran.03")["stem"] = self.item(items, "demo.sel.osmosis.01")["stem"]
        self.write("items/sel.json", items)
        self.assertEqual(check_subject("demo", self.tmp), [])

    def test_generic_bs_stem_with_different_statements_is_fine(self):
        items = self.read("items/sel.json")
        for iid in ("demo.sel.membran.01", "demo.sel.osmosis.02"):
            self.item(items, iid)["stem"] = "Tentukan B atau S untuk setiap pernyataan."
        self.write("items/sel.json", items)
        self.assertEqual(check_subject("demo", self.tmp), [])

    def test_duplicate_bs_item(self):
        items = self.read("items/sel.json")
        first, second = self.item(items, "demo.sel.membran.01"), self.item(items, "demo.sel.membran.03")
        second.update(kind="bs", stem="Tentukan B atau S untuk setiap pernyataan.", statements=first["statements"])
        first["stem"] = "Tentukan B atau S untuk setiap pernyataan."
        del second["options"], second["answer"]
        self.write("items/sel.json", items)
        self.one_error("demo/items/sel.json", "demo.sel.membran.03", "demo.sel.membran.01", "same")

    def test_k_atom_with_p_prerequisite(self):
        syl = self.read("syllabus.json")
        syl["topics"][1]["atoms"][0]["prereqs"] = ["demo.sel.transport_aktif"]  # demo.mol.massa_molar (K)
        self.write("syllabus.json", syl)
        self.one_error("demo/syllabus.json", "demo.mol.massa_molar", "demo.sel.transport_aktif", "never open")

    def test_files_for_unknown_topic(self):
        for sub in ("cards", "items", "review"):
            shutil.copy(self.tmp / "demo" / sub / "mol.json", self.tmp / "demo" / sub / "genetika.json")
            errors = check_subject("demo", self.tmp)
            self.assertEqual(len(errors), 1, errors)
            self.assertIn(f"demo/{sub}/genetika.json", errors[0])
            self.assertIn("genetika", errors[0])
            (self.tmp / "demo" / sub / "genetika.json").unlink()

    def test_review_for_unknown_id(self):
        rev = self.read("review/mol.json")
        rev["reviews"].append({"id": "demo.mol.hilang.01", "verdict": "ok", "problem": "", "model": "x",
                               "date": "2026-12-03"})
        self.write("review/mol.json", rev)
        self.one_error("demo/review/mol.json", "demo.mol.hilang.01")

    def test_exams_are_optional_for_release(self):
        """Progressive release: a class goes live before its practice exams are written."""
        shutil.rmtree(self.tmp / "demo" / "exams")
        self.assertEqual(check_subject("demo", self.tmp), [])
        (self.tmp / "demo" / "exams").mkdir()
        self.assertEqual(check_subject("demo", self.tmp), [])

    def test_edit_after_ok_review_fails(self):
        items = self.read("items/mol.json")
        items["items"][0]["explanation"] += " Diubah."
        self.write("items/mol.json", items, restamp=False)
        self.one_error("demo/review/mol.json", items["items"][0]["id"], "changed since its review")
        self.assertEqual(check_subject("demo", self.tmp, require_reviews=False), [])

    def test_released_needs_a_reviewed_topic(self):
        syl = self.read("syllabus.json")
        syl["released"] = True
        self.write("syllabus.json", syl)
        self.assertEqual(check_subject("demo", self.tmp), [])
        shutil.rmtree(self.tmp / "demo" / "exams")
        for topic in ("sel", "mol"):
            for sub in ("cards", "items", "review"):
                (self.tmp / "demo" / sub / f"{topic}.json").unlink()
        self.one_error("demo/syllabus.json", "released", "no topic")
        syl["released"] = False
        self.write("syllabus.json", syl)
        self.assertEqual(check_subject("demo", self.tmp), [])

    def test_topic_without_material_is_allowed(self):
        """Progressive release: topics not written yet need no cards, items or review."""
        shutil.rmtree(self.tmp / "demo" / "exams")  # they use mol items
        for sub in ("cards", "items", "review"):
            (self.tmp / "demo" / sub / "mol.json").unlink()
        self.assertEqual(check_subject("demo", self.tmp), [])
        self.assertEqual(check_subject("demo", self.tmp, require_reviews=False), [])

    def test_topic_with_material_still_needs_reviews(self):
        shutil.rmtree(self.tmp / "demo" / "exams")
        for sub in ("cards", "items", "review"):
            (self.tmp / "demo" / sub / "mol.json").unlink()
        (self.tmp / "demo" / "review" / "sel.json").unlink()
        self.one_error("demo/review/sel.json", "missing")

    def test_partly_written_topic_still_needs_every_card(self):
        shutil.rmtree(self.tmp / "demo" / "exams")
        for sub in ("items", "review"):
            (self.tmp / "demo" / sub / "mol.json").unlink()
        cards = self.read("cards/mol.json")
        cards["cards"] = cards["cards"][:1]
        self.write("cards/mol.json", cards)
        errors = check_subject("demo", self.tmp, require_reviews=False)
        self.assertTrue(any("demo.mol.konsep_mol has no study card" in e for e in errors), errors)
        self.assertTrue(any("demo.mol.massa_molar: 0 lesson items" in e for e in errors), errors)

    def test_exam_id_not_text(self):
        exam = self.read("exams/k_01.json")
        exam["id"] = ["x"]
        self.write("exams/k_01.json", exam)
        self.one_error("demo/exams/k_01.json", "id")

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
        self.assertIn("atom demo.sel.membran:", errors[0])
        self.assertIn("atom demo.sel.osmosis:", errors[1])

    def test_exam_item_kind_not_in_exam_format(self):
        syl = self.read("syllabus.json")
        syl["exam_format"]["kinds"] = ["bs"]
        del syl["exam_format"]["scoring"]["mc"]
        self.write("syllabus.json", syl)
        # lesson items still have a bs item for every atom; the exams use mc items
        expected = []
        for e in ("k_01", "k_02", "k_03"):
            expected += [f"demo/exams/{e}.json: uses mc questions, but exam_format kinds are bs",
                         f"demo/exams/{e}.json: no scoring rule in exam_format for mc questions"]
        self.assertEqual(check_subject("demo", self.tmp), expected)

    def test_exam_kind_without_scoring_rule(self):
        syl = self.read("syllabus.json")
        del syl["exam_format"]["scoring"]["mc"]
        self.write("syllabus.json", syl)
        self.assertEqual(check_subject("demo", self.tmp),
                         ["demo/syllabus.json: exam_format has no scoring rule for mc questions"]
                         + [f"demo/exams/{e}.json: no scoring rule in exam_format for mc questions"
                            for e in ("k_01", "k_02", "k_03")])

    def test_exam_item_not_exam_only(self):
        exam = self.read("exams/k_01.json")
        exam["items"][0] = "demo.sel.membran.01"
        self.write("exams/k_01.json", exam)
        self.one_error("demo/exams/k_01.json", "demo.sel.membran.01", "exam_only")

    def test_exam_unknown_item(self):
        exam = self.read("exams/k_01.json")
        exam["items"].append("demo.sel.nope.01")
        self.write("exams/k_01.json", exam)
        self.assertEqual(check_subject("demo", self.tmp),
                         ["demo/exams/k_01.json: unknown items demo.sel.nope.01",
                          "demo/exams/k_01.json: has 5 questions, exam_format says 4"])

    def test_bad_json_file_is_an_error_not_a_crash(self):
        (self.tmp / "demo" / "items" / "sel.json").write_text("{not json", encoding="utf-8")
        errors = check_subject("demo", self.tmp)
        # the file's problem, then what follows from losing its items: the three sel atoms have no lesson
        # items and the three exams list sel items that no longer exist (no review noise for the lost items)
        self.assertEqual(len(errors), 7, errors)
        self.assertTrue(errors[0].startswith("demo/items/sel.json: can't read"), errors)
        self.assertEqual(sum("lesson items count" in e for e in errors), 3, errors)
        self.assertEqual(sum("unknown items" in e for e in errors), 3, errors)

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
        self.one_error("demo/items/mol.json", "demo.mol.konsep_mol.01", "template fails")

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
