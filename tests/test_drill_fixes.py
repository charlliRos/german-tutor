"""Verbs, grammar, placement and the first run: fixes from the drill bug hunt."""
import json
import tempfile
import unittest
from unittest import mock

from app import grammar, main, placement, verbs
from app.answers import ALMOST, WRONG
from app.content import Content, Verb, Word
from app.ui import QuitSession, console
from tests.test_flows import make_ctx
from tests.test_placement import ctx_with_bank


def sentence_ctx(tmp, sentences):
    ctx = make_ctx(tmp)
    words = {f"w{i}": Word(f"w{i}", "daily", f"das Wort{i}", ["x"], "noun", example_de=s, example_en="x")
             for i, s in enumerate(sentences)}
    ctx.content = Content(words, [])
    ctx.profile.data["vocab"] = {wid: {"box": 1} for wid in words}
    return ctx


class GrammarFillsIn(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def test_a_focus_kind_with_no_sentences_lets_the_others_fill_in(self):
        ctx = sentence_ctx(self.tmp, ["Ich fahre mit dem Bus.", "Er kommt aus der Schule.",
                                      "Wir gehen heute ins Kino."])  # no adjectives: no ending questions
        self.assertEqual(len(grammar.make_items(ctx, 3, focus=["ending"])), 3)

    def test_without_a_focus_a_missing_kind_doesnt_stop_the_rest(self):
        ctx = sentence_ctx(self.tmp, ["Ich fahre mit dem Bus.", "Er kommt aus der Schule.",
                                      "Sie liest das Buch heute."])
        self.assertEqual(len(grammar.make_items(ctx, 3)), 3)


class SameParticiple(unittest.TestCase):
    def test_gefallen_without_the_helper_is_almost_not_a_form_of_fallen(self):
        fallen = Verb("fallen", "to fall", "fiel", "ist gefallen")
        gefallen = Verb("gefallen", "to please", "gefiel", "hat gefallen")
        others = {"gefallen": "fallen", "ist gefallen": "fallen", "hat gefallen": "gefallen"}
        check = verbs.check_form("gefallen", gefallen, "perfect", "hat gefallen", others)
        self.assertEqual(check.outcome, ALMOST)
        self.assertIn("hat gefallen", check.message)
        check = verbs.check_form("hat gefallen", fallen, "perfect", "ist gefallen", others)
        self.assertEqual(check.outcome, ALMOST)  # the helper is sein
        self.assertIn("ist gefallen", check.message)


class FirstRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        patcher = mock.patch("app.ui.clear")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_quitting_during_the_placement_questions_keeps_the_level(self):
        ctx = ctx_with_bank(self.tmp)
        with mock.patch("app.ui.keys", lambda options: ""), \
                mock.patch("app.placement.ask", lambda ctx, word, *a: "correct" if word.rank <= 500 else "wrong"), \
                mock.patch("app.placement._probes", side_effect=QuitSession), console.capture():
            with self.assertRaises(QuitSession):
                placement.run(ctx)
        saved = json.loads(ctx.profile.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["placement"]["band"], "A1")
        self.assertTrue(any(s.get("seeded") for s in saved["vocab"].values()))

    def test_stopping_the_welcome_still_asks_about_german(self):
        ctx = make_ctx(self.tmp)
        ctx.profile.is_new = True
        ctx.profile.data["target"] = "A2"
        ctx.presence = None
        with mock.patch("app.main.welcome", side_effect=QuitSession), mock.patch("app.ui.keys", lambda o: "p"), \
                mock.patch("app.main.placement.run") as run, mock.patch("app.ui.ask", side_effect=QuitSession), \
                mock.patch("app.ui.start_clock"), console.capture():
            with self.assertRaises(QuitSession):
                main.menu(ctx)
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()


class QuoteBeforeTheArticle(unittest.TestCase):
    def test_the_hint_keeps_its_first_letter_after_an_opening_quote(self):
        from app.grammar import article_items
        self.assertEqual([i.shown for i in article_items("Er sagte: „Der Hund bellt laut.“")],
                         ["Er sagte: „D___ Hund bellt laut.“"])


class TesterFixes20261204(unittest.TestCase):
    """From the testers' answers on 2026-12-04: say which tense was typed, name a missing prefix, log the mic."""

    def test_perfect_or_present_typed_for_the_past_says_so(self):
        liegen = Verb("liegen", "to lie", "lag", "hat gelegen")
        check = verbs.check_form("hat gelegen", liegen, "past", "lag")
        self.assertEqual(check.outcome, WRONG)
        self.assertIn("perfect", check.message)
        self.assertIn("lag", check.message)
        kommen = Verb("kommen", "to come", "kam", "ist gekommen")
        for typed in ("kommt", "er kommt"):
            check = verbs.check_form(typed, kommen, "past", "kam")
            self.assertEqual(check.outcome, WRONG, typed)
            self.assertIn("present", check.message)
            self.assertIn("kam", check.message)
        fahren = Verb("fahren", "to drive", "fuhr", "ist gefahren")
        for typed in ("fährt", "fahrt"):
            self.assertIn("present", verbs.check_form(typed, fahren, "past", "fuhr").message, typed)

    def test_past_typed_for_the_perfect_says_so(self):
        kommen = Verb("kommen", "to come", "kam", "ist gekommen")
        check = verbs.check_form("kam", kommen, "perfect", "ist gekommen")
        self.assertEqual(check.outcome, WRONG)
        self.assertIn("simple past", check.message)
        self.assertIn("ist gekommen", check.message)

    def test_a_verb_without_its_prefix_is_almost(self):
        from app.answers import ALMOST, check_german
        from app.content import Word
        for de, typed, prefix in (("aufstehen", "stehen", "auf-"), ("abschneiden", "schneiden", "ab-"),
                                  ("sich umsehen", "sehen", "um-"), ("verstehen", "stehen", "ver-")):
            w = Word(id="t", bank="daily", de=de, en=["x"], pos="verb")
            check = check_german(typed, w)
            self.assertEqual(check.outcome, ALMOST, typed)
            self.assertIn(de, check.message)
            self.assertIn(prefix, check.message)
        w = Word(id="t", bank="daily", de="aufstehen", en=["to get up"], pos="verb")
        self.assertEqual(check_german("gehen", w).outcome, WRONG)  # another verb is still wrong

    def test_the_mic_level_is_logged_on_every_speaking_turn(self):
        from app import speaking
        speaking._TURN.update(heard="hallo", peak=0.31)
        self.assertEqual(speaking.take_diagnostics(True), {"mic_peak": 0.31})
        speaking._TURN.update(heard="die", peak=0.05)
        self.assertEqual(speaking.take_diagnostics(False), {"heard_as": "die", "mic_peak": 0.05})
        self.assertEqual(speaking.take_diagnostics(True), {})  # nothing recorded: nothing to log
