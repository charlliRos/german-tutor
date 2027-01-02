"""r = hear it again: wherever the app read something out, the kid can ask for it once more."""
import random
import tempfile
import types
import unittest
from unittest import mock

from app import genders, grammar, speaking, ui, verbs, warmup
from app.answers import CORRECT, WRONG
from app.content import Verb
from app.ui import console
from app.zh import daily, flags, grammar as zh_grammar, lesson, menu, quiz
from tests.test_flows import make_ctx
from tests import test_zh as zh_tests  # the module: its test classes aren't run twice


class Helpers(unittest.TestCase):
    def test_a_sound_key_plays_and_asks_again(self):
        play = mock.Mock()
        with mock.patch.object(ui, "keys", side_effect=["r", "r", "1"]) as keys:
            self.assertEqual(speaking.keys_with_sound({"1": ""}, speaking.replay(play)), "1")
        self.assertEqual(play.call_count, 2)
        self.assertIn("r", keys.call_args.args[0])

    def test_no_sound_no_key(self):
        with mock.patch.object(ui, "keys", return_value="1") as keys:
            speaking.keys_with_sound({"1": ""}, speaking.replay(None))
        self.assertNotIn("r", keys.call_args.args[0])

    def test_a_timed_screen_waits_after_a_replay(self):
        play = mock.Mock()
        with mock.patch.object(ui, "timed_keys", return_value="r") as timed, \
                mock.patch.object(ui, "keys", return_value="") as keys:
            speaking.keys_with_sound({"": "next"}, speaking.replay(play), auto=5)
        self.assertEqual((timed.call_count, keys.call_count, play.call_count), (1, 1, 1))

    def test_a_typed_r_plays_instead_of_answering(self):
        play = mock.Mock()
        answers = iter(["r", " R ", "ｒ", "hund"])
        self.assertEqual(speaking.ask_with_sound(lambda: next(answers), play), "hund")
        self.assertEqual(play.call_count, 3)
        self.assertEqual(speaking.ask_with_sound(lambda: "r", None), "r")


class ChineseLesson(unittest.TestCase):
    def setUp(self):
        zh_tests.Lesson.setUp(self)
        self.ctx.audio = types.SimpleNamespace(can_speak=True, can_record=False, sd=None)
        self.word = next(w for w in self.ctx.words if w.hanzi == "他")
        self.sentence = self.word.example[0]
        patch = mock.patch.object(speaking, "hear")
        self.heard = patch.start()
        self.addCleanup(patch.stop)
        self.offered = []

    def press(self, *presses):
        presses = iter(presses)

        def keys(options, **kw):
            self.offered.append(set(options))
            return next(presses)
        return mock.patch.object(ui, "keys", side_effect=keys)

    def said(self):
        return [call.args[1] for call in self.heard.call_args_list]

    def number_of(self, word):
        """The menu answer that is certainly right: whatever number the right option got."""
        return mock.patch.object(lesson, "choices", return_value=[word])

    def test_the_word_is_heard_again_before_answering(self):
        with self.number_of(self.word.en), self.press("r", "r", "1"):
            self.assertEqual(lesson.ask(self.ctx, self.word, "meaning", "x"), CORRECT)
        self.assertEqual(self.said(), [self.word.hanzi] * 4)  # asked, twice again, and with the result

    def test_the_sentence_is_heard_again_before_and_after_answering(self):
        with self.press("r", "?", "r", ""):
            self.assertEqual(lesson.ask(self.ctx, self.word, "sentence", "x"), WRONG)
        self.assertEqual(self.said().count(self.sentence), 3)
        self.assertNotIn("e", self.offered[-1])  # r is already the example sentence here

    def test_listen_and_type_takes_r(self):
        with mock.patch.object(lesson, "can_listen", return_value=True), \
                mock.patch.object(lesson, "_type_pinyin", side_effect=["r", "r", "ta1"]), self.press():
            self.assertEqual(lesson.ask(self.ctx, self.word, "listen", "x"), CORRECT)
        self.assertEqual(self.said(), [self.word.hanzi] * 4)

    def test_questions_without_sound_never_give_the_answer_away(self):
        for kind, right in (("recall", self.word.hanzi), ("gap", self.word.hanzi)):
            with self.number_of(right), self.press("1"):
                lesson.ask(self.ctx, self.word, kind, "x")
            self.assertNotIn("r", self.offered[-1], kind)
        self.heard.reset_mock()
        with mock.patch.object(lesson, "_type_pinyin", side_effect=["r"]), self.press(""):
            self.assertEqual(lesson.ask(self.ctx, self.word, "pinyin", "x"), WRONG)  # "r" is just an answer
        self.assertEqual(self.said(), [self.word.hanzi])

    def test_the_wrong_answer_screen_replays_and_stays(self):
        with self.number_of(self.word.en), self.press("?", "r", "r", "e", ""):
            self.assertEqual(lesson.ask(self.ctx, self.word, "meaning", "x"), WRONG)
        self.assertEqual(self.said().count(self.word.hanzi), 4)
        self.assertEqual(self.said().count(self.sentence), 1)

    def test_writing_takes_r_as_well_as_enter(self):
        with mock.patch.object(lesson, "can_listen", return_value=True), \
                mock.patch.object(ui, "ask", side_effect=["r", "", "他"]), self.press():
            self.assertEqual(lesson.ask(self.ctx, self.word, "write", "x"), CORRECT)
        self.assertEqual(self.said(), [self.word.hanzi] * 4)

    def test_flagging_keeps_replay_and_does_not_flag_twice(self):
        play = mock.Mock()
        with self.press("w", "r", ""), mock.patch.object(ui, "ask", return_value="odd") as note:
            self.assertEqual(flags.keys(self.ctx, {"": "next"}, "x", self.word.id, self.word,
                                        sounds=speaking.replay(play)), "")
        self.assertEqual((play.call_count, note.call_count), (1, 1))
        self.assertNotIn(flags.KEY, self.offered[-1])

    def test_tone_practice_stays_on_the_word_while_replaying(self):
        self.ctx.audio.sd = object()
        with mock.patch.object(lesson, "hear") as heard, mock.patch.object(menu, "tone_pool", return_value=[self.word]), \
                mock.patch.object(menu.hanzi, "ask_pinyin", return_value="1"), self.press("r", "r", "", ""):
            menu.tone_practice(self.ctx)
        self.assertEqual(heard.call_count, 3)

    def test_tone_practice_takes_a_chinese_keyboards_r(self):
        self.ctx.audio.sd = object()
        with mock.patch.object(lesson, "hear") as heard, mock.patch.object(menu, "tone_pool", return_value=[self.word]), \
                mock.patch.object(menu.hanzi, "ask_pinyin", side_effect=["\uff52", "1"]), self.press("", ""):
            menu.tone_practice(self.ctx)
        self.assertEqual(heard.call_count, 2)
        self.assertIn("1 of 1 right", ui.console.file.getvalue())


class ChineseStudy(unittest.TestCase):
    def setUp(self):
        zh_tests.Study.setUp(self)

    def test_grammar_sentence_is_heard_again(self):
        point = quiz.content("grammar")[0]
        item = next(i for i in point["items"] if i["kind"] == "gap")
        with mock.patch.object(quiz, "pick", return_value=item["answer"]), \
                mock.patch.object(ui, "keys", side_effect=["r", "r", ""]):
            self.assertTrue(zh_grammar.ask(self.ctx, point, item, "x"))
        self.assertEqual(speaking.hear.call_count, 3)

    def test_a_listening_exam_question_is_heard_again_after_the_answer(self):
        lesson.state(self.profile)["words"] = {w.id: {"box": 2} for w in self.ctx.words[:daily.EXAM_FROM]}
        with mock.patch.object(daily, "EXAM_QUESTIONS", 1), mock.patch.object(self.ctx.rng, "choice", return_value="listening"), \
                mock.patch.object(daily.exam, "_ask", return_value=""), \
                mock.patch.object(ui, "keys", side_effect=["r", ""]):
            daily.exam_part(self.ctx)
        self.assertTrue(speaking.hear.call_count)


class German(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx = make_ctx(tmp.name)
        self.ctx.audio.can_speak = True
        self.word = self.ctx.content.words["w1"]
        for target in ("app.ui.clear", "app.ui.pause", "app.warmup.sfx.play", "app.grammar.sfx.play",
                       "app.genders.sfx.play", "app.verbs.sfx.play"):
            patcher = mock.patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_german_to_english_takes_r(self):
        with mock.patch.object(warmup, "hear") as heard, \
                mock.patch.object(ui, "ask_answer", side_effect=["r", "word 1"]), console.capture():
            warmup.quiz(self.ctx, self.word, "de2en")
        self.assertEqual(heard.call_count, 2)  # asked, and again

    def test_english_to_german_has_nothing_to_replay(self):
        with mock.patch.object(warmup, "hear") as heard, \
                mock.patch.object(ui, "ask_answer", return_value="das Wort1"), console.capture():
            warmup.quiz(self.ctx, self.word, "en2de")
        self.assertEqual(heard.call_count, 1)  # only with the result

    def test_a_missed_gender_is_heard_again(self):
        with mock.patch.object(genders, "hear") as heard, mock.patch.object(ui, "ask_answer", return_value="der"), \
                mock.patch.object(ui, "timed_keys", return_value="r"), \
                mock.patch.object(ui, "keys", return_value=""), console.capture():
            self.assertEqual(genders.card(self.ctx, self.word, "x"), WRONG)
        self.assertEqual(heard.call_count, 2)

    def test_a_missed_grammar_sentence_is_heard_again(self):
        item = grammar.order_item("Morgen fahren wir nach Berlin.", random.Random(1))
        with mock.patch.object(grammar, "hear") as heard, mock.patch.object(ui, "ask_answer", return_value=""), \
                mock.patch.object(ui, "timed_keys", return_value="r"), \
                mock.patch.object(ui, "keys", return_value=""), console.capture():
            self.assertEqual(grammar.question(self.ctx, item, "x"), WRONG)
        self.assertEqual(heard.call_count, 2)

    def test_verb_forms_still_replay(self):
        self.ctx.content.verbs = {"gehen": Verb("gehen", "go", "ging", "ist gegangen")}
        with mock.patch.object(verbs, "hear") as heard, mock.patch.object(ui, "ask_answer", return_value=""), \
                mock.patch.object(ui, "timed_keys", return_value="r"), \
                mock.patch.object(ui, "keys", return_value=""), console.capture():
            verbs.card(self.ctx, "gehen|past", "x")
        self.assertEqual(heard.call_count, 2)


if __name__ == "__main__":
    unittest.main()
