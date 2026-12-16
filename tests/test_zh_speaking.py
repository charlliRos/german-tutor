"""Chinese speaking practice: the words are checked, the tones are not, and nothing moves in the review schedule."""
import contextlib
import copy
import io
import random
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from rich.console import Console

from app import attempts, main, speaking, ui, update
from app.profile import Profile
from app.zh import heard, lesson, menu, speak, words

TODAY = date(2026, 12, 17)


class Sounds(unittest.TestCase):
    def test_a_word_counts_by_its_sounds_not_its_tones(self):
        self.assertTrue(heard.said_it("买", "买", "mai3"))
        self.assertTrue(heard.said_it("卖", "买", "mai3"))  # other tone: not checked
        self.assertTrue(heard.said_it("我喜欢", "喜欢", "xi3 huan5"))
        self.assertFalse(heard.said_it("喜", "喜欢", "xi3 huan5"))
        self.assertFalse(heard.said_it("", "喜欢", "xi3 huan5"))
        self.assertFalse(heard.said_it("的", "喜欢", "xi3 huan5"))

    def test_every_word_and_sentence_counts_when_heard_exactly(self):
        """A character with several readings (睡觉 / 觉得, 便宜 / 方便) must not be judged by the wrong one."""
        for hanzi, said in (("睡觉", "shui4 jiao4"), ("便宜", "pian2 yi5"), ("音乐", "yin1 yue4"),
                            ("一点儿", "yi1 dian3 r5")):
            self.assertTrue(heard.said_it(hanzi, hanzi, said), hanzi)
        self.assertEqual([w.id for w in words.load() if not heard.said_it(w.hanzi, w.hanzi, w.pinyin)], [])
        self.assertEqual([zh for zh, said, _ in words.examples().values() if not heard.said_it(zh, zh, said)], [])

    def test_a_sentence_needs_most_of_its_syllables(self):
        zh, py = "我爱我的妈妈。", "wo3 ai4 wo3 de5 ma1 ma5"
        self.assertTrue(heard.said_it("我爱我的妈妈", zh, py))
        self.assertFalse(heard.said_it("我爱我", zh, py))

    def test_a_word_the_model_lacks_is_listened_for_character_by_character(self):
        self.assertEqual(heard.split("我不但喜欢。", {"我", "喜欢"}.__contains__), ["我", "不", "但", "喜欢"])


class Round(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Profile(Path(folder.name) / "kid.json", {"name": "Kid", "days": {}, "words": {}})
        self.everything = words.load()
        states = lesson.state(self.profile)["words"]
        for w in self.everything[:3]:
            states[w.id] = {"box": 2, "due": TODAY.isoformat()}
        self.audio = mock.Mock(can_record=True, can_check_speech=True, can_speak=True, last_peak=0.5, problems=[])
        self.audio.record_seconds.return_value = (types.SimpleNamespace(size=10), 16000)
        self.ctx = lesson.ZhContext({}, self.everything, self.profile, random.Random(1), TODAY, audio=self.audio)
        self.out = io.StringIO()
        for patch in (mock.patch.object(ui, "console", Console(file=self.out, width=120, theme=ui.THEME)),
                      mock.patch.object(speak, "console", Console(file=self.out, width=120, theme=ui.THEME)),
                      mock.patch.object(ui, "clear"), mock.patch.object(ui, "keys", return_value=""),
                      mock.patch.object(ui, "flush_input"), mock.patch.object(speaking, "_countdown"),
                      mock.patch.object(speaking, "hear"), mock.patch.object(lesson, "hear")):
            patch.start()
            self.addCleanup(patch.stop)

    def logged(self):
        return [e for e in attempts.tail(self.profile) if e.get("type") == "attempt"]

    def test_words_then_their_sentences_are_said_and_nothing_is_rescheduled(self):
        before = copy.deepcopy(lesson.state(self.profile)["words"])
        self.audio.heard.side_effect = lambda recording, rate, expect: expect
        speak.run(self.ctx)
        events = self.logged()
        self.assertEqual(len(events), 6)  # three words and their three sentences
        self.assertEqual({e["competency"] for e in events}, {"zh.speaking"})
        self.assertEqual({e["grader"] for e in events}, {"unchecked"})  # never counted into accuracy
        self.assertTrue(all(e["score"]["correct"] for e in events))
        self.assertEqual(lesson.state(self.profile)["words"], before)
        self.assertIn("Tones aren't checked", self.out.getvalue())

    def test_not_heard_is_said_gently(self):
        self.audio.heard.side_effect = lambda recording, rate, expect: ""
        speak.run(self.ctx)
        self.assertIn("didn't catch", self.out.getvalue())
        self.assertFalse(any(e["score"]["correct"] for e in self.logged()))

    def test_without_the_checker_it_records_and_plays_back(self):
        self.audio.can_check_speech = False
        speak.run(self.ctx)
        self.audio.heard.assert_not_called()
        self.assertTrue(self.audio.play.called)
        self.assertEqual(self.logged(), [])

    def test_it_needs_a_microphone_and_some_learned_words(self):
        self.audio.can_record = False
        speak.run(self.ctx)
        self.assertIn("microphone", self.out.getvalue())
        self.audio.can_record = True
        lesson.state(self.profile)["words"].clear()
        speak.run(self.ctx)
        self.assertIn("lesson first", self.out.getvalue())
        self.audio.record_seconds.assert_not_called()

    def test_it_is_in_the_menu(self):
        self.assertEqual(menu.MENU["9"], "Speaking practice")


class Wiring(unittest.TestCase):
    def test_the_chinese_class_uses_the_speech_check(self):
        self.assertNotIn("speech_check", {k for k, v in main.zh_settings(main.load_settings()).items() if v is False})

    def test_update_downloads_a_missing_chinese_checker(self):
        missing = types.SimpleNamespace(exists=lambda: False)
        with mock.patch.object(heard, "MODEL_DIR", missing), mock.patch.object(update.subprocess, "run") as run, \
                mock.patch.object(update.console, "print"):
            update._download_missing()
        self.assertIn("download_speech_model.py", str(run.call_args_list))


if __name__ == "__main__":
    unittest.main()
