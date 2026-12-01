"""The 'again until it sticks' rounds end: at most 5 rounds and about 10 minutes, then a closing screen."""
import random
import unittest
from types import SimpleNamespace
from unittest import mock

from app import repeats
from app.ui import console


def make_ctx():
    return SimpleNamespace(rng=random.Random(1), step="", repeat_seconds=0.0)


class RepeatLimits(unittest.TestCase):
    def run_rounds(self, ctx, items, ask):
        with mock.patch("app.ui.keys", return_value=""), mock.patch("app.ui.clear"), console.capture() as out:
            left = repeats.run(ctx, items, ask, str)
        return left, out.get()

    def test_ends_after_five_rounds_and_lists_what_is_left(self):
        rounds = []
        left, text = self.run_rounds(make_ctx(), ["a", "b"], lambda item, r, i, n: rounds.append(r) and False)
        self.assertEqual(max(rounds), repeats.MAX_ROUNDS)
        self.assertEqual(sorted(left), ["a", "b"])
        self.assertIn("Enough repeating", text)

    def test_stops_when_everything_sticks(self):
        left, text = self.run_rounds(make_ctx(), ["a", "b"], lambda item, r, i, n: r >= 2 or item == "a")
        self.assertEqual(left, [])
        self.assertNotIn("Enough repeating", text)

    def test_ten_minutes_of_repeating_ends_the_rounds(self):
        ctx = make_ctx()
        asked = []

        def ask(item, r, i, n):
            asked.append(item)
            ctx.repeat_seconds = repeats.REPEAT_MINUTES * 60  # that answer took the last of the time
            return False
        left, text = self.run_rounds(ctx, ["a", "b", "c"], ask)
        self.assertEqual(len(asked), 1)
        self.assertEqual(sorted(left), ["a", "b", "c"])
        self.assertIn("Enough repeating", text)

    def test_time_already_used_up_means_no_rounds_at_all(self):
        ctx = make_ctx()
        ctx.repeat_seconds = repeats.REPEAT_MINUTES * 60
        asked = []
        left, _ = self.run_rounds(ctx, ["a"], lambda *a: asked.append(1) or True)
        self.assertEqual((asked, left), ([], ["a"]))

    def test_rounds_are_numbered_one_to_five(self):
        shown = []
        ctx = make_ctx()
        with mock.patch("app.ui.keys", return_value=""), mock.patch("app.ui.clear"), console.capture():
            repeats.run(ctx, ["a"], lambda item, r, i, n: shown.append(r) or False, str)
        self.assertEqual(shown, [1, 2, 3, 4, 5])


class RealLoop(unittest.TestCase):
    def test_a_gender_that_never_sticks_ends_after_five_rounds_with_the_answer_shown_from_round_three(self):
        import tempfile
        from tests.test_drills import Typed, make_ctx as drills_ctx
        from app import genders
        with tempfile.TemporaryDirectory() as tmp:
            ctx = drills_ctx(tmp, genders_per_day=1)
            wrong = [a for a in ("1", "2", "3") if a != "3"]  # "das Wort" is das: 1 and 2 are always wrong
            answers = [wrong[n % 2] for n in range(5)]
            with mock.patch("app.repeats.show_first") as peek, Typed(*answers) as typed:
                genders.repeat_genders(ctx, ["w0"])
            self.assertEqual(peek.call_count, 3)  # rounds 3, 4 and 5
            self.assertIn("Enough repeating", typed.capture.get())


if __name__ == "__main__":
    unittest.main()
