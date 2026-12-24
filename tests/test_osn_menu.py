"""OSN menu (app/osn/menu.py), placement (app/osn/placement.py) and routing from app/main.py (no OSN-K date is asked)."""
import copy
import json
import random
import tempfile
import types
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from app import attempts, main
from app.answers import CORRECT, WRONG
from app.osn import exam, lesson, menu, placement, schedule
from app.osn.ask import Result
from app.osn.content import load_subject
from app.profile import Profile
from app.ui import QuitSession, console

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"
TODAY = date(2026, 12, 3)
MEMBRAN, OSMOSIS, AKTIF = "demo.sel.membran", "demo.sel.osmosis", "demo.sel.transport_aktif"
MASSA, MOL, KONS = "demo.mol.massa_molar", "demo.mol.konsep_mol", "demo.mol.konsentrasi"


class Answerer:
    """Stands in for ask.ask_item: right unless the call number (1-based) is in `wrong`; QuitSession on quit_at."""

    def __init__(self, wrong=(), quit_at=None):
        self.wrong, self.quit_at, self.calls = set(wrong), quit_at, []

    def __call__(self, item, subj, rng, feedback=True, faded=0, settings=None, on_result=None):
        self.calls.append(item.id)
        if self.quit_at is not None and len(self.calls) == self.quit_at:
            raise QuitSession
        right = len(self.calls) not in self.wrong
        result = Result(item.id, right, True, {a: CORRECT if right else WRONG for a in item.atoms}, "X")
        if on_result:
            on_result(result)
        return result


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile = Profile(Path(tmp.name) / "anna.json", {"name": "anna"})
        self.profile.data["osn"] = {"demo": {"welcomed": True}}  # the first-visit welcome page: tests/test_osn_milestones.py
        self.subj = load_subject("demo", root=FIXTURES)
        self.settings = {"session_minutes": 40}
        for target, value in (("app.ui.clear", lambda *a, **k: None),
                              ("app.osn.content.OSN_DIR", FIXTURES)):
            p = mock.patch(target, value)
            p.start()
            self.addCleanup(p.stop)

    def ctx(self, preview=False):
        return lesson.OsnContext(self.settings, self.subj, self.profile, random.Random(1), TODAY, preview)

    def state(self):
        return schedule.state(self.profile, self.subj)

    def run_menu(self, keys, typed=(), preview=False, answerer=None):
        """menu.run on the demo subject with these key presses (ui.keys) and typed lines (ui.ask)."""
        self.typed = list(typed)
        self.pressed = []

        def fake_keys(options, hint=None, **_):
            self.pressed.append(dict(options))
            if not keys:
                raise AssertionError("more keys asked than scripted")
            key = keys.pop(0)
            if key is QuitSession:
                raise QuitSession
            return key

        def fake_ask(prompt, *a, **k):
            if not self.typed:
                raise AssertionError(f"more typed input asked than scripted: {prompt}")
            value = self.typed.pop(0)
            if value == "q":
                raise QuitSession
            return value

        keys = list(keys)
        with mock.patch("app.ui.keys", fake_keys), mock.patch("app.ui.ask", fake_ask), \
                mock.patch("app.osn.ask.ask_item", answerer or Answerer()), console.capture() as out:
            menu.run("demo", self.profile, self.settings, preview, today=TODAY, rng=random.Random(1))
        self.out = out.get()
        return self.out


# ---- no exam date (user decision 2026-12-03) ------------------------------------------------------------------

class NoExamDateTest(Case):
    def test_first_visit_asks_no_date_and_goes_straight_to_menu(self):
        out = self.run_menu([""], typed=[])  # any ui.ask call would fail: nothing typed is scripted
        self.assertEqual(len(self.pressed), 1)
        self.assertIn("Pelajaran hari ini", out)
        self.assertIsNone(self.state()["exam_date"])

    def test_progress_has_no_date_option(self):
        self.run_menu(["4", "", ""])
        self.assertNotIn("t", self.pressed[1])


# ---- menu ---------------------------------------------------------------------------------------------------

class MenuTest(Case):
    def test_options_in_indonesian(self):
        out = self.run_menu([""])
        for text in ("Pelajaran hari ini", "Latihan ujian", "Kartu belajar", "Kemajuan saya", "Placement"):
            self.assertIn(text, out)
        self.assertEqual(set(self.pressed[0]) >= {"1", "2", "3", "4", "5", "", "q"}, True)

    def test_q_leaves(self):
        self.run_menu(["q"])

    def test_menu_1_runs_lesson(self):
        with mock.patch("app.osn.lesson.run_lesson", return_value={}) as run:
            self.run_menu(["1", "", ""])
        run.assert_called_once()
        self.assertEqual(run.call_args[0][0].subject.name, "demo")

    def test_window_left_open_overnight_lesson_counts_for_the_new_day(self):
        """The menu stays open after day 1's lesson; the next lesson must be recorded on day 2 (the streak)."""
        class Clock(date):
            now = TODAY

            @classmethod
            def today(cls):
                return cls.now

        seen = []

        def fake_lesson(ctx):
            seen.append(ctx.today)
            return {}

        keys = ["1", "", "1", "", ""]

        def fake_keys(*a, **k):
            if seen:
                Clock.now = TODAY + timedelta(days=1)  # the night passes while the app waits
            return keys.pop(0)

        with mock.patch("app.osn.menu.date", Clock), mock.patch("app.osn.lesson.run_lesson", fake_lesson), \
                mock.patch("app.ui.keys", fake_keys), console.capture():
            menu.run("demo", self.profile, self.settings, False, rng=random.Random(1))
        self.assertEqual(seen, [TODAY, TODAY + timedelta(days=1)])

    def test_lesson_finished_after_midnight_counts_for_the_new_day(self):
        ctx = self.ctx()
        ctx.clock = lambda: TODAY + timedelta(days=1)
        with mock.patch("app.osn.milestones.reached", return_value=[]):
            lesson._Lesson(ctx).celebrate()
        self.assertEqual(self.state()["lesson_days"], [(TODAY + timedelta(days=1)).isoformat()])

    def test_quit_in_lesson_back_to_menu(self):
        with mock.patch("app.osn.lesson.run_lesson", side_effect=QuitSession):
            self.run_menu(["1", ""])
        self.assertEqual(len(self.pressed), 2)  # the menu again after the lesson stopped

    def test_menu_2_chooses_and_runs_exam(self):
        exam = {"id": "k_01"}
        with mock.patch("app.osn.exam.choose_exam", return_value=exam) as choose, \
                mock.patch("app.osn.exam.run_exam", return_value={}) as run_exam:
            self.run_menu(["2", ""])
        choose.assert_called_once()
        run_exam.assert_called_once()
        self.assertIs(run_exam.call_args[0][1], exam)

    def test_menu_2_back_without_exam(self):
        with mock.patch("app.osn.exam.choose_exam", return_value=None), \
                mock.patch("app.osn.exam.run_exam") as run_exam:
            self.run_menu(["2", ""])
        run_exam.assert_not_called()

    def test_menu_3_topic_then_card(self):
        with mock.patch("app.osn.ask.show_card") as show:
            self.run_menu(["3", "1", "1", "", "", "", ""])
        show.assert_called_once()
        self.assertEqual(show.call_args[0][0].atom, MEMBRAN)

    def test_menu_5_runs_placement(self):
        with mock.patch("app.osn.placement.run", return_value=[]) as run:
            self.run_menu(["5", "", ""])
        run.assert_called_once()

    def test_no_mascot(self):
        with mock.patch("app.mascot.celebration") as cheer:
            self.run_menu([""])
        cheer.assert_not_called()


class ProgressTest(Case):
    def test_counts_per_topic_scores_and_misconceptions(self):
        st = self.state()
        st["atoms"][MEMBRAN] = {"box": 3, "due": "2026-12-10"}
        st["atoms"][OSMOSIS] = {"box": 1, "due": "2026-12-04"}
        st["exams"].append({"id": "k_01", "date": "2026-12-01", "score": 3.6, "max": 4, "per_topic": {}})
        item = self.subj.items["demo.sel.osmosis.01"]
        wrong = next(l for l in "ABCD"[:len(item.options)] if l != item.answer
                     and item.options["ABCD".index(l)].get("misconception"))
        attempts.record(self.profile, TODAY, item=item.id, item_version="v", competency="osn-demo",
                        subcompetency="sel", context="osn.review", score={}, grader="g", response=wrong,
                        atoms={OSMOSIS: WRONG})
        out = self.run_menu(["4", "", ""])
        self.assertIn("Sel dan membran", out)
        self.assertIn("mulai 2", out)
        self.assertIn("dikuasai 1", out)
        self.assertIn("dari 3", out)
        self.assertIn("3,6 dari 4", out)
        miscon = item.options["ABCD".index(wrong)]["misconception"]
        self.assertIn(miscon[:30], out.replace("\n", " "))


# ---- placement ----------------------------------------------------------------------------------------------

class PlacementTest(Case):
    def run_placement(self, answerer, preview=False, keys=None):
        keys = list(keys or [])
        with mock.patch("app.osn.ask.ask_item", answerer), \
                mock.patch("app.ui.keys", lambda *a, **k: keys.pop(0) if keys else ""), console.capture() as out:
            seeded = placement.run(self.ctx(preview))
        self.out = out.get()
        return seeded

    def test_two_questions_per_topic_from_highest_weight_atoms(self):
        answerer = Answerer()
        self.run_placement(answerer)
        self.assertEqual(len(answerer.calls), 4)
        self.assertEqual(self.subj.items[answerer.calls[0]].atoms[0], MEMBRAN)  # weight 3 first
        self.assertTrue(all(self.subj.items[i].topic == "sel" for i in answerer.calls[:2]))
        self.assertTrue(all(self.subj.items[i].topic == "mol" for i in answerer.calls[2:]))

    def test_both_right_seeds_k_atoms_box_2_within_14_days(self):
        seeded = self.run_placement(Answerer())
        atoms = self.state()["atoms"]
        for a in (MEMBRAN, OSMOSIS, MASSA, MOL, KONS):
            self.assertIn(a, seeded)
            self.assertEqual(atoms[a]["box"], 2)
            due = date.fromisoformat(atoms[a]["due"])
            self.assertTrue(TODAY < due <= date(2026, 12, 17), atoms[a]["due"])
        self.assertNotIn(AKTIF, atoms)  # P atom: not seeded
        seeds = [e for e in attempts.read(self.profile) if e.get("type") == "seed"]
        self.assertTrue(seeds and all(e["store"] == "osn-demo" for e in seeds))

    def test_one_wrong_seeds_nothing_in_that_topic(self):
        seeded = self.run_placement(Answerer(wrong={2}))
        self.assertNotIn(MEMBRAN, seeded)
        self.assertNotIn(MEMBRAN, self.state()["atoms"])
        self.assertIn(MASSA, seeded)

    def test_answers_logged_as_placement_and_move_no_boxes(self):
        self.run_placement(Answerer(wrong={1, 2}))
        lines = [e for e in attempts.read(self.profile) if e.get("type") == "attempt"]
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(e["context"] == "osn.placement" for e in lines))
        self.assertTrue(all("schedule" not in e for e in lines))
        self.assertNotIn(MEMBRAN, self.state()["atoms"])

    def test_started_atom_not_overwritten(self):
        self.state()["atoms"][MEMBRAN] = {"box": 5, "due": "2027-01-10"}
        self.run_placement(Answerer())
        self.assertEqual(self.state()["atoms"][MEMBRAN]["box"], 5)

    def test_quit_after_topic_1_then_rerun_asks_only_the_rest(self):
        first = Answerer(quit_at=3)
        with self.assertRaises(QuitSession):
            self.run_placement(first)
        self.assertEqual(set(self.state()["placement"]), {"sel"})
        self.assertEqual(self.state()["atoms"][MEMBRAN]["box"], 2)  # topic 1's result kept
        saved = json.loads(self.profile.path.read_text(encoding="utf-8"))
        self.assertIn("sel", saved["osn"]["demo"]["placement"])
        second = Answerer()
        self.run_placement(second)
        self.assertEqual(len(second.calls), 2)
        self.assertTrue(all(self.subj.items[i].topic == "mol" for i in second.calls))
        self.assertEqual(set(self.state()["placement"]), {"sel", "mol"})

    def test_all_done_asks_nothing(self):
        self.run_placement(Answerer())
        again = Answerer()
        self.assertEqual(self.run_placement(again), [])
        self.assertEqual(again.calls, [])
        self.assertIn("sudah selesai", self.out)

    def test_preview_writes_nothing(self):
        before = copy.deepcopy(self.profile.data)
        seeded = self.run_placement(Answerer(), preview=True)
        self.assertTrue(seeded)
        self.assertEqual(self.profile.data, before)
        self.assertFalse(self.profile.path.exists())
        self.assertFalse(self.profile.attempts_path.exists())


class PreviewMenuTest(Case):
    def test_preview_menu_writes_nothing(self):
        before = copy.deepcopy(self.profile.data)
        with mock.patch("app.osn.ask.show_card"):
            self.run_menu(["4", "", "5", "", "", "3", "1", "1", "", "", "", ""], preview=True)
        self.assertEqual(self.profile.data, before)
        self.assertFalse(self.profile.path.exists())
        self.assertFalse(self.profile.attempts_path.exists())


# ---- class chooser and main routing -------------------------------------------------------------------------

class ChooserReleaseTest(unittest.TestCase):
    def run_chooser(self, keys, released=(), preview=False):
        with mock.patch.object(main, "console", console), \
                mock.patch.object(main.ui, "keys", side_effect=keys), \
                mock.patch.object(main.ui, "clear"), \
                mock.patch("app.osn.content.is_released", side_effect=lambda name, *a, **k: name in released), \
                console.capture() as out:
            result = main.choose_class(preview) if preview else main.choose_class()
        return result, out.get()

    def test_unreleased_no_preview_coming_soon(self):
        result, out = self.run_chooser(["3", "", "1"])
        self.assertEqual(result, "gtutor")
        self.assertIn("Coming soon", out)

    def test_unreleased_with_preview_opens(self):
        self.assertEqual(self.run_chooser(["3"], preview=True)[0], "biologi")

    def test_released_opens(self):
        result, out = self.run_chooser(["4"], released=("kimia",))
        self.assertEqual(result, "kimia")
        self.assertNotIn("Coming soon", out)

    def test_corrupt_syllabus_still_shows_chooser_and_starts_gtutor(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("biologi", "kimia"):
                (Path(tmp) / name).mkdir()
                (Path(tmp) / name / "syllabus.json").write_text("{not json", encoding="utf-8")
            profile = types.SimpleNamespace(save=lambda: None, is_new=False, data={}, name="anna")
            with mock.patch("app.osn.content.OSN_DIR", Path(tmp)), \
                    mock.patch.object(main.ui, "keys", side_effect=["3", "", "1"]), \
                    mock.patch.object(main.ui, "clear"), \
                    mock.patch.object(main, "choose_profile", return_value=profile), \
                    mock.patch.object(main, "load_settings", return_value={}), \
                    mock.patch.object(main, "load_content_cached", return_value=types.SimpleNamespace(problems=[])), \
                    mock.patch.object(main.ui, "lock_console", return_value=lambda: None), \
                    mock.patch.object(main.telemetry, "begin", return_value=None), \
                    mock.patch.object(main, "Audio") as audio, \
                    mock.patch.object(main, "sharing_allowed", return_value=False), \
                    mock.patch.object(main, "menu") as german_menu, \
                    mock.patch("app.osn.menu.run") as osn_run, console.capture():
                main.main([])
        audio.assert_called_once()
        german_menu.assert_called_once()
        osn_run.assert_not_called()


class MainRoutingTest(unittest.TestCase):
    def run_main(self, argv, chosen, profile):
        with mock.patch.object(main, "choose_class", return_value=chosen) as chooser, \
                mock.patch.object(main, "choose_profile", return_value=profile), \
                mock.patch.object(main, "load_settings", return_value={}), \
                mock.patch.object(main, "load_content_cached", return_value=types.SimpleNamespace(problems=[])), \
                mock.patch.object(main.ui, "lock_console", return_value=lambda: None), \
                mock.patch.object(main.telemetry, "begin", return_value=None), \
                mock.patch.object(main, "Audio") as audio, \
                mock.patch.object(main, "welcome") as welcome, \
                mock.patch.object(main.goals, "choose") as goals_choose, \
                mock.patch.object(main.placement, "run") as german_placement, \
                mock.patch.object(main, "sharing_allowed") as sharing, console.capture() as out:
            self.mocks = types.SimpleNamespace(chooser=chooser, audio=audio, welcome=welcome, goals=goals_choose,
                                               placement=german_placement, sharing=sharing)
            main.main(argv)
        self.out = out.get()

    def test_osn_preview_routes_to_osn_menu_without_audio(self):
        profile = types.SimpleNamespace(save=lambda: None, is_new=False, data={}, name="anna")
        with mock.patch("app.osn.menu.run") as osn_run:
            self.run_main(["--osn-preview"], "kimia", profile)
        self.mocks.chooser.assert_called_once_with(True)
        osn_run.assert_called_once_with("kimia", profile, {}, True)
        self.mocks.audio.assert_not_called()
        self.mocks.sharing.assert_not_called()
        self.assertNotIn("Tschüss", self.out)

    def test_new_profile_via_osn_skips_german_onboarding(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Profile(Path(tmp) / "budi.json", {"name": "budi"})
            profile.is_new = True
            keys = ["", ""]  # Enter on the menu leaves
            with mock.patch("app.osn.content.OSN_DIR", FIXTURES), \
                    mock.patch("app.ui.keys", lambda *a, **k: keys.pop(0)), \
                    mock.patch("app.ui.ask", return_value=""), mock.patch("app.ui.clear"):
                self.run_main([], "demo", profile)
        self.mocks.welcome.assert_not_called()
        self.mocks.goals.assert_not_called()
        self.mocks.placement.assert_not_called()
        self.mocks.audio.assert_not_called()


# ---- fix round 1 ----------------------------------------------------------------------------------------------

class SharedStateTest(Case):
    def test_preview_state_is_a_copy_with_defaults(self):
        self.state()["atoms"][MEMBRAN] = {"box": 3}
        before = copy.deepcopy(self.profile.data)
        st = schedule.state(self.profile, self.subj, preview=True)
        st["atoms"][MEMBRAN]["box"] = 7
        st["placement"] = {"sel": "done"}
        self.assertEqual(self.profile.data, before)
        self.assertEqual(set(st) >= {"atoms", "exam_date", "days", "exams"}, True)

    def test_preview_state_on_empty_profile_adds_nothing(self):
        self.profile.data.pop("osn")
        st = schedule.state(self.profile, self.subj, preview=True)
        self.assertEqual(st["atoms"], {})
        self.assertNotIn("osn", self.profile.data)

    def test_no_private_copies_left(self):
        for module in (menu, placement, exam):
            self.assertFalse(hasattr(module, "_state"), module.__name__)


class PlacementLevelRuleTest(Case):
    def test_item_with_an_atom_above_the_level_is_not_used(self):
        # leave only osmosis.02 (osmosis K + transport_aktif P) as a sel lesson question
        for item_id in ("demo.sel.membran.01", "demo.sel.membran.03", "demo.sel.osmosis.01"):
            self.subj.items[item_id].exam_only = True
        self.assertEqual(placement.questions(self.ctx(), self.subj.topics["sel"]), [])

    def test_k_only_items_still_used(self):
        chosen = placement.questions(self.ctx(), self.subj.topics["sel"])
        self.assertEqual([it.id for it in chosen], ["demo.sel.membran.01", "demo.sel.osmosis.01"])


class FmtScoreTest(unittest.TestCase):
    def test_public(self):
        self.assertEqual(exam.fmt_score(3.6), "3,6")
        self.assertEqual(exam.fmt_score(4), "4")


class ProfileScreenTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        Profile(self.dir / "anna.json", {"name": "Anna"}).save()
        p = mock.patch("app.profile.PROFILES_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)

    def screen(self, answers, **kw):
        answers = list(answers)
        with mock.patch.object(main.ui, "ask", side_effect=lambda prompt, *a, **k: (prompts.append(prompt), answers.pop(0))[1]), \
                console.capture() as out:
            prompts = []
            profile = main.choose_profile(None, **kw)
        return profile, out.get() + "\n".join(prompts)

    def test_german_screen_in_english(self):
        _, text = self.screen(["9", "1"])
        self.assertIn("Who's learning today?", text)
        self.assertIn("Press Enter to continue as Anna, or pick a number / type a new name:", text)
        self.assertIn("There's no number 9. Pick 1–1 or type a name.", text)

    def test_osn_screen_in_indonesian(self):
        _, text = self.screen(["9", "1"], texts=main.OSN_PROFILE_TEXTS)
        self.assertIn("Siapa yang belajar hari ini?", text)
        self.assertIn("Nomor 9 tidak ada", text)
        for english in ("Press Enter", "There's no number", "Who's learning", "Deutsch mit"):
            self.assertNotIn(english, text)

    def test_new_name_without_saving_writes_no_file(self):
        profile, _ = self.screen(["Budi"], texts=main.OSN_PROFILE_TEXTS, save_new=False)
        self.assertEqual(profile.name, "Budi")
        self.assertFalse(profile.path.exists())


class OsnRouteTest(unittest.TestCase):
    """main() with the real choose_profile on a temporary profiles folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_main(self, argv, chosen, typed, osn_run=None):
        typed = list(typed)
        with mock.patch("app.profile.PROFILES_DIR", self.dir), \
                mock.patch("app.config.ROOT", self.dir), \
                mock.patch.object(main, "choose_class", return_value=chosen), \
                mock.patch.object(main.ui, "ask", side_effect=lambda *a, **k: typed.pop(0)), \
                mock.patch.object(main, "load_settings", return_value={}), \
                mock.patch.object(main, "load_content_cached", return_value=types.SimpleNamespace(problems=[])), \
                mock.patch.object(main.ui, "lock_console", return_value=lambda: None), \
                mock.patch.object(main.telemetry, "begin", return_value=None) as begin, \
                mock.patch.object(main, "Audio") as audio, \
                mock.patch("app.osn.menu.run", osn_run or mock.Mock()) as run, console.capture() as out:
            main.main(argv)
        self.out = out.get()
        return begin, run

    def test_preview_new_name_writes_nothing_and_no_telemetry(self):
        begin, run = self.run_main(["--osn-preview"], "kimia", ["Budi"])
        run.assert_called_once()
        begin.assert_not_called()
        self.assertEqual(list(self.dir.glob("*.json")), [])

    def test_not_preview_starts_telemetry(self):
        begin, _ = self.run_main([], "kimia", ["Budi"])
        begin.assert_called_once()

    def test_new_profile_via_osn_marked_osn_first(self):
        self.run_main([], "kimia", ["Budi"])
        saved = json.loads((self.dir / "budi.json").read_text(encoding="utf-8"))
        self.assertTrue(saved.get("osn_first"))

    def test_existing_profile_via_osn_not_marked(self):
        Profile(self.dir / "anna.json", {"name": "Anna"}).save()
        self.run_main([], "kimia", ["Anna"])
        saved = json.loads((self.dir / "anna.json").read_text(encoding="utf-8"))
        self.assertNotIn("osn_first", saved)

    def test_crash_note_in_indonesian(self):
        self.run_main([], "kimia", ["Budi"], osn_run=mock.Mock(side_effect=ZeroDivisionError("bug")))
        self.assertIn("Maaf", self.out)
        self.assertNotIn("Oops", self.out)
        self.assertIn("ZeroDivisionError", (self.dir / "data" / "crash.log").read_text(encoding="utf-8"))

    def test_german_crash_note_unchanged(self):
        with mock.patch("app.config.ROOT", self.dir), console.capture() as out:
            try:
                raise ZeroDivisionError("bug")
            except ZeroDivisionError:
                main.crash_note()
        self.assertIn("Oops, something went wrong and the app has to stop. Your progress is saved.", out.get())


class GermanAfterOsnTest(unittest.TestCase):
    def ctx(self, data, is_new=False):
        profile = Profile(Path(tempfile.gettempdir()) / "unused.json", data)
        profile.is_new = is_new
        return types.SimpleNamespace(profile=profile, settings={}, audio=None)

    def test_osn_first_profile_gets_german_welcome_once(self):
        ctx = self.ctx({"name": "Budi", "osn_first": True})
        with mock.patch.object(main, "welcome", side_effect=RuntimeError("welcome")) as welcome, \
                mock.patch.object(main.goals, "choose", side_effect=RuntimeError("goals")):
            with self.assertRaises(RuntimeError):
                main.menu(ctx)
        welcome.assert_called_once()
        self.assertNotIn("osn_first", ctx.profile.data)

    def test_existing_profile_no_welcome(self):
        ctx = self.ctx({"name": "Anna"})
        with mock.patch.object(main, "welcome") as welcome, \
                mock.patch.object(main.goals, "choose", side_effect=RuntimeError("goals")):
            with self.assertRaises(RuntimeError):
                main.menu(ctx)
        welcome.assert_not_called()


if __name__ == "__main__":
    unittest.main()
