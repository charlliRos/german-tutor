"""Progressive release (spec 3, user decision 2026-12-03): a class goes live with its first checked topic.

Topics with no material yet are never offered (lesson, placement, progress, cards) and nothing crashes; a topic
with material but without an `ok` review on every card and item is held back from kids outside the teacher
preview (content.for_kids); coverage keeps counting every K atom of the syllabus map."""
import json
import random
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from app.answers import CORRECT
from app.osn import content, lesson, menu, milestones, placement, schedule
from app.osn.ask import Result
from app.osn.content import load_subject
from app.profile import Profile
from app.ui import console

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"
TODAY = date(2026, 12, 3)
MEMBRAN, OSMOSIS, AKTIF = "demo.sel.membran", "demo.sel.osmosis", "demo.sel.transport_aktif"
MASSA, MOL, KONS = "demo.mol.massa_molar", "demo.mol.konsep_mol", "demo.mol.konsentrasi"
MOL_ATOMS = (MASSA, MOL, KONS)


def answer_right(item, subj, rng, feedback=True, faded=0, settings=None, on_result=None):
    result = Result(item.id, True, True, {a: CORRECT for a in item.atoms}, "X")
    if on_result:
        on_result(result)
    return result


class DemoCopy(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        shutil.copytree(FIXTURES / "demo", self.tmp / "demo")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile = Profile(Path(tmp.name) / "anna.json", {"name": "anna"})
        self.profile.data["osn"] = {"demo": {"welcomed": True}}
        self.settings = {"session_minutes": 40}
        p = mock.patch("app.ui.clear", lambda *a, **k: None)
        p.start()
        self.addCleanup(p.stop)

    def path(self, rel):
        return self.tmp / "demo" / rel

    def read(self, rel):
        return json.loads(self.path(rel).read_text(encoding="utf-8"))

    def write(self, rel, data):
        self.path(rel).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def unwrite_mol(self):
        """Topic mol not written yet: no cards, items or review; the exams (they use mol items) go too."""
        for rel in ("cards/mol.json", "items/mol.json", "review/mol.json"):
            self.path(rel).unlink()
        shutil.rmtree(self.path("exams"))

    def fix_in_mol(self):
        rev = self.read("review/mol.json")
        rev["reviews"][0].update(verdict="fix", problem="Contoh salah")
        self.write("review/mol.json", rev)

    def load(self):
        return load_subject("demo", root=self.tmp)

    def ctx(self, subj, preview=False):
        return lesson.OsnContext(self.settings, subj, self.profile, random.Random(1), TODAY, preview)


class HasMaterialTest(DemoCopy):
    def test_written_topic_has_material_unwritten_has_not(self):
        self.unwrite_mol()
        subj = self.load()
        self.assertTrue(content.has_material(subj, "sel"))
        self.assertFalse(content.has_material(subj, "mol"))

    def test_reviewed_topics(self):
        self.assertEqual(content.reviewed_topics(self.load(), self.tmp), {"sel", "mol"})
        self.fix_in_mol()
        self.assertEqual(content.reviewed_topics(self.load(), self.tmp), {"sel"})

    def test_missing_review_entry_is_not_reviewed(self):
        rev = self.read("review/sel.json")
        rev["reviews"] = [r for r in rev["reviews"] if r["id"] != "demo.sel.osmosis.02"]
        self.write("review/sel.json", rev)
        self.assertEqual(content.reviewed_topics(self.load(), self.tmp), {"mol"})

    def test_topic_without_material_is_not_reviewed(self):
        self.unwrite_mol()
        self.assertEqual(content.reviewed_topics(self.load(), self.tmp), {"sel"})


class ReviewHashTest(DemoCopy):
    """A verdict counts only for the content it judged: an edit after an ok review makes it unreviewed."""
    def edit_mol_item(self):
        items = self.read("items/mol.json")
        items["items"][0]["explanation"] = items["items"][0].get("explanation", "") + " Diubah setelah dicek."
        self.write("items/mol.json", items)

    def test_hash_is_short_and_stable(self):
        h = content.content_hash(self.load(), MEMBRAN)
        self.assertEqual(len(h), 12)
        self.assertEqual(h, content.content_hash(self.load(), MEMBRAN))
        self.assertIsNone(content.content_hash(self.load(), "demo.sel.nothing"))

    def test_edit_after_ok_review_holds_topic_back(self):
        self.edit_mol_item()
        self.assertEqual(content.reviewed_topics(self.load(), self.tmp), {"sel"})
        subj = content.for_kids(self.load(), self.tmp, preview=False)
        self.assertFalse(any(i.topic == "mol" for i in subj.items.values()))

    def test_ok_without_hash_is_not_reviewed(self):
        rev = self.read("review/sel.json")
        del rev["reviews"][0]["hash"]
        self.write("review/sel.json", rev)
        self.assertEqual(content.reviewed_topics(self.load(), self.tmp), {"mol"})

    def test_card_edit_counts_too(self):
        cards = self.read("cards/sel.json")
        cards["cards"][0]["body"] += " Tambahan."
        self.write("cards/sel.json", cards)
        self.assertEqual(content.reviewed_topics(self.load(), self.tmp), {"mol"})


class ForKidsTest(DemoCopy):
    def test_unreviewed_topic_held_back_from_kids(self):
        self.fix_in_mol()
        subj = content.for_kids(self.load(), self.tmp, preview=False)
        self.assertFalse(any(i.topic == "mol" for i in subj.items.values()))
        self.assertFalse(any(a in subj.cards for a in MOL_ATOMS))
        self.assertEqual(subj.exams, [])  # every demo exam uses mol items
        self.assertIn(MEMBRAN, subj.cards)
        self.assertTrue(any(i.topic == "sel" for i in subj.items.values()))
        # the syllabus map stays whole: coverage counts every K atom
        self.assertEqual(set(MOL_ATOMS) <= set(subj.atoms), True)
        self.assertIn("mol", subj.topics)

    def test_preview_shows_everything(self):
        self.fix_in_mol()
        subj = content.for_kids(self.load(), self.tmp, preview=True)
        self.assertTrue(any(i.topic == "mol" for i in subj.items.values()))
        self.assertEqual(len(subj.exams), 3)

    def test_all_reviewed_keeps_everything(self):
        whole = self.load()
        subj = content.for_kids(self.load(), self.tmp, preview=False)
        self.assertEqual(set(subj.items), set(whole.items))
        self.assertEqual(len(subj.exams), 3)

    def test_menu_runs_for_kids_view(self):
        self.fix_in_mol()
        seen = []
        with mock.patch("app.osn.content.OSN_DIR", self.tmp), \
                mock.patch("app.osn.menu.welcome", lambda ctx: seen.append(ctx.subject)), \
                mock.patch("app.ui.keys", lambda *a, **k: ""), console.capture():
            menu.run("demo", self.profile, self.settings, False, today=TODAY)
        self.assertFalse(any(i.topic == "mol" for i in seen[0].items.values()))

    def test_menu_preview_shows_unreviewed(self):
        self.fix_in_mol()
        seen = []
        with mock.patch("app.osn.content.OSN_DIR", self.tmp), \
                mock.patch("app.osn.menu.welcome", lambda ctx: seen.append(ctx.subject)), \
                mock.patch("app.ui.keys", lambda *a, **k: ""), console.capture():
            menu.run("demo", self.profile, self.settings, True, today=TODAY)
        self.assertTrue(any(i.topic == "mol" for i in seen[0].items.values()))

    def test_lesson_never_teaches_held_back_topic(self):
        self.fix_in_mol()
        subj = content.for_kids(self.load(), self.tmp, preview=False)
        calls = []

        def answerer(item, *a, **k):
            calls.append(item.id)
            return answer_right(item, *a, **k)
        with mock.patch("app.osn.ask.ask_item", answerer), mock.patch("app.ui.keys", lambda *a, **k: ""), \
                mock.patch("app.osn.lesson.telemetry.log_event", lambda *a, **k: None), console.capture():
            lesson.run_lesson(self.ctx(subj))
        self.assertTrue(calls)
        self.assertFalse(any(c.startswith("demo.mol.") for c in calls))
        atoms = schedule.state(self.profile, subj)["atoms"]
        self.assertFalse(any(a in atoms for a in MOL_ATOMS))


class NoMaterialTest(DemoCopy):
    def setUp(self):
        super().setUp()
        self.unwrite_mol()
        self.subj = self.load()

    def test_open_atoms_skip_topics_without_material(self):
        self.assertEqual(schedule.open_atoms(self.subj, {}), [MEMBRAN])

    def test_unwritten_k_atoms_do_not_block_p_atoms(self):
        atoms = {MEMBRAN: {"box": 2, "due": "2026-12-10"}, OSMOSIS: {"box": 2, "due": "2026-12-10"}}
        self.assertEqual(schedule.open_atoms(self.subj, atoms), [AKTIF])

    def test_lesson_runs_and_introduces_only_written_atoms(self):
        calls = []

        def answerer(item, *a, **k):
            calls.append(item.id)
            return answer_right(item, *a, **k)
        with mock.patch("app.osn.ask.ask_item", answerer), mock.patch("app.ui.keys", lambda *a, **k: ""), \
                mock.patch("app.osn.lesson.telemetry.log_event", lambda *a, **k: None), console.capture():
            lesson.run_lesson(self.ctx(self.subj))
        day = schedule.state(self.profile, self.subj)["days"][TODAY.isoformat()]
        self.assertTrue(day["new"])
        self.assertFalse(set(day["new"]) & set(MOL_ATOMS))
        self.assertFalse(any(c.startswith("demo.mol.") for c in calls))

    def test_placement_only_written_topics(self):
        calls = []

        def answerer(item, *a, **k):
            calls.append(item.id)
            return answer_right(item, *a, **k)
        with mock.patch("app.osn.ask.ask_item", answerer), mock.patch("app.ui.keys", lambda *a, **k: ""), \
                console.capture() as out:
            placement.run(self.ctx(self.subj))
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(c.startswith("demo.sel.") for c in calls))
        self.assertIn("1 topik", out.get())

    def test_placement_with_nothing_to_check_says_so(self):
        rev = self.read("review/sel.json")
        rev["reviews"][0].update(verdict="fix", problem="Salah")
        self.write("review/sel.json", rev)
        subj = content.for_kids(self.load(), self.tmp, preview=False)
        with mock.patch("app.osn.ask.ask_item", answer_right), mock.patch("app.ui.keys", lambda *a, **k: ""), \
                console.capture() as out:
            self.assertEqual(placement.run(self.ctx(subj)), [])
        self.assertIn("Belum ada topik yang bisa dicek sekarang", out.get())
        self.assertNotIn("selesai untuk semua topik", out.get())

    def test_progress_lists_only_written_topics(self):
        with mock.patch("app.ui.keys", lambda *a, **k: ""), console.capture() as out:
            menu.show_progress(self.ctx(self.subj))
        text = out.get()
        self.assertIn("Sel dan membran", text)
        self.assertNotIn("Konsep mol", text)
        self.assertIn("segera", text)  # more topics are coming

    def test_cards_list_only_written_topics(self):
        pressed = []

        def keys(options, *a, **k):
            pressed.append(dict(options))
            return ""
        with mock.patch("app.ui.keys", keys), console.capture() as out:
            menu.browse_cards(self.ctx(self.subj))
        self.assertNotIn("Konsep mol", out.get())
        self.assertEqual(set(pressed[0]), {"1", ""})

    def test_coverage_counts_every_k_atom_of_the_map(self):
        osn = {"atoms": {MEMBRAN: {"box": 3}, OSMOSIS: {"box": 3}}, "exam_date": None, "days": {}, "exams": []}
        lines = milestones.reached(self.subj, osn, TODAY)
        text = " ".join(lines)
        self.assertIn("25%", text)  # 2 of 5 K atoms: the unwritten mol atoms still count
        self.assertNotIn("50%", text)
        self.assertNotIn("Semua materi", text)

    def test_exam_menu_without_exams_says_none_yet(self):
        from app.osn import exam
        with mock.patch("app.ui.keys", lambda *a, **k: ""), console.capture() as out:
            self.assertIsNone(exam.choose_exam(self.ctx(self.subj)))
        self.assertIn("Belum ada latihan ujian", out.get())


if __name__ == "__main__":
    unittest.main()
