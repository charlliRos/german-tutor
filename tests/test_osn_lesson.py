"""OSN daily lesson (app/osn/lesson.py): reviews, new atoms, exam-format set, misses again, break and continue."""
import random
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from app import attempts
from app.answers import CORRECT, WRONG
from app.osn import lesson, schedule
from app.osn.ask import Result
from app.osn.content import load_subject
from app.profile import Profile
from app.ui import QuitSession, console

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"
TODAY = date(2026, 12, 3)

MEMBRAN, OSMOSIS, AKTIF = "demo.sel.membran", "demo.sel.osmosis", "demo.sel.transport_aktif"
MASSA, MOL, KONS = "demo.mol.massa_molar", "demo.mol.konsep_mol", "demo.mol.konsentrasi"


def started(box, due):
    return {"box": box, "due": due.isoformat(), "seen": 2, "right": 2, "wrong": 0, "last": "2026-11-30"}


class Answerer:
    """Stands in for ask.ask_item. Every answer is right and sure, except the calls numbered in `wrong`
    (1-based). Raises QuitSession on call number `quit_at`. Records (item id, faded)."""

    def __init__(self, wrong=(), quit_at=None, quit_at_feedback=None):
        self.wrong = set(wrong)
        self.quit_at = quit_at
        self.quit_at_feedback = quit_at_feedback  # q on the feedback screen: after on_result
        self.calls = []

    def __call__(self, item, subj, rng, feedback=True, faded=0, settings=None, on_result=None):
        self.calls.append((item.id, faded))
        if self.quit_at is not None and len(self.calls) == self.quit_at:
            raise QuitSession
        right = len(self.calls) not in self.wrong
        outcome = CORRECT if right else WRONG
        result = Result(item.id, right, True, {a: outcome for a in item.atoms}, "X")
        if on_result:
            on_result(result)
        if self.quit_at_feedback is not None and len(self.calls) == self.quit_at_feedback:
            raise QuitSession
        return result

    def ids(self):
        return [i for i, _ in self.calls]


class LessonCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "anna.json"
        self.profile = Profile(self.path, {"name": "anna"})
        self.subj = load_subject("demo", root=FIXTURES)
        self.settings = {"session_minutes": 40}
        self.events = []
        for target, value in (("app.ui.keys", lambda *a, **k: ""),
                              ("app.osn.lesson.telemetry.log_event",
                               lambda profile, type_, **f: self.events.append((type_, f)))):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def atoms(self):
        return schedule.state(self.profile, self.subj)["atoms"]

    def seed(self, **boxes):
        """seed(MEMBRAN=(3, due_date), ...) with keyword names mapped from the constants."""
        names = {"membran": MEMBRAN, "osmosis": OSMOSIS, "aktif": AKTIF, "massa": MASSA, "mol": MOL, "kons": KONS}
        for key, (box, due) in boxes.items():
            self.atoms()[names[key]] = started(box, due)

    def run_lesson(self, answerer, preview=False, cap=None, settings=None, seed=3):
        ctx = lesson.OsnContext(settings or self.settings, self.subj, self.profile, random.Random(seed), TODAY, preview)
        patches = [mock.patch("app.osn.ask.ask_item", answerer)]
        if cap is not None:
            patches.append(mock.patch("app.osn.schedule.adapt", lambda *a, **k: cap))
        for p in patches:
            p.start()
        try:
            with console.capture() as cap_out:
                summary = lesson.run_lesson(ctx)
            self.out = cap_out.get()
            return summary
        finally:
            for p in patches:
                p.stop()

    def today(self):
        return schedule.state(self.profile, self.subj)["days"][TODAY.isoformat()]

    def logged(self, context=None):
        return [e for e in attempts.read(self.profile)
                if e.get("type") == "attempt" and (context is None or e.get("context") == context)]


class NewAtomsTest(LessonCase):
    def test_cap_limits_new_atoms(self):
        answerer = Answerer()
        self.run_lesson(answerer, cap=1)
        self.assertEqual(self.today()["new"], [MEMBRAN])
        self.assertNotIn(MASSA, self.atoms())  # open, but over today's cap

    def test_new_atom_gets_two_solo_checks(self):
        answerer = Answerer()
        self.run_lesson(answerer, cap=1)
        checks = self.logged("osn.new")
        self.assertEqual(len(checks), 2)
        self.assertTrue(all(MEMBRAN in e["atoms"] for e in checks))

    def test_atoms_not_started_are_not_started_by_a_shared_item(self):
        # every membran lesson item also tests osmosis, which isn't open yet (membran below box 2)
        self.run_lesson(Answerer(), cap=1)
        self.assertNotIn(OSMOSIS, self.atoms())
        for e in self.logged():
            self.assertNotIn(OSMOSIS, e["atoms"])

    def test_k_atoms_before_p_atoms(self):
        later = TODAY + timedelta(days=10)
        self.seed(membran=(3, later), osmosis=(3, later), massa=(3, later), mol=(3, later))
        self.run_lesson(Answerer(), cap=4)
        # transport_aktif (P) only once konsentrasi (the last K atom) is started
        self.assertEqual(self.today()["new"], [KONS, AKTIF])

    def test_skill_atom_gets_worked_example_then_faded(self):
        later = TODAY + timedelta(days=10)
        self.seed(membran=(3, later), osmosis=(3, later), massa=(3, later))
        answerer = Answerer()
        with mock.patch("app.osn.ask.worked_example", return_value={"answer": 1}) as worked:
            self.run_lesson(answerer, cap=1)
        self.assertEqual(self.today()["new"], [MOL])
        worked.assert_called_once()
        self.assertEqual(worked.call_args[0][0].kind, "calc")
        faded = [c for c in answerer.calls if c[1]]
        self.assertEqual(len(faded), 1)
        self.assertEqual(answerer.calls.index(faded[0]), 0)  # faded first, then the solo checks
        self.assertEqual(len(self.logged("osn.new")), 2)  # the faded step isn't one of the checks
        faded_log = self.logged("osn.faded")
        self.assertEqual(len(faded_log), 1)  # but it is in the attempt log, without touching the boxes
        self.assertNotIn("schedule", faded_log[0])

    def test_card_is_shown(self):
        with mock.patch("app.osn.ask.show_card") as card:
            self.run_lesson(Answerer(), cap=1)
        self.assertEqual(card.call_args[0][0].atom, MEMBRAN)

    def test_catching_up_means_no_new_atoms(self):
        long_ago = TODAY - timedelta(days=10)
        self.seed(membran=(2, long_ago), osmosis=(2, long_ago), massa=(2, long_ago))
        # 2 minutes: 1 review fits a day, so 3 overdue reviews are 3 days behind
        self.run_lesson(Answerer(), settings={"session_minutes": 2})
        self.assertEqual(self.today()["new"], [])


class SameDayPracticeTest(LessonCase):
    def test_two_right_checks_leave_a_new_atom_at_box_1(self):
        self.run_lesson(Answerer(), cap=4)
        self.assertEqual(self.atoms()[MEMBRAN]["box"], 1)
        self.assertEqual(self.atoms()[MASSA]["box"], 1)
        self.assertNotIn(OSMOSIS, self.today()["new"])  # needs membran at box 2: not the same day
        self.assertNotIn(MOL, self.today()["new"])
        checks = [e for e in self.logged("osn.new") if MEMBRAN in e["atoms"]]
        self.assertEqual([e["schedule"] for e in checks], ["result", "practice"])

    def test_misses_and_exam_set_after_a_review_are_practice(self):
        later = TODAY + timedelta(days=10)
        self.seed(membran=(2, TODAY), osmosis=(2, later))
        self.run_lesson(Answerer(wrong={1}), cap=0)
        self.assertEqual(self.logged("osn.review")[0]["schedule"], "result")
        self.assertEqual({e["schedule"] for e in self.logged("osn.miss")}, {"practice"})
        self.assertEqual(self.atoms()[MEMBRAN]["box"], 1)  # the right re-ask doesn't lift it the same day


class AdaptAndPruneTest(LessonCase):
    def test_practice_lines_do_not_count_as_recent_reviews(self):
        item = self.subj.items["demo.sel.osmosis.01"]
        self.seed(membran=(3, TODAY + timedelta(days=10)), osmosis=(3, TODAY + timedelta(days=10)))
        schedule.record(self.profile, self.subj, item, {OSMOSIS: CORRECT}, TODAY - timedelta(days=1), "osn.review", "A")
        for _ in range(25):
            schedule.record(self.profile, self.subj, item, {OSMOSIS: WRONG}, TODAY - timedelta(days=1), "osn.miss",
                            "B", practice=True)
        seen = []
        with mock.patch("app.osn.schedule.adapt", side_effect=lambda cap, recent, overdue: seen.append(recent) or 0):
            self.run_lesson(Answerer())
        self.assertEqual(seen, [[CORRECT]])

    def test_old_days_are_pruned_at_the_start(self):
        days = schedule.state(self.profile, self.subj)["days"]
        for back in (61, 60, 10):
            days[(TODAY - timedelta(days=back)).isoformat()] = {"done": True}
        self.run_lesson(Answerer(), cap=1)
        kept = set(schedule.state(self.profile, self.subj)["days"])
        self.assertNotIn((TODAY - timedelta(days=61)).isoformat(), kept)
        self.assertIn((TODAY - timedelta(days=60)).isoformat(), kept)
        self.assertIn((TODAY - timedelta(days=10)).isoformat(), kept)
        self.assertIn(TODAY.isoformat(), kept)


class PaceAndContextTest(LessonCase):
    def test_lesson_uses_the_osn_pace(self):
        with mock.patch("app.osn.lesson.attempts.seconds_per_item", return_value=60.0) as pace:
            self.run_lesson(Answerer(), cap=1)
        pace.assert_called_once_with(self.profile, context_prefix="osn.", default=60)

    def test_every_context_starts_with_osn(self):
        later = TODAY + timedelta(days=10)
        self.seed(membran=(2, TODAY), osmosis=(3, later), massa=(3, later))
        with mock.patch("app.osn.ask.worked_example", return_value={"answer": 1}):
            self.run_lesson(Answerer(wrong={1}), cap=4)
        contexts = {e["context"] for e in self.logged()}
        self.assertTrue({"osn.review", "osn.new", "osn.faded", "osn.exam", "osn.miss"} <= contexts, contexts)
        self.assertTrue(all(c.startswith("osn.") for c in contexts))


class ReviewTest(LessonCase):
    def test_time_budget_stops_reviews(self):
        self.seed(membran=(2, TODAY), osmosis=(2, TODAY), massa=(2, TODAY), mol=(2, TODAY))
        # 2 minutes, 25% for reviews at the OSN pace (60 s a question until known): 1 review
        self.run_lesson(Answerer(), settings={"session_minutes": 2}, cap=4)
        self.assertEqual(len(self.logged("osn.review")), 1)

    def test_all_due_reviews_fit_in_a_normal_day(self):
        self.seed(membran=(2, TODAY), massa=(2, TODAY))
        self.run_lesson(Answerer(), cap=4)
        self.assertEqual(len(self.logged("osn.review")), 2)

    def test_right_answer_refreshes_a_due_prereq(self):
        # implicit repetition: osmosis answered right moves membran (its prereq, due) forward
        self.seed(membran=(2, TODAY), osmosis=(2, TODAY), massa=(2, TODAY), mol=(2, TODAY))
        self.run_lesson(Answerer(), cap=4)
        self.assertLess(len(self.logged("osn.review")), 4)

    def test_missed_atom_comes_back_with_a_twin_before_the_end(self):
        later = TODAY + timedelta(days=10)
        self.seed(membran=(2, TODAY), osmosis=(2, later))
        # call 1: membran's review (wrong), 2: the exam-format set's osmosis question, 3: membran again (wrong)
        answerer = Answerer(wrong={1, 3})
        summary = self.run_lesson(answerer, cap=0)
        self.assertEqual(len(self.logged("osn.exam")), 1)
        first = answerer.calls[0][0]
        self.assertIn(MEMBRAN, self.subj.items[first].atoms)
        again = self.logged("osn.miss")
        self.assertTrue(again)
        self.assertNotEqual(again[0]["item"], first)  # a different question on the same atom
        self.assertNotEqual(again[1]["item"], again[0]["item"])  # never the same one twice in a row
        self.assertTrue(all(MEMBRAN in e["atoms"] for e in again))
        self.assertEqual(again[0]["atoms"][MEMBRAN], WRONG)
        self.assertEqual(again[-1]["atoms"][MEMBRAN], CORRECT)  # asked until right
        self.assertEqual(self.today()["misses"], [])
        self.assertTrue(summary["done"])


class QuitTest(LessonCase):
    def test_quit_mid_lesson_keeps_states_and_attempts(self):
        self.seed(membran=(2, TODAY), massa=(2, TODAY))
        answerer = Answerer(quit_at=3)
        with self.assertRaises(QuitSession):
            self.run_lesson(answerer, cap=4)
        saved = Profile.load(self.path)
        atoms = saved.data["osn"]["demo"]["atoms"]
        self.assertEqual(atoms[MEMBRAN]["box"], 3)
        self.assertEqual(atoms[MASSA]["box"], 3)
        self.assertEqual(len(self.logged()), 2)

    def test_quit_on_the_feedback_screen_keeps_the_answer(self):
        # the real ask_item: "?" (don't know) is wrong, then q on the feedback screen
        self.seed(membran=(2, TODAY))

        def keys(options, hint=None, **_):
            if "lanjut" in options.values():
                raise QuitSession
            return ""
        ctx = lesson.OsnContext(self.settings, self.subj, self.profile, random.Random(3), TODAY, False)
        with mock.patch("app.ui.ask", lambda *a, **k: "?"), mock.patch("app.ui.keys", keys), console.capture():
            with self.assertRaises(QuitSession):
                lesson.run_lesson(ctx)
        saved = Profile.load(self.path)
        self.assertEqual(saved.data["osn"]["demo"]["atoms"][MEMBRAN]["box"], 1)
        self.assertEqual(len(self.logged("osn.review")), 1)

    def test_quit_on_feedback_is_not_asked_again_on_continue(self):
        self.seed(membran=(2, TODAY), massa=(2, TODAY))
        with self.assertRaises(QuitSession):
            self.run_lesson(Answerer(quit_at_feedback=1), cap=0)
        self.profile = Profile.load(self.path)
        again = Answerer()
        self.run_lesson(again, cap=0)
        self.assertEqual(len(again.calls), 1)  # only the other review: the answered one isn't asked again
        self.assertEqual(len(self.logged("osn.review")), 2)

    def test_quit_on_faded_feedback_goes_straight_to_the_checks(self):
        later = TODAY + timedelta(days=10)
        self.seed(membran=(3, later), osmosis=(3, later), massa=(3, later))
        with mock.patch("app.osn.ask.worked_example", return_value={"answer": 1}):
            with self.assertRaises(QuitSession):
                self.run_lesson(Answerer(quit_at_feedback=1), cap=1)  # call 1 is mol's faded step
        self.profile = Profile.load(self.path)
        again = Answerer()
        with mock.patch("app.osn.ask.worked_example", return_value={"answer": 1}) as worked, \
                mock.patch("app.osn.ask.show_card") as card:
            self.run_lesson(again, cap=1)
        worked.assert_not_called()
        card.assert_not_called()
        self.assertEqual([c for c in again.calls if c[1]], [])  # no second faded step
        self.assertEqual(len(self.logged("osn.faded")), 1)
        self.assertEqual(len([e for e in self.logged("osn.new") if MOL in e["atoms"]]), 2)

    def test_check_after_a_break_never_repeats_the_first_checks_item(self):
        for seed in range(8):
            with self.subTest(seed=seed):
                self.setUp()
                with self.assertRaises(QuitSession):
                    self.run_lesson(Answerer(quit_at_feedback=1), cap=1, seed=seed)
                self.profile = Profile.load(self.path)
                self.run_lesson(Answerer(), cap=1, seed=seed)
                checks = [e["item"] for e in self.logged("osn.new")]
                self.assertEqual(len(checks), 2)
                self.assertNotEqual(checks[0], checks[1])

    def test_break_and_continue_never_gives_extra_new_atoms(self):
        # quit during the first new atom's second check
        with self.assertRaises(QuitSession):
            self.run_lesson(Answerer(quit_at=2), cap=1)
        self.profile = Profile.load(self.path)
        self.assertEqual(self.today()["new"], [MEMBRAN])
        again = Answerer()
        with mock.patch("app.osn.ask.show_card") as card:
            self.run_lesson(again, cap=1)
        card.assert_not_called()  # the card was already shown
        self.assertEqual(self.today()["new"], [MEMBRAN])  # no second batch
        self.assertNotIn(MASSA, self.atoms())
        self.assertEqual(len(self.logged("osn.new")), 2)  # one check before the break, one after

    def test_a_second_lesson_the_same_day_asks_nothing_asked_earlier(self):
        self.seed(membran=(2, TODAY), massa=(3, TODAY + timedelta(days=5)))
        first = Answerer()
        self.run_lesson(first, cap=1)
        self.profile = Profile.load(self.path)
        before = {k: list(v) for k, v in self.today().items() if isinstance(v, list)}
        second = Answerer()
        summary = self.run_lesson(second, cap=1)
        self.assertTrue(summary["done"])
        self.assertTrue(second.calls)  # there is more to do: a new batch of atoms
        self.assertFalse(set(first.ids()) & set(second.ids()))  # no question comes back
        self.profile = Profile.load(self.path)
        for part in ("reviewed", "new", "exam"):
            self.assertEqual(self.today()[part][:len(before[part])], before[part])
        self.assertEqual(len(set(self.today()["new"])), len(self.today()["new"]))
        third = Answerer()
        self.run_lesson(third, cap=1)
        self.assertFalse(set(third.ids()) & set(first.ids() + second.ids()))

    def test_quit_after_reviews_skips_them_on_continue(self):
        self.seed(membran=(2, TODAY), massa=(2, TODAY))
        first = Answerer(quit_at=3)  # 2 reviews, then quit on the first new-atom question
        with self.assertRaises(QuitSession):
            self.run_lesson(first, cap=1)
        self.profile = Profile.load(self.path)
        self.assertEqual(len(self.logged("osn.review")), 2)
        self.run_lesson(Answerer(), cap=1)
        self.assertEqual(len(self.logged("osn.review")), 2)


class LengthTest(LessonCase):
    def test_with_no_new_atoms_the_reviews_get_their_time(self):
        self.seed(membran=(2, TODAY), massa=(2, TODAY), mol=(2, TODAY))
        self.run_lesson(Answerer(), settings={"session_minutes": 2}, cap=0)
        self.assertEqual(len(self.logged("osn.review")), 2)

    def test_the_exam_set_stops_once_the_days_minutes_are_used(self):
        later = TODAY + timedelta(days=10)
        self.seed(membran=(2, TODAY), osmosis=(2, later), massa=(2, later), mol=(2, later))
        now = [0.0]

        def slow(*args, **kwargs):
            now[0] += 1000  # counted as 5 minutes: time away isn't practice
            return Answerer()(*args, **kwargs)

        with mock.patch.object(lesson, "MIN_EXAM", 1), mock.patch.object(lesson.time, "monotonic", lambda: now[0]):
            self.run_lesson(slow, settings={"session_minutes": 8}, cap=0)
        self.assertEqual(len(self.logged("osn.exam")), 1)

    def test_the_day_counts_once_the_reviews_and_new_atoms_are_done(self):
        self.seed(membran=(2, TODAY), osmosis=(2, TODAY + timedelta(days=10)))
        with self.assertRaises(QuitSession):
            self.run_lesson(Answerer(quit_at=2), cap=0)  # stopped in the exam set
        self.assertIn(TODAY.isoformat(), schedule.state(self.profile, self.subj)["lesson_days"])


class ExamSetTest(LessonCase):
    def test_quit_on_an_exam_question_asks_it_again_on_continue(self):
        later = TODAY + timedelta(days=10)
        self.seed(membran=(3, later), massa=(3, later))
        with self.assertRaises(QuitSession):
            self.run_lesson(Answerer(quit_at=1), cap=0)
        self.profile = Profile.load(self.path)
        self.run_lesson(Answerer(), cap=0)
        self.assertEqual(len(self.logged("osn.exam")), 2)

    def test_exam_set_asks_started_atoms_weakest_first(self):
        later = TODAY + timedelta(days=10)
        self.seed(membran=(5, later), osmosis=(2, later), massa=(3, later))
        answerer = Answerer()
        self.run_lesson(answerer, cap=4)
        exam = self.logged("osn.exam")
        firsts = [self.subj.items[e["item"]].atoms for e in exam]
        self.assertIn(OSMOSIS, firsts[0])  # box 2 is the weakest
        for e in exam:
            self.assertIn(self.subj.items[e["item"]].kind, self.subj.exam_format.kinds)
            self.assertFalse(self.subj.items[e["item"]].exam_only)


class PreviewAndTelemetryTest(LessonCase):
    def test_preview_writes_nothing(self):
        self.run_lesson(Answerer(), preview=True, cap=1)
        self.assertNotIn("osn", self.profile.data)
        self.assertFalse(self.path.exists())
        self.assertEqual(attempts.read(self.profile), [])
        self.assertEqual(self.events, [])

    def test_session_event_logged_at_the_end(self):
        summary = self.run_lesson(Answerer(), cap=1)
        sessions = [f for t, f in self.events if t == "osn_session"]
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["subject"], "demo")
        self.assertEqual(sessions[0]["mode"], "lesson")
        self.assertEqual(sessions[0]["answered"], summary["answered"])
        self.assertEqual(sessions[0]["right"], summary["right"])
        self.assertIn("minutes", sessions[0])


if __name__ == "__main__":
    unittest.main()
