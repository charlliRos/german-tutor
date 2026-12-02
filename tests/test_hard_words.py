"""Words that keep slipping away (leeches), capital letters, and speaking from memory."""
import tempfile
import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest import mock

from app import attempts, srs, warmup
from app.answers import ALMOST, CORRECT, WRONG, check_german
from app.content import Word
from app.ui import console
from tests.test_flows import TODAY, make_ctx


class Parking(unittest.TestCase):
    def test_misses_never_park_a_word(self):
        state = srs.new_state()
        day = date(2026, 1, 1)
        for n in range(1, 13):
            srs.apply_result(state, WRONG, day)
            self.assertEqual(state["due"], (day + timedelta(days=1)).isoformat(), f"miss {n}")

    def test_misses_count_since_the_last_right_answer(self):
        state = srs.new_state()
        day = date(2026, 1, 1)
        for _ in range(3):
            srs.apply_result(state, WRONG, day)
        srs.apply_result(state, CORRECT, day)
        for _ in range(3):
            srs.apply_result(state, WRONG, day)
        self.assertEqual((state["wrong"], state["misses"], srs.is_leech(state)), (6, 3, False))
        srs.apply_result(state, WRONG, day)
        self.assertTrue(srs.is_leech(state))

    def test_a_slip_on_a_well_known_word_drops_two_boxes(self):
        for box, expected in ((7, 5), (4, 2), (3, 1), (1, 1)):
            state = {"box": box, "wrong": 0, "right": 9, "seen": 9, "last": None, "due": None}
            srs.apply_result(state, WRONG, date(2026, 1, 1))
            self.assertEqual((state["box"], state["due"]), (expected, "2026-01-02"), box)

    def test_leech(self):
        self.assertTrue(srs.is_leech({"wrong": 4, "box": 1}))  # older profiles: lifetime misses
        self.assertFalse(srs.is_leech({"wrong": 3, "box": 1}))
        self.assertFalse(srs.is_leech({"wrong": 9, "misses": 2, "box": 1}))
        self.assertFalse(srs.is_leech({"wrong": 9, "box": 3}))  # learned in the end: not a leech any more


class Capitals(unittest.TestCase):
    hund = Word("n1", "daily", "der Hund", ["dog"], "noun")

    def test_lowercase_noun_is_almost_with_the_reason(self):
        check = check_german("der hund", self.hund)
        self.assertEqual(check.outcome, ALMOST)
        self.assertIn("capital", check.message)
        self.assertEqual(check_german("der Hund", self.hund).outcome, CORRECT)
        self.assertEqual(check_german("DER HUND", self.hund).outcome, CORRECT)

    def test_a_synonym_is_judged_on_capitals_too(self):
        """As de-tutor's key: another word's German counts as written, with its first letter capital or small,
        or ALL CAPS; other capitals are a slip."""
        handy = Word("n2", "daily", "das Handy", ["mobile phone"], "noun")
        mobil = Word("n3", "daily", "das Mobiltelefon", ["mobile phone"], "noun")
        ctx = SimpleNamespace(content=SimpleNamespace(words={"n2": handy, "n3": mobil}))

        def check(typed):
            return warmup._synonym_check(ctx, typed, handy, check_german(typed, handy))

        for typed in ("das Mobiltelefon", "Das Mobiltelefon", "DAS MOBILTELEFON"):
            self.assertEqual(check(typed).outcome, CORRECT, typed)
        for typed in ("das mobiltelefon", "das MobilTelefon"):
            self.assertEqual(check(typed).outcome, ALMOST, typed)

    def test_a_synonym_may_start_with_a_small_letter_like_the_word_itself(self):
        bald = Word("p1", "daily", "Bis bald.", ["see you"], "phrase")
        spaeter = Word("p2", "daily", "Bis später.", ["see you"], "phrase")
        ctx = SimpleNamespace(content=SimpleNamespace(words={"p1": bald, "p2": spaeter}))
        for typed in ("bis später.", "Bis später.", "bis spaeter"):
            got = warmup._synonym_check(ctx, typed, bald, check_german(typed, bald))
            self.assertEqual(got.outcome, CORRECT, typed)


class LeechInTheWarmup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx = make_ctx(tmp.name)
        self.word = Word("w1", "daily", "die Brücke", ["bridge"], "noun", example_de="Die Brücke ist alt.",
                         example_en="The bridge is old.")

    def test_a_leech_gets_the_sentence_cue(self):
        self.ctx.profile.data["vocab"]["w1"] = {"box": 1, "wrong": 5, "due": TODAY.isoformat()}
        with mock.patch("app.warmup.gap_quiz", return_value=CORRECT) as gap, \
                mock.patch("app.warmup.quiz", return_value=CORRECT) as quiz:
            warmup.ask_word(self.ctx, self.word, "review")
        gap.assert_called_once()
        quiz.assert_not_called()

    def test_the_memory_hook_is_asked_once_and_shown_on_the_card(self):
        with mock.patch("app.ui.ask", return_value="Brücke: a brick bridge") as ask, console.capture():
            warmup.ask_hook(self.ctx, self.word)
            warmup.ask_hook(self.ctx, self.word)
        self.assertEqual(ask.call_count, 1)
        with console.capture() as out:
            console.print(warmup.word_details(self.word, warmup.hook_for(self.ctx, self.word)))
        self.assertIn("a brick bridge", out.get())


class SayBeforeSee(unittest.TestCase):
    def test_the_german_is_hidden_until_after_speaking(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx = make_ctx(tmp.name)
        word = Word("w1", "daily", "die Brücke", ["bridge"], "noun")
        calls = []
        with console.capture() as capture:
            with mock.patch("app.warmup.speak_and_compare", lambda ctx, text, **kw: calls.append(kw) or True):
                warmup.read_aloud(ctx, word)
        self.assertEqual(calls, [{"must_say": True, "reveal": True}])  # the German is shown after speaking
        self.assertIn("bridge", capture.get())
        self.assertNotIn("Brücke", capture.get())  # read_aloud itself never shows the German


if __name__ == "__main__":
    unittest.main()


class ProveIt(unittest.TestCase):
    def setUp(self):
        from app.content import Book, Unit
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx = make_ctx(tmp.name)
        unit = Unit(n=1, de="Der Hund schläft im Garten.", en="The dog sleeps in the garden.", part=1,
                    sentence_pairs=[("Der Hund schläft im Garten.", "The dog sleeps in the garden.")])
        self.book = Book(id="b", title="B", author="", year=2026, level="A1", intro_en="", units=[unit], total_parts=1)
        self.unit = unit

    def prove(self, typed):
        from app import reading
        with mock.patch("app.ui.ask_answer", return_value=typed), mock.patch("app.ui.keys", return_value=""), \
                mock.patch("app.ui.clear"), console.capture():
            return reading.prove_it(self.ctx, self.book, self.unit, about="e123")

    def test_a_right_sentence_passes_and_is_linked_to_the_self_grade(self):
        self.assertTrue(self.prove("Der Hund schläft im Garten."))
        (event,) = [e for e in attempts.read(self.ctx.profile) if e.get("context") == "prove"]
        self.assertEqual((event["about"], event["score"]["points"], event["grader"]), ("e123", 100, attempts.DICTATION_GRADER))

    def test_a_miss_brings_the_paragraph_back(self):
        self.ctx.profile.data["paragraph_reviews"]["b:1"] = {"sessions_left": 0, "due_days": []}
        self.assertFalse(self.prove("Die Katze isst."))
        self.assertEqual(self.ctx.profile.data["paragraph_reviews"]["b:1"]["sessions_left"], 1)

    def test_a_miss_on_a_new_paragraph_adds_a_session_later(self):
        self.assertFalse(self.prove("Die Katze isst."))
        self.assertTrue(self.ctx.profile.book_state("b")["prove_missed"])


class ProfileBackup(unittest.TestCase):
    def test_a_damaged_profile_comes_back_from_the_daily_backup(self):
        from app.profile import Profile
        with tempfile.TemporaryDirectory() as tmp:
            from pathlib import Path
            path = Path(tmp) / "kid.json"
            p = Profile(path, {"name": "Kid"})
            p.save()  # first file
            p.data["marker"] = 1
            p.save()  # backs up the first file (no .bak yet)
            self.assertTrue(path.with_suffix(".bak").exists())
            path.write_text('{"name": "Ki', encoding="utf-8")  # a power cut in the middle of a write
            with mock.patch("builtins.print"):
                back = Profile.load(path)
            self.assertEqual(back.data["name"], "Kid")
            self.assertTrue(back.restored)
            self.assertTrue(path.with_suffix(".damaged").exists())
            self.assertEqual(Profile.load(path).data["name"], "Kid")  # and the file is healthy again

    def test_without_a_backup_the_error_stays(self):
        import json
        from pathlib import Path
        from app.profile import Profile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kid.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                Profile.load(path)


class BrokenConfig(unittest.TestCase):
    def test_a_typo_in_config_json_falls_back_to_the_standard_settings(self):
        from pathlib import Path
        from app import config
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "config.json"
            bad.write_text('{\n "session_minutes": 30\n "voice": "x"\n}', encoding="utf-8")  # a comma is missing
            with mock.patch.object(config, "CONFIG_FILE", bad), mock.patch("sys.stderr"):
                self.assertEqual(config.load_settings()["session_minutes"], config.DEFAULTS["session_minutes"])
            bad.write_text('{"session_minutes": 30}', encoding="utf-8")
            with mock.patch.object(config, "CONFIG_FILE", bad):
                self.assertEqual(config.load_settings()["session_minutes"], 30)


class HousekeepingFiles(unittest.TestCase):
    def test_a_profile_file_is_private_to_the_user(self):
        import os
        import stat
        from pathlib import Path
        from app.profile import Profile
        if os.name != "posix":
            self.skipTest("file modes are a POSIX thing")
        with tempfile.TemporaryDirectory() as tmp:
            p = Profile(Path(tmp) / "p" / "kid.json", {"name": "Kid"})
            p.save()
            self.assertEqual(stat.S_IMODE(p.path.stat().st_mode), 0o600)

    def test_the_crash_log_keeps_one_older_copy_and_never_grows_for_ever(self):
        from pathlib import Path
        from app import main
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "data" / "crash.log"
            log.parent.mkdir()
            log.write_text("x" * (main.CRASH_LOG_MAX + 1), encoding="utf-8")
            with mock.patch("app.config.ROOT", Path(tmp)), console.capture():
                try:
                    raise ValueError("boom")
                except ValueError:
                    main.crash_note()
            self.assertTrue(log.with_suffix(".log.1").exists())
            self.assertIn("boom", log.read_text(encoding="utf-8"))
            self.assertLess(log.stat().st_size, 5000)
