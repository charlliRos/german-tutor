"""A gentle reminder page when a typed answer has foul language in it (2026-12-04, after a frustrated tester)."""
import unittest
from unittest import mock

from app import foul, ui
from app.ui import console


class FoulWords(unittest.TestCase):
    def test_swearing_in_english_german_and_indonesian_is_found(self):
        for text in ("fuck you", "FUCK", "fuuuck this", "motherfucker", "this is shit", "wtf", "bitch",
                     "Scheiße", "scheisse", "du Arschloch", "Hurensohn", "kontol", "dasar bangsat", "goblok lu"):
            self.assertTrue(foul.is_foul(text), text)

    def test_honest_answers_are_not_foul(self):
        # Real words that contain or look like swear words: dick (thick), Mist, Schicksal, Shitake, Anjing (dog).
        for text in ("she made it alittle bit to old", "dick", "der Mist", "das Schicksal", "Ich habe Hunger",
                     "anjing", "babi", "BSBS", "D", "3,5", "to fit", "the document", "Fichte", "assess",
                     "class", "Bastei", "shitake mushrooms", ""):
            self.assertFalse(foul.is_foul(text), text)


class Gibberish(unittest.TestCase):
    def test_keyboard_mashing_is_gibberish(self):
        for text in ("asdfgh", "sdfghj", "qwertz", "jjjjjj", "xxxx", "kjhgfd", "bcdfgh", "lkjhg lkjh"):
            self.assertTrue(foul.is_gibberish(text), text)

    def test_honest_answers_are_not_gibberish(self):
        # Short or misspelt tries, OSN answers (BSBS, a letter, a number), and real words.
        for text in ("sie hort auf dem kuche", "idk", "BSBS", "SSBB", "D", "3,5", "1.000", "der Hunt", "tv",
                     "Schnecke", "rhythm", "pfft", "hmm", "Strümpfe", "asdf", "the old man", ""):
            self.assertFalse(foul.is_gibberish(text), text)


class GentlePage(unittest.TestCase):
    def ask(self, typed, lang="en"):
        shown = []
        with mock.patch("app.ui._read", lambda *a, **k: typed), \
                mock.patch("app.ui.keys", lambda options, **k: shown.append(options) or ""), \
                console.capture() as out:
            value = ui.ask("German:", typed=True, lang=lang)
        return value, shown, out.get()

    def test_a_foul_answer_shows_the_page_then_counts_as_typed(self):
        value, shown, text = self.ask("fuck you")
        self.assertEqual(value, "fuck you")  # graded as usual (wrong), never punished
        self.assertEqual(len(shown), 1)
        self.assertIn("breath", text)
        self.assertIn(ui.DONT_KNOW, text)

    def test_the_osn_page_is_in_indonesian(self):
        _, shown, text = self.ask("anjir goblok", lang="id")
        self.assertEqual(len(shown), 1)
        self.assertIn("napas", text)

    def test_gibberish_shows_its_own_gentle_page(self):
        value, shown, text = self.ask("asdfghjkl")
        self.assertEqual(value, "asdfghjkl")
        self.assertEqual(len(shown), 1)
        self.assertIn("random", text)
        self.assertIn(ui.DONT_KNOW, text)

    def test_the_mascot_is_on_the_page_in_a_wide_window(self):
        with mock.patch.object(type(console), "width", new_callable=mock.PropertyMock, return_value=100):
            self.assertIn("(_)_)", self.ask("fuck you")[2])

    def test_a_normal_answer_shows_nothing(self):
        value, shown, _ = self.ask("der Hund")
        self.assertEqual((value, shown), ("der Hund", []))

    def test_only_typed_answers_are_checked(self):
        with mock.patch("app.ui._read", lambda *a, **k: "shit"), \
                mock.patch("app.ui.keys", side_effect=AssertionError("no page")), console.capture():
            self.assertEqual(ui.ask("Choose:"), "shit")


if __name__ == "__main__":
    unittest.main()
