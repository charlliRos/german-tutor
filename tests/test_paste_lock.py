"""On Windows the clipboard is locked while a typed answer is read. The lock itself is checked on real Windows by
tools/check_paste_lock.py; here: when it is taken, and what happens to a paste made before the prompt."""
import contextlib
import io
import unittest
from unittest import mock

from rich.console import Console

from app import clipboard, ui


class TypedAnswers(unittest.TestCase):
    def setUp(self):
        self.out, self.events = io.StringIO(), []

        @contextlib.contextmanager
        def lock():
            self.events.append("locked")
            try:
                yield True
            finally:
                self.events.append("free")

        def read(editor, on_idle=None):
            self.events.append("read")
            return "Haus"

        for patch in (mock.patch.object(ui, "console", Console(file=self.out, force_terminal=True, theme=ui.THEME)),
                      mock.patch.object(ui.sys, "stdin", mock.Mock(isatty=lambda: True)),
                      mock.patch.object(clipboard, "locked_clipboard", lock),
                      mock.patch.object(ui, "_read_typed_posix", read),
                      mock.patch.object(ui, "_read_typed_windows", read),
                      mock.patch.object(ui, "flush_input", lambda: self.events.append("flushed"))):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, copied: str, waiting: str) -> int:
        before = ui.paste_count()
        with mock.patch.object(clipboard, "text", lambda: copied), mock.patch.object(ui, "waiting_text", lambda: waiting):
            self.assertEqual(ui._read_typed("?"), "Haus")
        return ui.paste_count() - before

    def test_the_clipboard_is_locked_while_the_answer_is_typed(self):
        self.assertEqual(self.ask("", ""), 0)
        self.assertEqual(self.events, ["locked", "read", "free"])

    def test_a_short_paste_made_before_the_prompt_is_thrown_away(self):
        self.assertEqual(self.ask("Haus\r\n", "Haus"), 1)
        self.assertEqual(self.events, ["locked", "flushed", "read", "free"])
        self.assertIn("No pasting", self.out.getvalue())

    def test_typing_ahead_is_kept(self):
        for copied, waiting in (("Baum", "Ha"), ("a", "Ha"), ("", "Ha"), ("Haus", "")):
            self.events.clear()
            self.assertEqual(self.ask(copied, waiting), 0, (copied, waiting))
            self.assertNotIn("flushed", self.events)


class Lock(unittest.TestCase):
    def test_a_lock_inside_a_lock_is_the_same_lock(self):
        """A Chinese pinyin answer locks and then asks through the German input, which locks again."""
        with mock.patch.object(clipboard, "_held", [True]), mock.patch.object(clipboard.os, "name", "posix"):
            with clipboard.locked_clipboard() as held:
                self.assertTrue(held)


if __name__ == "__main__":
    unittest.main()
