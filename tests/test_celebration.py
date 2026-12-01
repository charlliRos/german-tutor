"""The party page after the whole daily lesson."""
import random
import unittest

from rich.console import Console

from app.mascot import CHEERS, celebration


def render(width, seed=1):
    console = Console(width=width, record=True, force_terminal=False)
    console.print(celebration("Dorje", ["3 days in a row"], width=width, rng=random.Random(seed)))
    return console.export_text()


class Celebration(unittest.TestCase):
    def test_names_the_kid_and_cheers_in_german_and_english(self):
        text = render(100)
        self.assertIn("Dorje", text)
        self.assertIn("3 days in a row", text)
        self.assertTrue(any(de in text and en in text for de, en in CHEERS))

    def test_has_the_dog_and_the_bird_in_a_wide_window_but_fits_a_narrow_one(self):
        self.assertIn('(\\,------', render(100))
        narrow = render(60)
        self.assertNotIn('(\\,------', narrow)
        self.assertTrue(all(len(line) <= 60 for line in narrow.splitlines()))

    def test_every_cheer_fits_the_window(self):
        for seed in range(30):
            self.assertTrue(all(len(line) <= 80 for line in render(80, seed).splitlines()))


if __name__ == "__main__":
    unittest.main()
