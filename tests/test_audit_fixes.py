"""Audit bugs: a quit after grading keeps the grade, old challenges, the menu after a night, "²",
the exam text, and grammar endings."""
import random
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

from app import attempts, duel, exam_practice, genders, goals, grammar, main, reading, resume, verbs, warmup
from app.content import Verb, Word
from app.ui import QuitSession, console
from tests.test_exams import RAW
from tests.test_flows import TODAY, make_ctx


def quit_now(*args, **kwargs):
    raise QuitSession


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        for target, value in (("app.ui.clear", lambda: None), ("app.ui.keys", lambda *a, **k: ""),
                              ("app.sfx.play", lambda *a: None), ("app.warmup.hear", lambda *a, **k: None),
                              ("app.verbs.hear", lambda *a, **k: None), ("app.genders.hear", lambda *a, **k: None),
                              ("app.grammar.hear", lambda *a, **k: None)):
            self.patch(target, value)

    def patch(self, target, value):
        patcher = mock.patch(target, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def records(self, ctx):
        return [e for e in attempts.read(ctx.profile) if e["type"] == "attempt"]


class QuitOnAWrongAnswerScreen(Base):
    def warmup_quit(self, typed):
        ctx = make_ctx(self.tmp)
        for i in range(4):
            ctx.profile.data["vocab"][f"w{i}"] = {"box": 1, "due": TODAY.isoformat(), "seen": 1}
        ctx.settings.update(speak_chance=0)
        self.patch("app.warmup.show_card", lambda *a: None)
        with mock.patch("app.ui.ask_answer", lambda prompt: typed), \
                mock.patch("app.warmup._listen_options", quit_now), console.capture():
            with self.assertRaises(QuitSession):
                warmup.run_warmup(ctx)
        return ctx

    def test_warmup_miss_is_saved_and_not_asked_again_as_fresh(self):
        ctx = self.warmup_quit("zzz")
        (event,) = self.records(ctx)
        wid = event["item"]
        self.assertEqual((event["counted"], ctx.profile.data["vocab"][wid].get("wrong")), ("wrong", 1))
        self.assertEqual(ctx.profile.day(TODAY)["words"], 1)
        mark = resume.part(ctx, "warmup")
        self.assertNotIn(wid, [w for w, _ in mark["queue"]])
        self.assertEqual(mark["not_yet"], [wid])
        asked = []

        def quiz(ctx, word, direction, second_chance=False):
            asked.append((word.id, second_chance))
            return "correct"

        with mock.patch("app.warmup.quiz", quiz), console.capture():
            warmup.run_warmup(ctx)
        self.assertNotIn((wid, False), asked)  # only as a practice repeat
        self.assertEqual(ctx.profile.day(TODAY)["words"], mark["queue_total"])

    def test_warmup_skip_is_saved_and_kept_for_the_repeats(self):
        ctx = self.warmup_quit("")
        first = self.records(ctx)[0]
        self.assertEqual(first["counted"], "wrong")
        self.assertEqual(resume.part(ctx, "warmup")["not_yet"], [first["item"]])  # for the repeats at the end
        with mock.patch("app.ui.ask_answer", lambda prompt: ""), \
                mock.patch("app.warmup._listen_options", quit_now), console.capture():
            with self.assertRaises(QuitSession):
                warmup.run_warmup(ctx)
        self.assertEqual(len(self.records(ctx)), 2)

    def extras(self, ctx, run, store, key, typed):
        resume.set_part(ctx, "extras", {})
        with mock.patch("app.ui.ask_answer", lambda prompt: typed), mock.patch("app.ui.timed_keys", quit_now), \
                console.capture():
            with self.assertRaises(QuitSession):
                run(ctx, True)
        (event,) = self.records(ctx)
        self.assertEqual(event["score"].get("label", event["score"].get("correct")),
                         "wrong" if store == "verbs" else False)
        self.assertEqual(resume.part(ctx, "extras")[store], [])
        day = ctx.profile.day(TODAY)
        self.assertEqual((day[store], day.get(f"{store}_right", 0)), (1, 0))

    def test_verb_miss_is_saved(self):
        ctx = make_ctx(self.tmp)
        ctx.content.verbs = {"gehen": Verb("gehen", "go", "ging", "ist gegangen")}
        ctx.profile.data["verbs"]["gehen|past"] = {"box": 2, "seen": 2, "due": TODAY.isoformat()}
        with mock.patch("app.verbs.plan", lambda *a: ["gehen|past"]), mock.patch("app.verbs.read_hits", lambda *a: []):
            self.extras(ctx, verbs.run_verbs, "verbs", "gehen|past", "zzz")
        self.assertEqual(ctx.profile.data["verbs"]["gehen|past"]["wrong"], 1)

    def test_gender_miss_is_saved(self):
        ctx = make_ctx(self.tmp)
        with mock.patch("app.genders.plan", lambda *a: ["w0"]):
            self.extras(ctx, genders.run_genders, "genders", "w0", "der")
        self.assertEqual(ctx.profile.data["genders"]["w0"]["wrong"], 1)

    def test_grammar_miss_is_saved(self):
        ctx = make_ctx(self.tmp)
        item = grammar.Item("ending", "ein neuer Hund", "ein neu___ Hund", "er", full="neuer", source="w0")
        with mock.patch("app.grammar.make_items", lambda *a: [item]):
            self.extras(ctx, grammar.run_grammar, "grammar", item, "en")


class OldChallenges(unittest.TestCase):
    def test_a_challenge_can_be_graded_with_or_without_the_bank(self):
        word = Word(id="w", bank="daily", de="das Haus", en=["house"], pos="noun", rank=1)
        new = duel._compact([{"direction": "en2de", "word": duel.word_data(word)}])[0]
        old = {"direction": "en2de", "word": {"id": "w", "de": "das Haus", "en": ["house"], "pos": "noun"}}
        self.assertEqual(new["word"]["bank"], "daily")
        for question in (new, old):
            self.assertEqual(duel.grade(question, "das Haus"), "correct")


class MenuAfterANight(Base):
    def test_the_banner_shows_today(self):
        ctx = make_ctx(self.tmp)
        ctx.profile.data["target"] = "A2"
        ctx.presence = None
        tomorrow = TODAY + timedelta(days=1)
        seen = []

        class Tomorrow(main.date):
            @classmethod
            def today(cls):
                return tomorrow

        with mock.patch("app.main.date", Tomorrow), mock.patch("app.main.welcome", lambda ctx: None), \
                mock.patch("app.main.facts", lambda ctx: seen.append(ctx.today) or []), \
                mock.patch("app.main.banner", lambda *a, **k: ""), mock.patch("app.ui.ask", quit_now), \
                console.capture():
            with self.assertRaises(QuitSession):
                main.menu(ctx)
        self.assertEqual(seen, [tomorrow])


class SuperscriptDigits(Base):
    def typed(self, *answers):
        it = iter(answers)
        return mock.patch("app.ui.ask", lambda *a, **k: next(it))

    def test_name_chooser(self):
        with self.typed("²"), mock.patch("app.main.Profile.list_all", lambda damaged: []), \
                mock.patch("app.main.open_profile", lambda name, *a: name), console.capture():
            self.assertEqual(main.choose_profile(None), "²")

    def test_book_number(self):
        ctx = make_ctx(self.tmp)
        with self.typed("²", ""), console.capture():
            self.assertEqual(reading.choose_book(ctx), "")

    def test_topics(self):
        ctx = make_ctx(self.tmp)
        with self.typed("² 1"), console.capture():
            goals.choose(ctx)
        self.assertEqual(ctx.profile.data["topics"], goals.TOPICS[:1] if isinstance(goals.TOPICS, list)
                         else list(goals.TOPICS)[:1])


class WritingExamQuit(Base):
    def test_the_text_is_kept_when_quitting_at_the_self_check(self):
        import json
        from pathlib import Path
        from app import exams
        ctx = make_ctx(self.tmp)
        folder = Path(self.tmp) / "exams"
        folder.mkdir()
        (folder / "t.json").write_text(json.dumps(RAW), encoding="utf-8")
        exam = exams.load_exams(folder)[0][0]
        part = next(p for p in exam.parts if p.skill == "writing")
        text = "Liebe Anna, ich komme."
        with mock.patch("app.ui.ask_multiline", lambda prompt: text), mock.patch("app.ui.side_by_side", lambda *a: None), \
                mock.patch("app.writing_check.check", lambda *a: mock.Mock(points_found=[], checks=[])), \
                mock.patch("app.ui.keys", quit_now), console.capture():
            with self.assertRaises(QuitSession):
                exam_practice.writing(ctx, exam, part)
        (event,) = self.records(ctx)
        self.assertEqual((event["response"], event["score"]), (text, attempts.no_response("not graded")))
        self.assertNotIn(part.id, exam_practice.progress(ctx).get(exam.id, {}))  # not done: it comes again


class Endings(unittest.TestCase):
    def test_an_opening_quote_stays_in_front(self):
        (item,) = grammar.ending_items("Er rief: „junger Mann!", {"jung"})
        self.assertEqual((item.shown, item.answer), ("Er rief: „jung___ Mann!", "er"))

    def test_adjectives_with_umlauts_and_sharp_s(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx = make_ctx(tmp.name)
        for i, (adj, sentence, stem) in enumerate((("schön", "Das ist ein schönes Haus.", "schön___"),
                                                    ("groß", "Er hat einen großen Hund.", "groß___"))):
            ctx.content.words = {
                "a": Word(id="a", bank="daily", de=adj, en=["x"], pos="adj"),
                "n": Word(id="n", bank="daily", de="das Ding", en=["x"], pos="noun", example_de=sentence)}
            ctx.profile.data["vocab"] = {"n": {"box": 1}}
            ctx.rng = random.Random(i)
            items = [x for x in grammar.make_items(ctx, 3, ["ending"]) if x.kind == "ending"]
            self.assertEqual(len(items), 1, adj)
            self.assertIn(stem, items[0].shown)
            self.assertEqual(grammar.check(items[0], items[0].answer)[0], "correct")

    def test_verbs_and_adverbs_are_not_adjectives(self):
        adjectives = grammar.adjective_stems([Word(id=a, bank="daily", de=a, en=["x"], pos="adj")
                                              for a in ("heiß", "früh", "spät")])
        for sentence in ("Ich heiße Mia.", "Mein Onkel war früher Boxer.", "Er will später Pilot werden."):
            self.assertEqual(grammar.ending_items(sentence, adjectives), [], sentence)

    def test_the_whole_ending_is_asked_after_naechste(self):
        adjectives = grammar.adjective_stems([Word(id="n", bank="daily", de="nächste", en=["next"], pos="adj")])
        (item,) = grammar.ending_items("Das alte Kino wird nächstes Jahr abgerissen.", adjectives)
        self.assertEqual((item.shown, item.answer), ("Das alte Kino wird nächst___ Jahr abgerissen.", "es"))


if __name__ == "__main__":
    unittest.main()


class WindowsDeviceNames(unittest.TestCase):
    def test_a_kid_called_con_does_not_get_a_device_file_name(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from app import profile as profile_module
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(profile_module, "PROFILES_DIR", Path(folder)):
            for name in ("Con", "NUL", "com1", "Anna"):
                kid = profile_module.Profile.open_or_create(name)
                self.assertNotIn(kid.path.stem, profile_module._WINDOWS_DEVICES, name)
                self.assertEqual(kid.name, name)
            self.assertEqual(profile_module.Profile.open_or_create("Con").path.stem, "con_kid")


class BacklogFixes(unittest.TestCase):
    def test_voice_names_that_are_not_names_fall_back_to_the_default(self):
        import json, tempfile
        from pathlib import Path
        from unittest import mock
        from app import config
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.json"
            cfg.write_text(json.dumps({"voice": "../../evil", "zh_voice": "zh_CN-huayan-medium"}), encoding="utf-8")
            with mock.patch.object(config, "CONFIG_FILE", cfg):
                settings = config.load_settings()
        self.assertEqual(settings["voice"], config.DEFAULTS["voice"])
        self.assertEqual(settings["zh_voice"], "zh_CN-huayan-medium")

    def test_the_journal_is_cut_back_and_read_from_its_end(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from app import profile as profile_module
        with tempfile.TemporaryDirectory() as tmp:
            p = profile_module.Profile(Path(tmp) / "Kid.json", {})
            with mock.patch.object(profile_module, "JOURNAL_MAX_BYTES", 2000), mock.patch.object(profile_module, "JOURNAL_KEEP", 5):
                for n in range(60):
                    p.add_journal({"n": n, "text": "x" * 50})
            entries = p.read_journal(None)
            self.assertLess(len(entries), 60)
            self.assertEqual(entries[-1]["n"], 59)
            self.assertEqual([e["n"] for e in p.read_journal(3)], [57, 58, 59])

    def test_a_practice_miss_lowers_the_box_by_one(self):
        from datetime import date
        from app import srs
        s = {"box": 4, "due": "2026-02-01"}
        srs.apply_practice(s, "wrong", date(2026, 1, 10))
        self.assertEqual((s["box"], s["due"]), (3, "2026-01-11"))
        s = {"box": 1, "due": None}
        srs.apply_practice(s, "wrong", date(2026, 1, 10))
        self.assertEqual(s["box"], 1)


class WordPairs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx = make_ctx(tmp.name)
        words = {w.id: w for w in (
            Word(id="a", bank="daily", de="leihen", en=["to borrow", "to lend"], pos="verb", rank=10),
            Word(id="b", bank="daily", de="borgen", en=["to borrow"], pos="verb", rank=20),
            Word(id="c", bank="daily", de="mal", en=["just", "once"], pos="adv", rank=30,
                 example_de="Komm mal her.", example_en="Come here."),
            Word(id="d", bank="daily", de="Tisch", en=["table"], pos="noun", rank=40),
            Word(id="e", bank="daily", de="Fisch", en=["fish"], pos="noun", rank=50))}
        self.ctx.content.words.clear()
        self.ctx.content.words.update(words)
        self.w = words

    def test_confusable_is_a_word_with_the_same_english_meaning_else_a_look_alike(self):
        from app import warmup
        self.assertEqual(warmup.confusable(self.ctx, self.w["a"]).id, "b")
        self.assertIsNone(warmup.confusable(self.ctx, self.w["d"]))  # Tisch/Fisch: first letters differ

    def test_the_discrimination_card_grades_the_pick(self):
        from app import warmup
        self.ctx.rng.seed(3)
        shown = []
        with mock.patch("app.ui.keys", lambda options: shown.append(options) or next(k for k, v in options.items() if v == "leihen")), \
                mock.patch.object(warmup, "_result", lambda ctx, word, answer, check, *a: check.outcome), console.capture():
            self.assertEqual(warmup.discrimination_quiz(self.ctx, self.w["a"], self.w["b"]), "correct")
        with mock.patch("app.ui.keys", lambda options: next(k for k, v in options.items() if v == "borgen")), \
                mock.patch.object(warmup, "_result", lambda ctx, word, answer, check, *a: check.outcome), console.capture():
            self.assertEqual(warmup.discrimination_quiz(self.ctx, self.w["a"], self.w["b"]), "wrong")

    def test_a_short_particle_with_two_meanings_is_asked_in_its_sentence(self):
        from app import warmup
        self.assertTrue(warmup.ambiguous_prompt(self.w["c"]))
        self.assertFalse(warmup.ambiguous_prompt(self.w["d"]))


class ContentCache(unittest.TestCase):
    def test_second_load_comes_from_the_cache_and_a_changed_file_drops_it(self):
        from pathlib import Path
        from app import content
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "content.cache"
            first = content.load_content_cached(cache)
            self.assertTrue(cache.exists())
            with mock.patch.object(content, "load_content", side_effect=AssertionError("loaded again")):
                again = content.load_content_cached(cache)
            self.assertEqual(len(again.words), len(first.words))
            with mock.patch.object(content, "_content_key", return_value="changed"), \
                    mock.patch.object(content, "load_content", return_value=first) as load:
                content.load_content_cached(cache)
            load.assert_called_once()
            cache.write_bytes(b"not a pickle")
            self.assertEqual(len(content.load_content_cached(cache).words), len(first.words))  # damaged: a normal load
