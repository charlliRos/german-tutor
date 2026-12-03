"""Fritz & Pip celebrations for the OSN classes (app/osn/milestones.py, spec 5.5) and the first-visit welcome page."""
import copy
import io
import random
import unittest
from datetime import date, timedelta
from unittest import mock

from rich.console import Console

from app.osn import milestones, schedule
from app.osn.content import load_subject
from app.ui import QuitSession, console

from tests.test_osn_exam import ALL_RIGHT, ExamCase
from tests.test_osn_lesson import FIXTURES, Answerer, LessonCase
from tests.test_osn_menu import Case as MenuCase

TODAY = date(2026, 12, 3)
MEMBRAN, OSMOSIS, AKTIF = "demo.sel.membran", "demo.sel.osmosis", "demo.sel.transport_aktif"
MASSA, MOL, KONS = "demo.mol.massa_molar", "demo.mol.konsep_mol", "demo.mol.konsentrasi"


class ReachedCase(unittest.TestCase):
    def setUp(self):
        self.subj = load_subject("demo", root=FIXTURES)
        self.osn = {"atoms": {}, "exam_date": None, "days": {}, "exams": []}

    def learn(self, *atom_ids, box=3):
        for a in atom_ids:
            self.osn["atoms"][a] = {"box": box, "due": "2026-12-20"}

    def reached(self, today=TODAY, exam_result=None):
        return milestones.reached(self.subj, self.osn, today, exam_result)


class LessonLineTest(ReachedCase):
    def test_finished_lesson_gives_the_line_once_per_day(self):
        milestones.finish_lesson(self.osn, TODAY)
        first = self.reached()
        self.assertTrue(any(milestones.LESSON_LINE in line for line in first))
        self.assertIn(f"lesson:{TODAY.isoformat()}", self.osn["milestones"])
        milestones.finish_lesson(self.osn, TODAY)  # the lesson started again the same day
        self.assertEqual(self.reached(), [])
        tomorrow = TODAY + timedelta(days=1)
        milestones.finish_lesson(self.osn, tomorrow)
        self.assertTrue(any(milestones.LESSON_LINE in line for line in self.reached(tomorrow)))

    def test_no_lesson_line_without_a_finished_lesson(self):
        self.assertEqual(self.reached(), [])

    def test_old_lesson_keys_are_dropped(self):
        for n in range(5):
            day = TODAY + timedelta(days=n)
            milestones.finish_lesson(self.osn, day)
            self.reached(day)
        self.assertEqual([k for k in self.osn["milestones"] if k.startswith("lesson:")],
                         [f"lesson:{(TODAY + timedelta(days=4)).isoformat()}"])

    def test_lesson_days_kept_bounded_and_sorted(self):
        for n in range(200):
            milestones.finish_lesson(self.osn, TODAY + timedelta(days=n))
        days = self.osn["lesson_days"]
        self.assertEqual(len(days), milestones.KEEP_LESSON_DAYS)
        self.assertEqual(days, sorted(days))
        self.assertEqual(days[-1], (TODAY + timedelta(days=199)).isoformat())


class TopicLineTest(ReachedCase):
    def test_topic_mastered_once(self):
        self.learn(MEMBRAN, OSMOSIS)
        self.assertFalse(any("Sel dan membran" in line for line in self.reached()))
        self.learn(AKTIF)
        lines = self.reached()
        self.assertEqual(sum("Sel dan membran" in line for line in lines), 1)
        self.assertTrue(any("tuntas" in line and "dikuasai" not in line for line in lines))
        self.assertIn("topic:sel", self.osn["milestones"])
        self.assertFalse(any("Sel dan membran" in line for line in self.reached()))
        self.learn(MEMBRAN, box=1)  # dropped back, then learned again: never again
        self.reached()
        self.learn(MEMBRAN)
        self.assertFalse(any("Sel dan membran" in line for line in self.reached()))

    def test_box_2_is_not_learned(self):
        self.learn(MEMBRAN, OSMOSIS, AKTIF, box=2)
        self.assertEqual(self.reached(), [])

    def test_empty_topic_never_mastered(self):
        self.subj.topics["sel"].atoms = []
        self.assertFalse(any("Sel dan membran" in line for line in self.reached()))


class CoverageLineTest(ReachedCase):
    def test_three_of_five_k_atoms_gives_25_and_50_in_one_go(self):
        self.learn(MEMBRAN, MASSA, MOL)  # 3 of the 5 K atoms (transport_aktif is P)
        lines = self.reached()
        self.assertIn("coverage:25", self.osn["milestones"])
        self.assertIn("coverage:50", self.osn["milestones"])
        self.assertNotIn("coverage:75", self.osn["milestones"])
        self.assertTrue(any("25%" in line for line in lines))
        self.assertTrue(any("materi OSN-K-mu untuk Demo sudah" in line for line in lines))  # not "OSN-K OSN Demo"
        self.assertTrue(any("50%" in line for line in lines))
        self.assertEqual(self.reached(), [])

    def test_p_atom_does_not_count(self):
        self.learn(AKTIF)
        self.reached()
        self.assertFalse(any(k.startswith("coverage:") for k in self.osn["milestones"]))

    def test_all_k_atoms_gives_100(self):
        self.learn(MEMBRAN, OSMOSIS, MASSA, MOL, KONS)
        self.reached()
        for t in (25, 50, 75, 100):
            self.assertIn(f"coverage:{t}", self.osn["milestones"])


class StreakLineTest(ReachedCase):
    def finish_days(self, n, end=TODAY):
        for k in range(n):
            milestones.finish_lesson(self.osn, end - timedelta(days=n - 1 - k))

    def test_seven_days_in_a_row(self):
        self.finish_days(6)
        self.assertFalse(any("7 hari" in line for line in self.reached()))
        self.finish_days(7, end=TODAY + timedelta(days=1))
        lines = self.reached(TODAY + timedelta(days=1))
        self.assertTrue(any("7 hari berturut-turut" in line for line in lines))
        self.assertIn("streak:7", self.osn["milestones"])

    def test_gap_breaks_the_streak(self):
        self.finish_days(3, end=TODAY - timedelta(days=5))  # day -4 missed
        self.finish_days(4)
        self.reached()
        self.assertNotIn("streak:7", self.osn["milestones"])

    def test_hundred_days_still_counted_with_bounded_days(self):
        self.finish_days(100)
        self.reached()
        for t in (7, 30, 100):
            self.assertIn(f"streak:{t}", self.osn["milestones"])


class ExamLineTest(ReachedCase):
    def exam(self, score, most=4, best=False):
        self.osn["exams"].append({"id": "k_01", "date": TODAY.isoformat(), "score": score, "max": most})
        return {"id": "k_01", "score": score, "max": most, "per_topic": {}, "personal_best": best}

    def test_first_exam_done_line_without_best(self):
        lines = self.reached(exam_result=self.exam(2.6, best=False))
        self.assertTrue(any("Latihan ujian ke-1 selesai" in line and "2,6 dari 4" in line for line in lines))
        self.assertFalse(any("terbaik" in line for line in lines))
        self.assertIn("exam:1", self.osn["milestones"])

    def test_better_score_gives_personal_best_line(self):
        self.reached(exam_result=self.exam(2))
        lines = self.reached(exam_result=self.exam(3, best=True))
        self.assertTrue(any("ke-2" in line for line in lines))
        self.assertTrue(any("Skor terbaikmu" in line for line in lines))

    def test_no_exam_line_without_result(self):
        self.osn["exams"].append({"id": "k_01", "score": 1, "max": 4})
        self.assertEqual(self.reached(), [])


class CelebratePageTest(unittest.TestCase):
    def test_one_page_with_every_line_and_indonesian_cheer(self):
        out = Console(width=100, record=True, force_terminal=False, file=io.StringIO())
        milestones.celebrate(out, "Budi", ["Pelajaran hari ini selesai!", "25% materi"], 100, rng=random.Random(2))
        text = out.export_text()
        self.assertEqual(text.count("★ ★ ★"), 1)
        self.assertIn("Budi, Fritz & Pip bangga padamu!", text)
        self.assertIn("25% materi", text)
        self.assertTrue(any(a in text and b in text for a, b in milestones.CHEERS))
        self.assertNotIn("proud", text)

    def test_markup_in_topic_titles_is_escaped(self):
        subj = load_subject("demo", root=FIXTURES)
        subj.topics["sel"].title = "Sel [bold]x"
        osn = {"atoms": {a: {"box": 3} for a in subj.topics["sel"].atoms}, "exams": []}
        lines = milestones.reached(subj, osn, TODAY)
        out = Console(width=100, record=True, force_terminal=False, file=io.StringIO())
        milestones.celebrate(out, "Budi", lines, 100)
        self.assertIn("Sel [bold]x", out.export_text())


# ---- wired into the lesson ----------------------------------------------------------------------------------

class LessonCelebrationTest(LessonCase):
    def setUp(self):
        super().setUp()
        self.pages = []
        p = mock.patch("app.osn.milestones.celebrate",
                       lambda console, name, lines, width, rng=None: self.pages.append(list(lines)))
        p.start()
        self.addCleanup(p.stop)

    def osn(self):
        return schedule.state(self.profile, self.subj)

    def test_finished_lesson_celebrates_and_records_the_day(self):
        self.run_lesson(Answerer(), cap=1)
        self.assertFalse(any("Pelajaran hari ini selesai" in line for line in self.pages[0]))  # printed just before
        self.assertEqual(len(self.pages), 1)
        self.assertTrue(any(milestones.LESSON_LINE in line for line in self.pages[0]))
        self.assertEqual(self.osn()["lesson_days"], [TODAY.isoformat()])
        self.assertIn(f"lesson:{TODAY.isoformat()}", self.osn()["milestones"])

    def test_second_run_same_day_no_second_page(self):
        self.run_lesson(Answerer(), cap=1)
        self.run_lesson(Answerer(), cap=1)
        self.assertEqual(len(self.pages), 1)

    def test_quit_mid_lesson_no_celebration_no_lesson_day(self):
        with self.assertRaises(QuitSession):
            self.run_lesson(Answerer(quit_at=2), cap=1)
        self.assertEqual(self.pages, [])
        self.assertNotIn("lesson_days", self.osn())

    def test_preview_shows_but_records_nothing(self):
        before = copy.deepcopy(self.profile.data)
        self.run_lesson(Answerer(), preview=True, cap=1)
        self.assertEqual(len(self.pages), 1)
        self.assertEqual(self.profile.data, before)
        self.assertFalse(self.path.exists())


# ---- wired into the practice exam -----------------------------------------------------------------------------

class ExamCelebrationTest(ExamCase):
    def setUp(self):
        super().setUp()
        self.pages = []
        p = mock.patch("app.osn.milestones.celebrate",
                       lambda console, name, lines, width, rng=None: self.pages.append(list(lines)))
        p.start()
        self.addCleanup(p.stop)

    def test_first_exam_done_then_personal_best(self):
        self.run_exam(["BSBB", "A", "B", "BSBS"])  # not all right
        self.assertEqual(len(self.pages), 1)
        self.assertTrue(any("ke-1" in line for line in self.pages[0]))
        self.assertFalse(any("terbaik" in line for line in self.pages[0]))
        self.run_exam(ALL_RIGHT)
        self.assertTrue(any("ke-2" in line for line in self.pages[1]))
        self.assertTrue(any("Skor terbaikmu" in line for line in self.pages[1]))
        self.reload()
        self.assertIn("exam:2", self.state()["milestones"])

    def test_quit_mid_exam_no_celebration(self):
        with self.assertRaises(QuitSession):
            self.run_exam(["BSBB", "q"])
        self.assertEqual(self.pages, [])

    def test_preview_shows_but_records_nothing(self):
        self.profile.save()
        before = self.path.read_text()
        self.run_exam(ALL_RIGHT, preview=True)
        self.assertEqual(len(self.pages), 1)
        self.assertEqual(self.path.read_text(), before)
        self.assertNotIn("osn", self.profile.data)


# ---- first-visit welcome page ---------------------------------------------------------------------------------

class WelcomeTest(MenuCase):
    def setUp(self):
        super().setUp()
        self.profile.data.pop("osn", None)  # MenuCase marks the kid as welcomed already

    def test_shown_on_first_visit_not_on_second(self):
        first = self.run_menu(["", ""])
        self.assertIn("Selamat datang", first)
        self.assertIn("40", first)
        self.assertIn("menit", first)
        self.assertIn("Mengulang materi", first)
        self.assertNotIn("langan", first)  # "ulangan" means a test at school
        for label in ("Pelajaran hari ini", "Latihan ujian", "Kartu belajar", "Kemajuan saya", "Placement"):
            self.assertIn(label, first)
        self.assertTrue(self.state()["welcomed"])
        second = self.run_menu([""])
        self.assertNotIn("Selamat datang", second)

    def test_q_on_welcome_goes_on_to_the_menu_and_counts_as_seen(self):
        self.run_menu([QuitSession, ""])
        self.assertEqual(len(self.pressed), 2)
        self.assertTrue(self.state()["welcomed"])

    def test_preview_shows_it_but_saves_nothing(self):
        before = copy.deepcopy(self.profile.data)
        out = self.run_menu(["", ""], preview=True)
        self.assertIn("Selamat datang", out)
        self.assertEqual(self.profile.data, before)
        self.assertFalse(self.profile.path.exists())


if __name__ == "__main__":
    unittest.main()
