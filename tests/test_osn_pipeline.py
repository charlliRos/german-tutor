"""The OSN content pipeline helper (tools/osn_pipeline.py) on temp copies of the demo subject. Never touches
content/ or content/item_versions.json."""
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import osn_pipeline  # noqa: E402
from osn_pipeline import PipelineError  # noqa: E402

from app import versions  # noqa: E402
from app.osn.content import load_subject  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"
DAY1, DAY2 = date(2026, 12, 3), date(2026, 12, 4)
MASSA, MOL, KONS = "demo.mol.massa_molar", "demo.mol.konsep_mol", "demo.mol.konsentrasi"


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "osn"
        shutil.copytree(FIXTURES / "demo", self.root / "demo")
        self.versions = self.tmp / "item_versions.json"
        self.mol_cards = self.read("cards/mol.json")
        self.mol_items = self.read("items/mol.json")

    def path(self, rel):
        return self.root / "demo" / rel

    def read(self, rel):
        return json.loads(self.path(rel).read_text(encoding="utf-8"))

    def write(self, rel, data):
        self.path(rel).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def unwrite_mol(self):
        for rel in ("cards/mol.json", "items/mol.json", "review/mol.json"):
            self.path(rel).unlink()
        shutil.rmtree(self.path("exams"))

    def merge(self, data, today=DAY1, topic="mol"):
        return osn_pipeline.merge("demo", topic, data, root=self.root, versions_path=self.versions, today=today)

    def cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = osn_pipeline.main(list(argv), root=self.root, versions_path=self.versions)
        return code, out.getvalue()


class TodoTest(Case):
    def test_finished_demo_has_nothing_to_do(self):
        self.assertEqual(osn_pipeline.todo("demo", self.root), [])

    def test_empty_exam_kinds_asks_for_no_exam_kind_item(self):
        syl = self.read("syllabus.json")
        syl["exam_format"]["kinds"] = []
        self.write("syllabus.json", syl)
        self.assertEqual(osn_pipeline.todo("demo", self.root), [])
        self.assertNotIn("exam kind", "\n".join(osn_pipeline.status(["demo"], self.root)))

    def test_unwritten_topic_lists_its_atoms(self):
        self.unwrite_mol()
        todo = osn_pipeline.todo("demo", self.root)
        self.assertEqual([t["topic"] for t in todo], ["mol"])
        self.assertEqual([a["id"] for a in todo[0]["write"]], [MASSA, MOL, KONS])
        self.assertEqual(todo[0]["write"][0]["level"], "K")
        self.assertTrue(any("no study card" in m for m in todo[0]["write"][0]["missing"]))

    def test_unreviewed_and_fix_listed(self):
        rev = self.read("review/sel.json")
        rev["reviews"] = [r for r in rev["reviews"] if r["id"] != "demo.sel.osmosis.02"]
        rev["reviews"][0].update(verdict="fix", problem="Salah")
        self.write("review/sel.json", rev)
        todo = osn_pipeline.todo("demo", self.root)
        self.assertEqual([t["topic"] for t in todo], ["sel"])
        self.assertEqual(todo[0]["write"], [])
        self.assertEqual(todo[0]["unreviewed"], ["demo.sel.osmosis.02"])
        self.assertEqual(todo[0]["fix"], [{"id": "demo.sel.membran", "problem": "Salah"}])

    def test_cli_prints_json(self):
        self.unwrite_mol()
        code, out = self.cli("todo", "demo")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)[0]["topic"], "mol")


class MergeTest(Case):
    def setUp(self):
        super().setUp()
        self.unwrite_mol()

    def test_merge_writes_topic_and_records_versions(self):
        self.merge({"cards": self.mol_cards["cards"], "items": self.mol_items["items"]})
        subj = load_subject("demo", root=self.root)
        self.assertEqual(subj.problems, [])
        self.assertEqual({a for a in (MASSA, MOL, KONS)} <= set(subj.cards), True)
        self.assertEqual(len([i for i in subj.items.values() if i.topic == "mol"]), 7)
        recorded = versions.load_versions(self.versions)
        self.assertLessEqual({i["id"] for i in self.mol_items["items"]}, set(recorded))
        self.assertTrue(all(i.startswith("demo.") for i in recorded))  # only this subject's questions
        self.assertEqual(recorded["demo.mol.konsep_mol.01"]["v"], 1)
        self.assertEqual(recorded["demo.mol.konsep_mol.01"]["kind"], "osn")

    def test_merge_in_batches_upserts(self):
        """Writers deliver 5-8 atoms at a time: a later batch adds to the topic, never replaces it."""
        cards, items = self.mol_cards["cards"], self.mol_items["items"]
        self.merge({"cards": cards[:1], "items": items[:3]})
        self.merge({"cards": cards[1:], "items": items[3:]})
        self.assertEqual(len(self.read("cards/mol.json")["cards"]), 3)
        self.assertEqual([i["id"] for i in self.read("items/mol.json")["items"]], [i["id"] for i in items])

    def test_merge_twice_changes_nothing(self):
        data = {"cards": self.mol_cards["cards"], "items": self.mol_items["items"]}
        self.merge(data)
        files = {rel: self.path(rel).read_bytes() for rel in ("cards/mol.json", "items/mol.json")}
        before = self.versions.read_bytes()
        summary = self.merge(data, today=DAY2)
        self.assertEqual(summary["cards"], [])
        self.assertEqual(summary["items"], [])
        self.assertEqual(summary["versions"], [])
        for rel, raw in files.items():
            self.assertEqual(self.path(rel).read_bytes(), raw)
        self.assertEqual(self.versions.read_bytes(), before)

    def test_changed_item_bumps_version_and_drops_its_review(self):
        self.merge({"cards": self.mol_cards["cards"], "items": self.mol_items["items"]})
        self.write("review/mol.json", {"reviews": [
            {"id": "demo.mol.massa_molar.01", "verdict": "ok", "problem": "", "model": "m", "date": "2026-12-03"},
            {"id": MASSA, "verdict": "ok", "problem": "", "model": "m", "date": "2026-12-03"}]})
        item = dict(next(i for i in self.mol_items["items"] if i["id"] == "demo.mol.massa_molar.01"))
        item["explanation"] = "Penjelasan yang lebih jelas."
        summary = self.merge({"items": [item]}, today=DAY2)
        self.assertEqual(summary["versions"], [("demo.mol.massa_molar.01", "presentation")])
        entry = versions.load_versions(self.versions)["demo.mol.massa_molar.01"]
        self.assertEqual(entry["v"], 2)
        ids = [r["id"] for r in self.read("review/mol.json")["reviews"]]
        self.assertEqual(ids, [MASSA])  # the rewritten item needs a fresh check; the card keeps its ok

    def test_changed_answer_is_answer_tier(self):
        self.merge({"items": self.mol_items["items"]})
        item = json.loads(json.dumps(next(i for i in self.mol_items["items"] if i["id"] == "demo.mol.konsep_mol.01")))
        item["template"]["answer"] = "m / 41"
        summary = self.merge({"items": [item]}, today=DAY2)
        self.assertEqual(summary["versions"], [("demo.mol.konsep_mol.01", "answer")])

    def test_item_of_another_topic_refused_nothing_written(self):
        sel_item = self.read("items/sel.json")["items"][0]
        with self.assertRaises(PipelineError) as err:
            self.merge({"items": self.mol_items["items"][:2] + [sel_item]})
        self.assertIn(sel_item["id"], str(err.exception))
        self.assertFalse(self.path("items/mol.json").exists())
        self.assertFalse(self.versions.exists())

    def test_card_for_unknown_atom_refused(self):
        with self.assertRaises(PipelineError):
            self.merge({"cards": [{"atom": "demo.mol.nope", "title": "x", "body": "y"}]})

    def test_id_not_named_after_primary_atom_refused(self):
        item = dict(self.mol_items["items"][0], id="demo.mol.konsentrasi.09")  # atoms[0] is konsep_mol
        with self.assertRaises(PipelineError):
            self.merge({"items": [item]})

    def test_unknown_topic_refused(self):
        with self.assertRaises(PipelineError):
            self.merge({"items": []}, topic="genetika")

    def test_versions_of_other_items_untouched(self):
        self.versions.write_text('{\n"a-0001": {"kind": "word", "v": 1}\n}\n', encoding="utf-8")
        self.merge({"items": self.mol_items["items"]})
        recorded = versions.load_versions(self.versions)
        self.assertEqual(recorded["a-0001"], {"kind": "word", "v": 1})
        self.assertNotIn("retired", recorded["a-0001"])

    def test_cli_merge(self):
        src = self.tmp / "batch.json"
        src.write_text(json.dumps({"cards": self.mol_cards["cards"], "items": self.mol_items["items"]}),
                       encoding="utf-8")
        code, out = self.cli("merge", "demo", "mol", str(src))
        self.assertEqual(code, 0, out)
        self.assertIn("3 cards", out)
        self.assertIn("7 items", out)
        bad = self.tmp / "bad.json"
        bad.write_text("{nope", encoding="utf-8")
        code, out = self.cli("merge", "demo", "mol", str(bad))
        self.assertEqual(code, 1)


class MergeExamTest(Case):
    def test_exam_items_go_to_their_topics_and_exam_file_written(self):
        sel = [i for i in self.read("items/sel.json")["items"] if i["exam_only"]]
        mol = [i for i in self.mol_items["items"] if i["exam_only"]]
        for rel in ("exams/k_01.json", "exams/k_02.json", "exams/k_03.json"):
            self.path(rel).unlink()
        self.write("items/sel.json", {"items": [i for i in self.read("items/sel.json")["items"]
                                                if not i["exam_only"]]})
        self.write("items/mol.json", {"items": [i for i in self.mol_items["items"] if not i["exam_only"]]})
        osn_pipeline.merge_exam("demo", {"id": "k_01", "title": "Latihan OSN-K Demo 1", "items": sel + mol},
                                root=self.root, versions_path=self.versions, today=DAY1)
        exam = self.read("exams/k_01.json")
        self.assertEqual(exam["items"], [i["id"] for i in sel + mol])
        subj = load_subject("demo", root=self.root)
        self.assertEqual(subj.problems, [])
        self.assertTrue(subj.items["demo.mol.massa_molar.02"].exam_only)
        self.assertEqual(subj.items["demo.mol.massa_molar.02"].topic, "mol")

    def test_lesson_item_in_exam_refused(self):
        lesson_item = self.read("items/sel.json")["items"][0]
        with self.assertRaises(PipelineError):
            osn_pipeline.merge_exam("demo", {"id": "k_04", "title": "x", "items": [lesson_item]},
                                    root=self.root, versions_path=self.versions, today=DAY1)


class ReviewTest(Case):
    def review(self, data, topic="mol", model="checker-a", today=DAY2):
        return osn_pipeline.review("demo", topic, data, root=self.root, model=model, today=today)

    def entries(self, topic="mol"):
        return {r["id"]: r for r in self.read(f"review/{topic}.json")["reviews"]}

    def test_verdict_replaces_earlier_entry(self):
        self.review([{"id": MASSA, "verdict": "fix", "problem": "Contoh Mr salah"}])
        e = self.entries()
        self.assertEqual(e[MASSA]["verdict"], "fix")
        self.assertEqual(e[MASSA]["model"], "checker-a")
        self.assertEqual(e[MASSA]["date"], "2026-12-04")
        self.assertEqual(sum(1 for r in self.read("review/mol.json")["reviews"] if r["id"] == MASSA), 1)
        self.assertEqual(osn_pipeline.todo("demo", self.root)[0]["fix"],
                         [{"id": MASSA, "problem": "Contoh Mr salah"}])
        self.review({"reviews": [{"id": MASSA, "verdict": "ok", "problem": ""}]})
        self.assertEqual(self.entries()[MASSA]["verdict"], "ok")
        self.assertEqual(osn_pipeline.todo("demo", self.root), [])

    def test_verdict_records_content_hash_and_edit_makes_it_unreviewed(self):
        self.review([{"id": MASSA, "verdict": "ok", "problem": ""}])
        subj = osn_pipeline.load_subject("demo", self.root)
        self.assertEqual(self.entries()[MASSA]["hash"], osn_pipeline.content_hash(subj, MASSA))
        cards = self.read("cards/mol.json")
        cards["cards"][0]["body"] += " Diubah."
        self.write("cards/mol.json", cards)
        todo = osn_pipeline.todo("demo", self.root)
        self.assertEqual(todo[0]["unreviewed"], [MASSA])
        self.assertIn("1 not reviewed or changed since", "\n".join(osn_pipeline.status(["demo"], self.root)))

    def test_unknown_id_refused_nothing_written(self):
        before = self.path("review/mol.json").read_bytes()
        with self.assertRaises(PipelineError):
            self.review([{"id": MASSA, "verdict": "ok", "problem": ""},
                         {"id": "demo.sel.membran.01", "verdict": "ok", "problem": ""}])
        self.assertEqual(self.path("review/mol.json").read_bytes(), before)

    def test_fix_needs_a_problem(self):
        with self.assertRaises(PipelineError):
            self.review([{"id": MASSA, "verdict": "fix", "problem": ""}])

    def test_bad_verdict_refused(self):
        with self.assertRaises(PipelineError):
            self.review([{"id": MASSA, "verdict": "maybe", "problem": ""}])

    def test_first_review_creates_file(self):
        self.path("review/mol.json").unlink()
        self.review([{"id": MASSA, "verdict": "ok", "problem": ""}])
        self.assertEqual(list(self.entries()), [MASSA])

    def test_cli_review(self):
        src = self.tmp / "verdicts.json"
        src.write_text(json.dumps([{"id": MASSA, "verdict": "fix", "problem": "x"}]), encoding="utf-8")
        code, out = self.cli("review", "demo", "mol", str(src), "--model", "haiku")
        self.assertEqual(code, 0, out)
        self.assertIn("1 fix", out)
        self.assertEqual(self.entries()[MASSA]["model"], "haiku")


class EvalTest(Case):
    TEMPLATE = {"vars": {"m": [2, 20, 1]}, "answer": "m / 40",
                "steps": [{"text": "n = {m} / 40", "expr": "m / 40"}], "unit": "mol"}

    def test_given_values(self):
        out = osn_pipeline.eval_template(self.TEMPLATE, given={"m": 10})
        self.assertEqual(out["values"], {"m": 10})
        self.assertAlmostEqual(out["answer"], 0.25)
        self.assertEqual(out["answer_id"], "0,25")
        self.assertEqual(out["steps"][0]["text"], "n = 10,0 / 40")
        self.assertEqual(out["unit"], "mol")

    def test_seeded_draw_is_repeatable(self):
        a = osn_pipeline.eval_template(self.TEMPLATE, seed=5)
        b = osn_pipeline.eval_template(self.TEMPLATE, seed=5)
        self.assertEqual(a, b)
        self.assertTrue(2 <= a["values"]["m"] <= 20)

    def test_whole_item_fills_stem(self):
        item = {"stem": "Berapa mol dalam {m} g NaOH?", "template": self.TEMPLATE}
        out = osn_pipeline.eval_template(item, given={"m": 4})
        self.assertEqual(out["stem"], "Berapa mol dalam 4,0 g NaOH?")

    def test_cli(self):
        code, out = self.cli("eval", json.dumps(self.TEMPLATE), "--set", "m=8")
        self.assertEqual(code, 0, out)
        self.assertAlmostEqual(json.loads(out)["answer"], 0.2)
        code, out = self.cli("eval", json.dumps({"vars": {}, "answer": "1 / 0"}))
        self.assertEqual(code, 1)
        self.assertIn("1 / 0", out)


class StatusTest(Case):
    def test_finished_demo(self):
        lines = osn_pipeline.status(["demo"], self.root)
        text = "\n".join(lines)
        self.assertIn("released: no", text)
        self.assertIn("topics with material 2/2", text)
        self.assertIn("topics all ok 2/2", text)
        self.assertIn("6/6 atoms", text)
        self.assertIn("practice exams 3", text)
        self.assertIn("0 fix", text)

    def test_one_topic_written(self):
        self.unwrite_mol()
        text = "\n".join(osn_pipeline.status(["demo"], self.root))
        self.assertIn("topics with material 1/2", text)
        self.assertIn("topics all ok 1/2", text)
        self.assertIn("3/6 atoms", text)
        self.assertIn("practice exams 0", text)

    def test_missing_subject(self):
        text = "\n".join(osn_pipeline.status(["kimia"], self.root))
        self.assertIn("kimia", text)
        self.assertIn("no syllabus", text)

    def test_cli(self):
        code, out = self.cli("status", "demo")
        self.assertEqual(code, 0)
        self.assertIn("demo", out)


class VersionsTest(unittest.TestCase):
    def test_osn_items_fingerprinted(self):
        items = versions.osn_items(FIXTURES)
        self.assertEqual(items["demo.sel.membran.01"]["kind"], "osn")
        self.assertEqual(set(items["demo.sel.membran.01"]), {"kind", "answer", "wording", "presentation"})

    def test_current_items_reads_osn_next_to_vocab(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for sub in ("vocab", "books", "verbs"):
            (tmp / sub).mkdir()
        shutil.copytree(FIXTURES / "demo", tmp / "osn" / "demo")
        items = versions.current_items(tmp / "vocab", tmp / "books", tmp / "verbs", tmp / "exams")
        self.assertIn("demo.sel.membran.01", items)


class PromptsTest(unittest.TestCase):
    DIR = Path(__file__).resolve().parent.parent / "tools" / "osn_prompts"

    def text(self, name):
        return (self.DIR / name).read_text(encoding="utf-8")

    def test_all_prompts_exist(self):
        for name in ("map.md", "map_check.md", "write.md", "check.md", "exam.md"):
            self.assertTrue(self.text(name).strip(), name)

    def test_checker_is_blind_first_and_recomputes(self):
        text = self.text("check.md")
        self.assertIn("osn_pipeline.py eval", text)
        self.assertIn('"verdict"', text)
        self.assertIn("without", text.lower())

    def test_map_lists_k_atoms_first(self):
        text = self.text("map.md")
        self.assertIn("K atoms first", text)


if __name__ == "__main__":
    unittest.main()
