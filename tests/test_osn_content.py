"""OSN content model and loader (app/osn/content.py) on the hand-written demo subject."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from app.osn import content
from app.osn.content import is_released, load_subject

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"


class OsnTempDir(unittest.TestCase):
    """A writable copy of the fixtures, so tests can break files without touching the shared demo."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        shutil.copytree(FIXTURES / "demo", self.tmp / "demo")

    def read(self, rel):
        return json.loads((self.tmp / "demo" / rel).read_text(encoding="utf-8"))

    def write(self, rel, data):
        path = self.tmp / "demo" / rel
        if isinstance(data, str):
            path.write_text(data, encoding="utf-8")
        else:
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class LoadDemoTest(unittest.TestCase):
    def setUp(self):
        self.subj = load_subject("demo", root=FIXTURES)

    def test_loads_demo(self):
        s = self.subj
        self.assertEqual(s.problems, [])
        self.assertEqual(s.name, "demo")
        self.assertFalse(s.released)
        self.assertEqual(list(s.topics), ["sel", "mol"])
        self.assertEqual(len(s.atoms), 6)
        self.assertEqual(len(s.cards), 6)
        self.assertEqual(set(s.cards), set(s.atoms))
        self.assertEqual(len(s.items), 15)
        self.assertEqual([e["id"] for e in s.exams], ["k_01", "k_02", "k_03"])
        self.assertEqual(len(s.exams[0]["items"]), 4)
        self.assertEqual(sum(a.level == "P" for a in s.atoms.values()), 1)
        self.assertEqual({i.kind for i in s.items.values()}, {"bs", "mc", "calc"})
        self.assertEqual(sum(i.exam_only for i in s.items.values()), 4)

    def test_syllabus_order_kept(self):
        self.assertEqual(self.subj.topics["sel"].atoms,
                         ["demo.sel.membran", "demo.sel.osmosis", "demo.sel.transport_aktif"])
        self.assertEqual(list(self.subj.atoms)[:3], self.subj.topics["sel"].atoms)
        osmosis = self.subj.atoms["demo.sel.osmosis"]
        self.assertEqual(osmosis.topic, "sel")
        self.assertEqual(osmosis.prereqs, ["demo.sel.membran"])

    def test_answers_per_kind(self):
        items = self.subj.items
        bs = items["demo.sel.membran.01"]
        self.assertEqual(bs.answer, "".join("B" if s.truth else "S" for s in bs.statements))
        self.assertEqual(len(bs.statements), 4)
        mc = items["demo.sel.osmosis.01"]
        self.assertIn(mc.answer, "ABCDE"[:len(mc.options)])
        calc = items["demo.mol.konsep_mol.01"]
        self.assertIsNone(calc.answer)
        self.assertEqual(calc.template["unit"], "mol")
        self.assertEqual(calc.topic, "mol")

    def test_exam_format_scoring_loaded(self):
        fmt = self.subj.exam_format
        self.assertEqual(fmt.questions, 4)
        self.assertEqual(fmt.kinds, ["bs", "mc"])
        self.assertEqual(fmt.scoring["bs"]["3"], 0.6)
        self.assertEqual(fmt.scoring["mc"], {"right": 1, "wrong": 0, "blank": 0})
        self.assertTrue(fmt.source)


class BrokenContentTest(OsnTempDir):
    def test_bad_item_skipped_with_problem(self):
        data = self.read("items/sel.json")
        del data["items"][0]["explanation"]
        bad_id = data["items"][0]["id"]
        self.write("items/sel.json", data)
        subj = load_subject("demo", root=self.tmp)
        self.assertNotIn(bad_id, subj.items)
        self.assertEqual(len(subj.items), 14)
        self.assertEqual(len(subj.problems), 1)
        self.assertIn(bad_id, subj.problems[0])

    def test_wrong_types_never_raise(self):
        data = self.read("items/sel.json")
        data["items"][1]["statements"] = "BSSB"              # mc item: ignored field, still fine
        data["items"][0]["statements"][0]["truth"] = "true"  # not a bool → bad item
        data["items"].append(["not", "a", "dict"])
        self.write("items/sel.json", data)
        self.write("cards/mol.json", "{not json")
        syl = self.read("syllabus.json")
        syl["topics"][0]["atoms"][1]["prereqs"] = "demo.sel.membran"
        syl["topics"][1]["atoms"][0]["weight"] = "3"
        self.write("syllabus.json", syl)
        subj = load_subject("demo", root=self.tmp)
        self.assertNotIn("demo.sel.membran.01", subj.items)
        self.assertTrue(any("cards/mol.json" in p for p in subj.problems))
        self.assertNotIn("demo.sel.osmosis", subj.atoms)       # prereqs not a list
        self.assertNotIn("demo.mol.massa_molar", subj.atoms)   # weight not a number
        self.assertEqual(len(subj.atoms), 4)
        self.assertGreaterEqual(len(subj.problems), 5)

    def test_unknown_atom_and_bad_answer_letter_skipped(self):
        data = self.read("items/mol.json")
        data["items"][0]["atoms"] = ["demo.mol.nope"]
        mc = next(i for i in data["items"] if i["kind"] == "mc")
        mc["answer"] = "Z"
        self.write("items/mol.json", data)
        subj = load_subject("demo", root=self.tmp)
        self.assertNotIn(data["items"][0]["id"], subj.items)
        self.assertNotIn(mc["id"], subj.items)
        self.assertEqual(len(subj.problems), 2)

    def test_missing_subject_is_empty_unreleased(self):
        subj = load_subject("nothing", root=self.tmp)
        self.assertFalse(subj.released)
        self.assertEqual((subj.topics, subj.atoms, subj.cards, subj.items, subj.exams), ({}, {}, {}, {}, []))
        self.assertEqual(subj.exam_format.questions, 0)
        self.assertFalse(is_released("nothing", root=self.tmp))

    def test_corrupt_syllabus_loads_empty(self):
        self.write("syllabus.json", "[1, 2")
        subj = load_subject("demo", root=self.tmp)
        self.assertEqual(subj.items, {})
        self.assertFalse(subj.released)
        self.assertEqual(len(subj.problems), 1)


    def test_deeply_nested_json_never_raises(self):
        deep = "[" * 100000 + "]" * 100000
        self.write("items/sel.json", deep)
        subj = load_subject("demo", root=self.tmp)
        self.assertTrue(any("items/sel.json" in p for p in subj.problems))
        self.assertEqual(len(subj.items), 7)  # mol's items still load
        self.write("syllabus.json", deep)
        self.assertFalse(is_released("demo", root=self.tmp))
        self.assertEqual(load_subject("demo", root=self.tmp).atoms, {})


class IsReleasedTest(OsnTempDir):
    def test_is_released_corrupt_file_false(self):
        for bad in ("{oops", "[]", '"released"', "", '{"released": "yes"}'):
            self.write("syllabus.json", bad)
            self.assertFalse(is_released("demo", root=self.tmp), bad)

    def test_is_released_reads_flag(self):
        self.assertFalse(is_released("demo", root=self.tmp))
        syl = self.read("syllabus.json")
        syl["released"] = True
        self.write("syllabus.json", syl)
        self.assertTrue(is_released("demo", root=self.tmp))

    def test_default_root_is_content_osn(self):
        from app import config
        self.assertEqual(config.OSN_DIR, config.CONTENT_DIR / "osn")
        self.assertEqual(content.is_released.__defaults__[0], config.OSN_DIR)


if __name__ == "__main__":
    unittest.main()
