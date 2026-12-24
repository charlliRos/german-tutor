"""The front page: choose GTutor, OSN Biologi or OSN Kimia (here unreleased: coming soon)."""
import io
import types
import unittest
from unittest import mock

from rich.console import Console

from app import main
from app.ui import QuitSession


class ChooseClassTest(unittest.TestCase):
    def run_chooser(self, keys):
        out = io.StringIO()
        with mock.patch.object(main, "console", Console(file=out, width=100)), \
                mock.patch.object(main.ui, "keys", side_effect=keys) as pressed, \
                mock.patch.object(main.osn_content, "is_released", return_value=False):
            result = main.choose_class()
        return result, out.getvalue(), pressed

    def test_enter_picks_gtutor(self):
        self.assertEqual(self.run_chooser([""])[0], "gtutor")

    def test_one_picks_gtutor(self):
        self.assertEqual(self.run_chooser(["1"])[0], "gtutor")

    def test_two_picks_chinese(self):
        result, printed, _ = self.run_chooser(["2"])
        self.assertEqual(result, "chinese")
        self.assertIn("Chinese", printed)

    def test_osn_shows_coming_soon_then_back(self):
        result, printed, pressed = self.run_chooser(["3", "", "4", "", "1"])
        self.assertEqual(result, "gtutor")
        self.assertIn("OSN Biologi", printed)
        self.assertIn("OSN Kimia", printed)
        self.assertIn("Coming soon", printed)
        self.assertEqual(pressed.call_count, 5)

    def test_screen_cleared_before_each_screen(self):
        with mock.patch.object(main.ui, "clear") as clear:
            self.run_chooser(["3", "", "1"])
        self.assertEqual(clear.call_count, 3)  # chooser, coming soon, chooser again

    def test_hint_names_each_class_once(self):
        _, _, pressed = self.run_chooser([""])
        hint = pressed.call_args.kwargs["hint"]
        self.assertEqual(hint.count("GTutor"), 1)
        self.assertIn("Enter/1", hint)

    def test_quit_raises(self):
        with self.assertRaises(QuitSession):
            self.run_chooser(QuitSession)


class MainSkipsChooserTest(unittest.TestCase):
    def run_main(self, argv):
        with mock.patch.object(main, "choose_class") as chooser, \
                mock.patch.object(main, "choose_profile", side_effect=QuitSession), \
                mock.patch.object(main, "load_settings", return_value={}), \
                mock.patch.object(main, "load_content_cached", return_value=types.SimpleNamespace(problems=[])), \
                mock.patch.object(main.ui, "lock_console", return_value=lambda: None):
            main.main(argv)
        return chooser

    def test_profile_skips_chooser(self):
        self.run_main(["--profile", "Anna"]).assert_not_called()

    def test_plain_start_shows_chooser(self):
        self.run_main([]).assert_called_once()


if __name__ == "__main__":
    unittest.main()
