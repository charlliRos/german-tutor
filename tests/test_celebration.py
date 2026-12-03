"""The party page after the whole daily lesson."""
import io
import random
import unittest
from pathlib import Path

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


GOLDEN = Path(__file__).resolve().parent / "fixtures" / "celebration"


class GermanPageUnchanged(unittest.TestCase):
    """The German page, with colours, byte for byte as before the OSN cheers were added (fixed rng)."""

    def test_same_page_as_before(self):
        for width in (100, 60):
            console = Console(width=width, record=True, force_terminal=True, color_system="truecolor",
                              file=io.StringIO())
            console.print(celebration("Dorje", ["3 days in a row"], width=width, rng=random.Random(1)))
            self.assertEqual(console.export_text(styles=True),
                             (GOLDEN / f"german_{width}.txt").read_text(), width)


class IndonesianCheers(unittest.TestCase):
    def test_cheers_and_proud_line_replace_the_german(self):
        console = Console(width=100, record=True, force_terminal=False, file=io.StringIO())
        console.print(celebration("Dorje", ["Topik selesai"], width=100, rng=random.Random(1),
                                  cheers=[("Hebat!", "Kerja bagus!")], proud="Fritz & Pip bangga padamu!"))
        text = console.export_text()
        for part in ("Hebat!", "Kerja bagus!", "Dorje, Fritz & Pip bangga padamu!", "Topik selesai"):
            self.assertIn(part, text)
        self.assertNotIn("proud of you", text)
        self.assertFalse(any(de in text for de, _ in CHEERS))


if __name__ == "__main__":
    unittest.main()
