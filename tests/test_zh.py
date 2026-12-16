"""The Chinese class: typed pinyin, the word list, the daily lesson, tone practice."""
import io
import random
import tempfile
import types
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from rich.console import Console

from app import speaking, ui
from app.audio import Audio
from app.answers import ALMOST, CORRECT, WRONG
from app.profile import Profile
from app.zh import lesson, menu, pinyin, recordings, words

TODAY = date(2026, 12, 16)


class Pinyin(unittest.TestCase):
    def test_tone_numbers_and_marks_are_the_same_answer(self):
        for typed in ("ni3 hao3", "ni3hao3", "nǐ hǎo", "NI3 HAO3", "Nǐhǎo"):
            self.assertEqual(pinyin.check(typed, "ni3 hao3"), CORRECT, typed)

    def test_right_letters_wrong_or_missing_tones_is_almost(self):
        for typed in ("ni2 hao3", "ni hao", "ní hǎo", "ni3 hao"):
            self.assertEqual(pinyin.check(typed, "ni3 hao3"), ALMOST, typed)

    def test_wrong_letters_is_wrong(self):
        for typed in ("ni3 ha3", "", "3 3", "你好"):
            self.assertEqual(pinyin.check(typed, "ni3 hao3"), WRONG, typed)

    def test_the_tone_must_sit_on_the_right_syllable(self):
        self.assertEqual(pinyin.check("ma ma1", "ma1 ma5"), ALMOST)
        for typed in ("ma1 ma", "ma1 ma5", "ma1 ma0", "māma"):
            self.assertEqual(pinyin.check(typed, "ma1 ma5"), CORRECT, typed)

    def test_u_umlaut(self):
        for typed in ("nv3 er2", "nü3 er2", "nǚ ér", "nu:3 er2"):
            self.assertEqual(pinyin.check(typed, "nv3 er2"), CORRECT, typed)
        self.assertEqual(pinyin.check("nu3 er2", "nv3 er2"), WRONG)

    def test_erhua(self):
        for typed in ("wanr2", "wan2r", "wánr"):
            self.assertEqual(pinyin.check(typed, "wan2 r5"), CORRECT, typed)

    def test_marks(self):
        self.assertEqual(pinyin.marks("ni3 hao3"), "nǐ hǎo")
        self.assertEqual(pinyin.marks("dui4 bu5 qi3"), "duì bu qǐ")
        self.assertEqual(pinyin.marks("liu4 nv3 xue2 gou3 wan2 r5"), "liù nǚ xué gǒu wán r")

    def test_tones_as_said(self):
        self.assertEqual(pinyin.tone_answers("ni3 hao3", "你好"), {"33", "23"})
        self.assertEqual(pinyin.tone_answers("bu4 shi4", "不是"), {"44", "24"})
        self.assertEqual(pinyin.tone_answers("yi1 qi3", "一起"), {"13", "43"})
        self.assertEqual(pinyin.tone_answers("ma1 ma5", "妈妈"), {"15"})


class WordList(unittest.TestCase):
    def test_the_shipped_list(self):
        all_words = words.load()
        self.assertGreater(len(all_words), 2000)
        self.assertEqual(len({w.id for w in all_words}), len(all_words))
        for w in all_words:
            self.assertTrue(w.hanzi and w.en and w.level in (1, 2, 3), w.id)
            self.assertRegex(w.pinyin, r"^[a-z]+[1-5]( [a-z]+[1-5])*$", w.id)

    def test_every_starter_word_exists_and_comes_first(self):
        all_words = words.load()
        starters = words.starters()
        self.assertEqual([w.hanzi for w in all_words[:len(starters)]], starters)


class Lesson(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Profile(Path(folder.name) / "kid.json", {"name": "Kid", "days": {}, "words": {}})
        self.ctx = lesson.ZhContext({"zh_new_words": 3}, words.load(), self.profile, random.Random(1), TODAY,
                                    audio=types.SimpleNamespace(can_speak=False, can_record=False))
        quiet = mock.patch.object(ui, "console", Console(file=io.StringIO(), theme=ui.THEME))
        quiet.start()
        self.addCleanup(quiet.stop)
        for name in ("clear", "pause"):
            patch = mock.patch.object(ui, name)
            patch.start()
            self.addCleanup(patch.stop)

    def play(self, answer):
        """Run the lesson; `answer(word, kind, options)` gives what the kid types at each question."""
        def quiz(ctx, word, kind, heading):
            return answer(word, kind)
        with mock.patch.object(lesson, "ask", side_effect=quiz), \
                mock.patch.object(lesson, "show_card"), mock.patch.object(ui, "keys", return_value=""):
            lesson.run_lesson(self.ctx)

    def test_first_lesson_teaches_new_words_and_finishes_the_day(self):
        self.play(lambda word, kind: CORRECT)
        state = lesson.state(self.profile)
        self.assertEqual(len(state["words"]), 3)
        self.assertTrue(all(s["box"] == 1 for s in state["words"].values()))
        self.assertEqual(lesson.streak(self.profile, TODAY), 1)

    def test_a_miss_comes_back_and_only_the_first_answer_counts(self):
        asked = []

        def answer(word, kind):
            asked.append(word.id)
            return WRONG if asked.count(word.id) == 1 else CORRECT

        self.play(answer)
        self.assertEqual(len(asked), 6)
        self.assertTrue(all(s["box"] == 1 and s["wrong"] == 1 for s in lesson.state(self.profile)["words"].values()))

    def test_a_second_lesson_the_same_day_adds_no_new_words(self):
        self.play(lambda word, kind: CORRECT)
        self.play(lambda word, kind: CORRECT)
        self.assertEqual(len(lesson.state(self.profile)["words"]), 3)

    def test_due_words_come_back_the_next_day(self):
        self.play(lambda word, kind: CORRECT)
        self.ctx.today = TODAY + timedelta(days=1)
        asked = []
        self.play(lambda word, kind: asked.append(word.id) or CORRECT)
        self.assertEqual(len(asked), 6)  # 3 due + 3 new
        self.assertEqual(lesson.streak(self.profile, self.ctx.today), 2)

    def test_quit_keeps_what_was_answered(self):
        def answer(word, kind):
            if lesson.state(self.profile)["words"]:
                raise ui.QuitSession
            return CORRECT

        with self.assertRaises(ui.QuitSession):
            self.play(answer)
        self.assertEqual(len(lesson.state(Profile.load(self.profile.path))["words"]), 1)
        self.assertEqual(lesson.streak(self.profile, TODAY), 0)

    def test_every_question_kind_can_be_built_without_sound(self):
        for word in self.ctx.words[:60]:
            for box in range(6):
                self.assertIn(lesson.kind_for(self.ctx, word, box), ("meaning", "recall", "pinyin", "measure"))

    def test_choices_hold_the_answer_once(self):
        word = self.ctx.words[0]
        for field in ("en", "hanzi"):
            options = lesson.choices(self.ctx, word, field)
            self.assertEqual(len(options), 4)
            self.assertEqual(options.count(getattr(word, field)), 1)


if __name__ == "__main__":
    unittest.main()


class Menu(unittest.TestCase):
    def run_menu(self, keys, asked=(), audio=None):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        profile = Profile(Path(folder.name) / "kid.json", {"name": "Kid", "days": {}, "words": {}})
        audio = audio or types.SimpleNamespace(can_speak=False, can_record=False, problems=[])
        out = io.StringIO()
        with mock.patch.object(ui, "console", Console(file=out, width=100, theme=ui.THEME)), \
                mock.patch.object(ui, "keys", side_effect=keys), mock.patch.object(ui, "ask", side_effect=asked), \
                mock.patch.object(ui, "clear"), mock.patch.object(speaking, "hear"):
            menu.run(profile, {}, audio, today=TODAY)
        return profile, out.getvalue()

    def test_progress_and_leaving(self):
        _, printed = self.run_menu(["4", "", ""])
        self.assertIn("HSK 1: 0 started", printed)
        self.assertIn("8 new", printed)

    def test_word_cards(self):
        _, printed = self.run_menu(["3", "1", ""], asked=["", "2", "b"])
        self.assertIn("HSK 1", printed)

    def test_tone_practice_needs_the_voice(self):
        _, printed = self.run_menu(["2", "", ""])
        self.assertIn("needs sound", printed)

    def test_tone_practice_grades_the_numbers(self):
        audio = types.SimpleNamespace(can_speak=True, can_record=False, problems=[], sd=object(), play=lambda *a, **k: True)
        with mock.patch.object(menu, "tone_pool", return_value=[w for w in words.load() if w.hanzi == "你"]):
            profile, printed = self.run_menu(["2", "", "", ""], asked=["3"], audio=audio)
        self.assertIn("1 of 1 right", printed)


class Voice(unittest.TestCase):
    def test_the_chinese_voice_settings(self):
        from app import main
        from app.config import load_settings
        settings = main.zh_settings(load_settings())
        self.assertEqual(settings["voice"], "zh_CN-huayan-medium")
        self.assertFalse(settings["speech_check"])
        audio = Audio(settings, enabled=False)
        self.assertEqual((audio.language, audio.test_word), ("Chinese", "你好"))

    def test_download_address(self):
        from tools import download_voice
        seen = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(download_voice, "VOICES_DIR", Path(tmp)), \
                mock.patch.object(download_voice, "download", lambda url, target: seen.append(url)), \
                mock.patch.object(download_voice.sys, "argv", ["x", "zh_CN-huayan-medium"]):
            self.assertEqual(download_voice.main(), 0)
        self.assertIn("/resolve/main/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx", seen[-1])

    def test_the_backup_voice_is_mandarin(self):
        from app import sysvoice
        voices = types.SimpleNamespace(stdout="Sinji  zh_HK  # x\nMeijia zh_TW  # x\nTingting  zh_CN  # x\n")
        with mock.patch.object(sysvoice.sys, "platform", "darwin"), \
                mock.patch.object(sysvoice.shutil, "which", return_value="say"), \
                mock.patch.object(sysvoice.subprocess, "run", return_value=voices):
            self.assertEqual(sysvoice.MacVoice("zh").name, "Tingting")


class TonePool(unittest.TestCase):
    def test_erhua_words_are_left_out(self):
        ctx = types.SimpleNamespace(words=words.load(), profile=types.SimpleNamespace(data={}))
        ctx.words = [w for w in ctx.words if w.hanzi in ("玩儿", "我")]
        self.assertEqual([w.hanzi for w in menu.tone_pool(ctx)], ["我"])


class Recordings(unittest.TestCase):
    def test_nearly_every_word_has_one_and_the_files_are_there(self):
        index = recordings.index()
        self.assertGreater(len(index), 0.95 * len(words.load()))
        for files in index.values():
            for name in files:
                self.assertTrue((words.ZH_DIR / "audio" / name).exists(), name)

    def test_one_syllable_words_use_the_syllable_with_their_tone(self):
        self.assertEqual(recordings.index()["zh:书:shu1"], ["shu1.mp3"])
        self.assertEqual(recordings.index()["zh:树:shu4"], ["shu4.mp3"])

    def test_a_recording_loads(self):
        sound, rate = recordings.load(next(w for w in words.load() if w.hanzi == "书"))
        self.assertGreater(len(sound) / rate, 0.2)

    def test_no_listening_questions_without_a_recording(self):
        word = words.Word("zh:none:a1", "无", "a1", "none", 1, "N")
        ctx = types.SimpleNamespace(audio=types.SimpleNamespace(sd=object()))
        self.assertFalse(lesson.can_listen(ctx, word))
