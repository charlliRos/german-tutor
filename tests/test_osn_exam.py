"""OSN practice exam (app/osn/exam.py): timed, no feedback until the end, scoring from exam_format.scoring,
results stored, misses scheduled, break and continue, review list."""
import json
import random
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from app import attempts
from app.answers import CORRECT, WRONG
from app.osn import exam, lesson, schedule
from app.osn.content import load_subject
from app.profile import Profile
from app.ui import QuitSession, console

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"
TODAY = date(2026, 12, 3)
MEMBRAN, OSMOSIS = "demo.sel.membran", "demo.sel.osmosis"
MASSA, MOL, KONS = "demo.mol.massa_molar", "demo.mol.konsep_mol", "demo.mol.konsentrasi"

# k_01: membran.02 (bs BSBS, sel), osmosis.03 (mc C, sel), massa_molar.02 (mc B, mol), konsep_mol.02 (bs BSBS, mol)
ALL_RIGHT = ["BSBS", "C", "B", "BSBS"]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class ExamCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "anna.json"
        self.profile = Profile(self.path, {"name": "anna"})
        self.profile.save()
        self.subj = load_subject("demo", root=FIXTURES)
        self.exam = self.subj.exams[0]
        self.clock = Clock()
        self.events = []
        self.keys_shown = []
        self.key_queue = []
        patcher = mock.patch("app.osn.exam.telemetry.log_event",
                             lambda profile, type_, **f: self.events.append((type_, f)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def keys(self, options, hint=None, **_):
        self.keys_shown.append(dict(options))
        if self.key_queue and self.key_queue[0] in options:
            return self.key_queue.pop(0)
        if self.key_queue and self.key_queue[0] == "q":
            self.key_queue.pop(0)
            raise QuitSession
        return ""

    def run_exam(self, answers, step=60.0, keys=(), preview=False, exam_=None):
        """Answers typed in order; each one takes `step` seconds on the fake clock ("q" quits)."""
        answers = list(answers)
        self.key_queue = list(keys)

        def fake_ask(*a, **k):
            value = answers.pop(0)
            self.clock.now += step
            if value == "q":
                raise QuitSession
            if isinstance(value, type) and issubclass(value, BaseException):
                raise value
            return value
        ctx = lesson.OsnContext({}, self.subj, self.profile, random.Random(1), TODAY, preview)
        try:
            with mock.patch("app.ui.ask", fake_ask), mock.patch("app.ui.keys", self.keys), console.capture() as cap:
                return exam.run_exam(ctx, exam_ or self.exam, clock=self.clock)
        finally:
            self.out = cap.get()

    def state(self):
        return schedule.state(self.profile, self.subj)

    def reload(self):
        self.profile = Profile(self.path, json.loads(self.path.read_text()))


class NoFeedbackTest(ExamCase):
    def test_no_feedback_or_confidence_during_the_exam(self):
        self.run_exam(["BSBB", "A", "?", "BSBS"])
        during = self.out.split("Skor:")[0]  # everything before the score line
        for word in ("Benar", "Salah", "Tidak dijawab", "Yang benar", "Kenapa salah"):
            self.assertNotIn(word, during)
        self.assertFalse(any("1" in o and "2" in o and "yakin" in o.values() for o in self.keys_shown))

    def test_timer_in_each_question_header_counts_down(self):
        self.run_exam(ALL_RIGHT, step=90)
        self.assertIn("Soal 1 dari 4", self.out)
        self.assertIn("sisa 20:00", self.out)
        self.assertIn("sisa 18:30", self.out)
        self.assertIn("sisa 17:00", self.out)


class ScoringTest(ExamCase):
    def test_bs_three_of_four_gives_point_six(self):
        result = self.run_exam(["BSBB", "C", "B", "BSBS"])
        self.assertAlmostEqual(result["score"], 3.6)
        self.assertEqual(result["max"], 4)
        self.assertIn("3,6 dari 4", " ".join(self.out.split()))
        self.assertEqual(result["per_topic"]["sel"], {"score": 1.6, "max": 2})
        self.assertEqual(result["per_topic"]["mol"], {"score": 2, "max": 2})

    def test_scoring_comes_from_exam_format(self):
        self.subj.exam_format.scoring = {"bs": {"4": 4, "3": 3, "2": 2, "1": 1, "0": 0},
                                         "mc": {"right": 4, "wrong": -1, "blank": 0}}
        result = self.run_exam(["BSBB", "A", "?", "BSBS"])
        self.assertEqual(result["score"], 3 + (-1) + 0 + 4)
        self.assertEqual(result["max"], 16)

    def test_mc_dont_know_is_blank(self):
        self.subj.exam_format.scoring["mc"] = {"right": 1, "wrong": -0.25, "blank": 0}
        result = self.run_exam(["BSBS", "?", "A", "BSBS"])
        self.assertAlmostEqual(result["score"], 1 + 0 - 0.25 + 1)  # "?" blank (0), a wrong letter -0,25


class TimeTest(ExamCase):
    def test_time_up_ends_the_exam_and_unanswered_are_wrong(self):
        self.subj.exam_format.scoring["mc"] = {"right": 1, "wrong": -0.25, "blank": 0}
        # 20 minutes: two answers of 9 minutes, the third comes in at 27 minutes (too late), the fourth is never asked
        result = self.run_exam(ALL_RIGHT, step=540)
        self.assertIn("Waktu habis", self.out)
        self.assertEqual(result["answered"], 2)
        # q1 (bs) 1 + q2 (mc) 1 + q3 (mc, late: wrong) -0.25 + q4 (bs, not asked: 0 right) 0
        self.assertAlmostEqual(result["score"], 1.75)
        entry = self.state()["exams"][-1]
        self.assertEqual(entry["minutes_used"], 20)

    def test_late_answer_is_not_scheduled(self):
        self.state()["atoms"][MASSA] = {"box": 3, "due": "2026-12-20", "seen": 2, "right": 2, "wrong": 0}
        self.run_exam(["BSBS", "C", "A", "BSBS"], step=540)
        self.assertEqual(self.state()["atoms"][MASSA]["box"], 3)


class StoreTest(ExamCase):
    def test_result_stored_and_logged(self):
        result = self.run_exam(["BSBB", "C", "B", "BSBS"], step=60)
        entries = self.state()["exams"]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["id"], "k_01")
        self.assertEqual(entry["date"], TODAY.isoformat())
        self.assertAlmostEqual(entry["score"], 3.6)
        self.assertEqual(entry["max"], 4)
        self.assertEqual(entry["minutes_used"], 4)
        self.assertIn("sel", entry["per_topic"])
        self.assertNotIn("exam_open", self.state())
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved["osn"]["demo"]["exams"][0]["id"], "k_01")
        self.assertEqual([t for t, _ in self.events], ["osn_session"])
        event = self.events[0][1]
        self.assertEqual(event["mode"], "exam")
        self.assertEqual(event["exam"], "k_01")
        self.assertEqual(event["score"], result["score"])
        self.assertEqual(event["max"], 4)
        self.assertEqual(event["per_topic"], result["per_topic"])
        self.assertEqual(event["minutes_used"], 4)

    def test_personal_best(self):
        first = self.run_exam(["BSBB", "A", "B", "BSBS"])
        self.assertFalse(first["personal_best"])  # nothing to beat yet
        better = self.run_exam(ALL_RIGHT)
        self.assertTrue(better["personal_best"])
        worse = self.run_exam(["SSSS", "A", "A", "SSSS"])
        self.assertFalse(worse["personal_best"])

    def test_preview_writes_nothing(self):
        self.state()["atoms"][MEMBRAN] = {"box": 3, "due": "2026-12-20", "seen": 2, "right": 2, "wrong": 0}
        self.profile.save()
        before = self.path.read_text()
        with self.assertRaises(QuitSession):
            self.run_exam(["SSSS", "q"], preview=True)
        self.assertNotIn("exam_open", self.state())
        self.assertEqual(self.path.read_text(), before)
        self.run_exam(["SSSS", "A", "A", "SSSS"], preview=True)
        self.assertEqual(self.path.read_text(), before)
        self.assertEqual(self.state()["exams"], [])
        self.assertNotIn("exam_open", self.state())
        self.assertEqual(self.state()["atoms"][MEMBRAN]["box"], 3)
        self.assertEqual(attempts.read(self.profile), [])
        self.assertEqual(self.events, [])


class ScheduleTest(ExamCase):
    def test_misses_on_started_atoms_go_wrong_as_practice(self):
        later = (TODAY + timedelta(days=10)).isoformat()
        for atom in (MEMBRAN, OSMOSIS, MASSA):
            self.state()["atoms"][atom] = {"box": 3, "due": later, "seen": 2, "right": 2, "wrong": 0}
        # membran.02: statement 4 (osmosis) wrong; osmosis.03 right; massa_molar.02 wrong; konsep_mol.02 wrong
        # (konsep_mol and konsentrasi not started: never started by the exam)
        self.run_exam(["BSBB", "C", "A", "SSSS"])
        atoms = self.state()["atoms"]
        self.assertEqual(atoms[MEMBRAN]["box"], 3)   # its statements were right
        self.assertLess(atoms[OSMOSIS]["box"], 3)
        self.assertLess(atoms[MASSA]["box"], 3)
        self.assertNotIn(MOL, atoms)
        self.assertNotIn(KONS, atoms)
        scheduled = [e for e in attempts.read(self.profile) if e.get("schedule")]
        self.assertTrue(all(e["schedule"] == "practice" for e in scheduled))
        self.assertEqual({a for e in scheduled for a in e["atoms"]}, {OSMOSIS, MASSA})
        self.assertTrue(all(o == WRONG for e in scheduled for o in e["atoms"].values()))

    def test_attempt_line_carries_all_outcomes_of_a_question_with_misses(self):
        later = (TODAY + timedelta(days=10)).isoformat()
        for atom in (MEMBRAN, OSMOSIS, MOL):
            self.state()["atoms"][atom] = {"box": 3, "due": later, "seen": 2, "right": 2, "wrong": 0}
        # membran.02 "BSBB": membran right, osmosis wrong; konsep_mol.02 "SSSS": konsep_mol (started) and
        # konsentrasi (not started) both wrong
        self.run_exam(["BSBB", "C", "B", "SSSS"])
        lines = {e["item"]: e for e in attempts.read(self.profile) if e.get("type") == "attempt"}
        membran = lines["demo.sel.membran.02"]
        self.assertEqual(membran["atoms"], {OSMOSIS: WRONG})               # what moved boxes
        self.assertEqual(membran["all_atoms"], {MEMBRAN: CORRECT, OSMOSIS: WRONG})
        mol = lines["demo.mol.konsep_mol.02"]
        self.assertEqual(mol["atoms"], {MOL: WRONG})
        self.assertEqual(mol["all_atoms"], {MOL: WRONG, KONS: WRONG})
        self.assertEqual(self.state()["atoms"][MEMBRAN]["box"], 3)
        self.assertNotIn(KONS, self.state()["atoms"])

    def test_right_answers_do_not_move_boxes(self):
        later = (TODAY + timedelta(days=10)).isoformat()
        for atom in (MEMBRAN, OSMOSIS, MASSA):
            self.state()["atoms"][atom] = {"box": 3, "due": later, "seen": 2, "right": 2, "wrong": 0}
        self.run_exam(ALL_RIGHT)
        for atom in (MEMBRAN, OSMOSIS, MASSA):
            self.assertEqual(self.state()["atoms"][atom], {"box": 3, "due": later, "seen": 2, "right": 2, "wrong": 0})
        lines = [e for e in attempts.read(self.profile) if e.get("type") == "attempt"]
        self.assertEqual(len(lines), 4)  # every answer in the attempt log
        self.assertTrue(all(e["competency"] == "osn-demo" and not e.get("counted") for e in lines))


class BreakAndContinueTest(ExamCase):
    def test_quit_saves_answers_and_time_and_continue_resumes(self):
        with self.assertRaises(QuitSession):
            self.run_exam(["BSBB", "C", "q"], step=120)
        self.reload()
        open_ = self.state()["exam_open"]
        self.assertEqual(open_["id"], "k_01")
        self.assertEqual(len(open_["answers"]), 2)
        self.assertEqual(open_["seconds"], 360)  # two answers and the quit at question 3
        self.assertEqual(self.state()["exams"], [])
        self.clock.now += 3600  # lunch: the clock doesn't run while away
        result = self.run_exam(["B", "BSBS"], step=120, keys=["", "1", ""])
        self.assertIn("sisa 14:00", self.out)  # 20 minutes - 6 used
        self.assertNotIn("Soal 1 dari 4", self.out)  # questions 1-2 aren't asked again
        self.assertAlmostEqual(result["score"], 3.6)
        self.assertEqual(result["answered"], 4)
        self.assertEqual(self.state()["exams"][-1]["minutes_used"], 10)
        self.assertNotIn("exam_open", self.state())
        self.assertIn("Yang benar", self.out)  # review of question 1 (answered before the break) still works

    def test_answers_saved_without_any_q(self):
        # the window is closed at question 3: no q, nothing handled; what is on disk must still have it all
        with self.assertRaises(RuntimeError):
            self.run_exam(["BSBB", "C", RuntimeError], step=120)
        self.reload()
        open_ = self.state()["exam_open"]
        self.assertEqual([a["item"] for a in open_["answers"]], ["demo.sel.membran.02", "demo.sel.osmosis.03"])
        self.assertEqual(open_["seconds"], 240)  # time up to the last answer; the time away isn't counted
        self.clock.now += 3600
        result = self.run_exam(["B", "BSBS"], step=120)
        self.assertIn("sisa 16:00", self.out)
        self.assertAlmostEqual(result["score"], 3.6)

    def test_exam_changed_since_the_break_starts_fresh(self):
        with self.assertRaises(QuitSession):
            self.run_exam(["BSBB", "C", "q"])
        changed = dict(self.exam, items=["demo.sel.osmosis.03"] + [i for i in self.exam["items"] if i != "demo.sel.osmosis.03"])
        result = self.run_exam(["C", "BSBS", "B", "BSBS"], exam_=changed)
        self.assertIn("sudah berubah", self.out)
        self.assertIn("Soal 1 dari 4", self.out)
        self.assertEqual(result["answered"], 4)
        self.assertAlmostEqual(result["score"], 4)

    def test_choosing_another_exam_drops_the_open_one(self):
        with self.assertRaises(QuitSession):
            self.run_exam(["BSBB", "q"])
        result = self.run_exam(["B", "C", "BSBS", "BSBS"], exam_=self.subj.exams[1])
        self.assertEqual(result["answered"], 4)
        self.assertNotIn("exam_open", self.state())
        self.assertEqual([e["id"] for e in self.state()["exams"]], ["k_02"])

    def test_choose_exam_offers_to_continue(self):
        with self.assertRaises(QuitSession):
            self.run_exam(["BSBB", "q"], step=300)
        ctx = lesson.OsnContext({}, self.subj, self.profile, random.Random(1), TODAY)
        self.key_queue = ["l"]
        with mock.patch("app.ui.keys", self.keys), console.capture() as cap:
            chosen = exam.choose_exam(ctx)
        self.assertEqual(chosen["id"], "k_01")
        self.assertIn("Lanjutkan", cap.get())
        self.assertIn("sisa 10 menit", cap.get())  # one answer and the quit: 2 x 5 minutes
        self.key_queue = ["2"]
        with mock.patch("app.ui.keys", self.keys), console.capture():
            self.assertEqual(exam.choose_exam(ctx)["id"], "k_02")
        self.key_queue = [""]
        with mock.patch("app.ui.keys", self.keys), console.capture():
            self.assertIsNone(exam.choose_exam(ctx))


class ReviewTest(ExamCase):
    def test_review_opens_a_question_with_full_feedback(self):
        self.run_exam(["BSBB", "A", "B", "BSBS"], keys=["", "2", "", ""])
        after = self.out.split("Skor:", 1)[1]
        self.assertIn("Kenapa salah", after)       # question 2: the chosen option's misconception
        self.assertIn("Jawaban benar", after)

    def test_review_shows_full_explanation_for_a_right_answer_and_card(self):
        self.run_exam(ALL_RIGHT, keys=["", "3", "k", "", ""])
        after = self.out.split("Skor:", 1)[1]
        self.assertIn("Mr CO2 = 12 + 2 x 16 = 44.", after)
        self.assertIn("Kartu:", after)

    def test_q_in_review_leaves_and_keeps_the_result(self):
        result = self.run_exam(ALL_RIGHT, keys=["", "q"])
        self.assertEqual(result["score"], 4)
        self.assertEqual(len(self.state()["exams"]), 1)


if __name__ == "__main__":
    unittest.main()
