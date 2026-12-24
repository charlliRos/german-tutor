"""Gap cards from a writing task's model answer (app/phrasecards.py)."""
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

from app import phrasecards
from app.ui import console
from tests.test_flows import TODAY, make_ctx

MODEL = ("Liebe Anna, vielen Dank für deine Einladung. Ich komme gern zu deiner Party. "
         "Kann ich etwas Salat mitbringen? Wir treffen uns am Samstag um acht Uhr. Bis bald! Dein Ben")


class PhraseCards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx = make_ctx(tmp.name)

    def test_three_sentences_become_cards_due_tomorrow(self):
        added = phrasecards.add_from_model(self.ctx.profile, TODAY, MODEL, "A2/schreiben_1")
        self.assertEqual(added, 3)
        self.assertEqual(phrasecards.due(self.ctx.profile, TODAY), [])
        self.assertEqual(len(phrasecards.due(self.ctx.profile, TODAY + timedelta(days=1))), 3)
        self.assertEqual(phrasecards.add_from_model(self.ctx.profile, TODAY, MODEL, "A2/schreiben_1"), 0)  # not twice

    def test_the_longest_later_word_is_blanked(self):
        blanked, form = phrasecards._blank("Wir treffen uns am Samstag.")
        self.assertEqual(form, "treffen")
        self.assertIn("____", blanked)

    def _run(self, right: bool, day: date):
        self.ctx.today = day
        card = phrasecards._cards(self.ctx.profile)
        answer = lambda prompt: next(iter(card.values()))["form"] if right else "falsch"
        with mock.patch("app.ui.ask_answer", answer), mock.patch("app.ui.keys", lambda options: ""), \
                mock.patch("app.ui.clear"), console.capture():
            return phrasecards.run_due(self.ctx)

    def test_right_twice_finishes_a_card_and_a_miss_brings_it_back_tomorrow(self):
        phrasecards.add_from_model(self.ctx.profile, TODAY, "Ich komme gern zu deiner Party heute.", "A2/x")
        day1 = TODAY + timedelta(days=1)
        self.assertEqual(self._run(False, day1), 1)
        card = next(iter(phrasecards._cards(self.ctx.profile).values()))
        self.assertEqual(card["due"], (day1 + timedelta(days=1)).isoformat())
        day2 = day1 + timedelta(days=1)
        self.assertEqual(self._run(True, day2), 1)
        card = next(iter(phrasecards._cards(self.ctx.profile).values()))
        self.assertEqual(card["due"], (day2 + timedelta(days=3)).isoformat())
        self.assertEqual(self._run(True, day2 + timedelta(days=3)), 1)
        self.assertEqual(phrasecards._cards(self.ctx.profile), {})


if __name__ == "__main__":
    unittest.main()
