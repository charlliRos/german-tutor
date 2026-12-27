"""The Chinese class: typed pinyin, the word list, the daily lesson, tone practice."""
import contextlib
import io
import random
import re
import tempfile
import types
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from rich.console import Console

from app import attempts, claims, config, report, speaking, srs, telemetry, ui
from app.audio import Audio
from app.answers import ALMOST, CORRECT, WRONG
from app.profile import Profile
from app.zh import daily, exam, flags, grammar, hanzi, lesson, menu, pinyin, quiz, recordings, stories, words
from tools import validate_zh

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
            self.assertTrue(w.hanzi and w.en and w.level in range(1, 7), w.id)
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
        self.ctx = lesson.ZhContext({"zh_new_words": 3, "zh_lesson_max_rounds": 1}, words.load(), self.profile, random.Random(1), TODAY,
                                    audio=types.SimpleNamespace(can_speak=False, can_record=False))
        quiet = mock.patch.object(ui, "console", Console(file=io.StringIO(), theme=ui.THEME))
        quiet.start()
        self.addCleanup(quiet.stop)
        for name in ("clear", "pause"):
            patch = mock.patch.object(ui, name)
            patch.start()
            self.addCleanup(patch.stop)
        unlocked = mock.patch.object(hanzi, "locked_clipboard", lambda: contextlib.nullcontext(False))  # not the real one
        unlocked.start()
        self.addCleanup(unlocked.stop)

    def play(self, answer):
        """Run the lesson; `answer(word, kind, options)` gives what the kid types at each question."""
        def quiz(ctx, word, kind, heading):
            return answer(word, kind)
        with mock.patch.object(lesson, "ask", side_effect=quiz), \
                mock.patch.object(lesson, "show_card"), mock.patch.object(ui, "keys", return_value=""), \
                mock.patch.object(grammar, "todays_point"):  # it asks for typing
            lesson.run_lesson(self.ctx)

    def test_a_finished_lesson_ends_with_the_fritz_and_pip_party_page(self):
        self.play(lambda word, kind: CORRECT)
        printed = ui.console.file.getvalue()
        self.assertIn("proud of you", printed)
        self.assertTrue(any(zh in printed and en in printed for zh, en in lesson.CHEERS))
        self.assertIn("1 day in a row", printed)

    def test_a_lesson_quit_half_way_has_no_party_page(self):
        with mock.patch.object(lesson, "ask", side_effect=ui.QuitSession), mock.patch.object(lesson, "show_card"), \
                mock.patch.object(ui, "keys", return_value=""):
            with self.assertRaises(ui.QuitSession):
                lesson.run_lesson(self.ctx)
        self.assertNotIn("proud of you", ui.console.file.getvalue())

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
        self.assertEqual(len(asked), 12)  # per word: the first question, the miss again, two follow-ups
        self.assertTrue(all(s["box"] == 1 and s["wrong"] == 1 for s in lesson.state(self.profile)["words"].values()))

    def test_a_lesson_has_the_same_number_of_words_every_day(self):
        self.assertEqual(lesson.lesson_size(self.ctx), 90)
        for n in range(1, 301):
            lesson.state(self.profile)["days"][(TODAY - timedelta(days=n)).isoformat()] = {"done": True}
        self.assertEqual(lesson.lesson_size(self.ctx), 90)

    def test_known_words_that_are_not_due_fill_the_lesson_and_keep_their_box(self):
        states = lesson.state(self.profile)["words"]
        later = (TODAY + timedelta(days=20)).isoformat()
        for w in self.ctx.words[:12]:
            states[w.id] = {**srs.new_state(), "box": 3, "due": later}
        self.ctx.settings["zh_new_words"] = 0
        asked = []
        self.play(lambda word, kind: asked.append(word.id) or CORRECT)
        self.assertEqual(sorted(asked), sorted(w.id for w in self.ctx.words[:12]))
        self.assertTrue(all(s["box"] == 3 and s["due"] == later for s in states.values()))
        asked.clear()
        self.play(lambda word, kind: asked.append(word.id) or CORRECT)  # the day is done: no second helping
        self.assertEqual(asked, [])

    def test_a_second_lesson_the_same_day_gives_other_words(self):
        first, second = [], []
        self.play(lambda word, kind: first.append(word.id) or CORRECT)
        self.play(lambda word, kind: second.append(word.id) or CORRECT)
        self.assertTrue(first and second)
        self.assertFalse(set(first) & set(second))  # nothing asked earlier today comes back
        self.assertEqual(lesson.streak(self.profile, self.ctx.today), 1)  # still one day
        third = []
        self.play(lambda word, kind: third.append(word.id) or CORRECT)
        self.assertFalse(set(third) & (set(first) | set(second)))

    def test_a_new_word_is_asked_again_in_two_other_ways_in_its_first_lesson(self):
        kinds = {}
        self.play(lambda word, kind: kinds.setdefault(word.id, []).append(kind) or CORRECT)
        self.assertEqual(len(kinds), 3)
        for found in kinds.values():
            self.assertEqual(found[0], "meaning")
            self.assertEqual(len(found), 1 + lesson.FOLLOW_UPS)
            self.assertEqual(len(set(found)), len(found))  # three different ways
        self.assertTrue(all(s["box"] == 1 and s["right"] == 1 for s in lesson.state(self.profile)["words"].values()))

    def clock(self, seconds_per_question):
        """A lesson clock that moves only when a question is answered; returns the answer function."""
        now, asked = [0.0], []
        self.ctx.timer = lambda: now[0]
        self.ctx.settings.pop("zh_lesson_max_rounds", None)  # the shipped value

        def answer(word, kind):
            now[0] += seconds_per_question
            asked.append((word.id, kind))
            return CORRECT
        return asked, answer

    def test_the_words_come_round_again_until_the_days_minutes_are_used(self):
        asked, answer = self.clock(100)
        self.ctx.settings["session_minutes"] = 20
        self.play(answer)
        self.assertEqual(len(asked), 12)  # 20 minutes; the word round alone is 9
        for word_id in {i for i, _ in asked}:
            later = [k for i, k in asked if i == word_id][3:]
            self.assertTrue(all(a != b for a, b in zip(later, later[1:])), later)  # never the same way twice running
        state = lesson.state(self.profile)
        self.assertTrue(all(s["box"] == 1 and s["right"] == 1 for s in state["words"].values()))  # practice only
        self.assertEqual(state["days"][TODAY.isoformat()]["answered"], 3)

    def test_the_lesson_does_not_grow_with_the_words_known(self):
        later = (TODAY + timedelta(days=1)).isoformat()
        for known in (200, 1500):
            self.profile.data.pop("zh", None)
            for w in self.ctx.words[:known]:
                lesson.state(self.profile)["words"][w.id] = {**srs.new_state(), "box": 3, "due": later}
            for n in range(1, 301):
                lesson.state(self.profile)["days"][(TODAY - timedelta(days=n)).isoformat()] = {"done": True}
            asked, answer = self.clock(10)
            with mock.patch.object(daily, "extras"):  # stories and exams ask for typing
                self.play(answer)
            self.assertLessEqual(len(asked), 40 * 60 // 10, known)

    def test_the_words_are_gone_through_at_most_three_times(self):
        asked, answer = self.clock(1)
        self.play(answer)
        self.assertEqual(len(asked), 9 + 3 * (lesson.MAX_ROUNDS - 1))
        asked.clear()
        self.play(answer)  # a second lesson is short
        self.assertEqual(len(asked), 9)

    def test_time_away_from_the_keyboard_is_not_practice(self):
        asked, answer = self.clock(3600)
        self.play(answer)
        self.assertEqual(lesson.state(self.profile)["days"][TODAY.isoformat()]["seconds"], 15 * lesson.IDLE_CAP)

    def test_quitting_in_the_extra_practice_keeps_the_day(self):
        asked, answer = self.clock(1)

        def quitting(word, kind):
            if len(asked) >= 9:
                raise ui.QuitSession
            return answer(word, kind)

        with self.assertRaises(ui.QuitSession):
            self.play(quitting)
        self.assertEqual(lesson.streak(self.profile, TODAY), 1)

    def quit_after(self, n, on_result_screen=False):
        """An answer function that stops the lesson after n answers; returns (words asked, function)."""
        asked = []

        def answer(word, kind):
            if len(asked) >= n:
                stop = ui.QuitSession()
                if on_result_screen:
                    stop.outcome = CORRECT
                    asked.append(word.id)
                raise stop
            asked.append(word.id)
            return CORRECT
        return asked, answer

    def whole_lesson(self):
        asked = []
        self.play(lambda word, kind: asked.append(word.id) or CORRECT)
        return asked

    def test_a_lesson_stopped_in_the_words_carries_on_where_it_was(self):
        for on_result_screen in (False, True):
            self.profile.data.pop("zh", None)
            asked, answer = self.quit_after(4, on_result_screen)
            with self.assertRaises(ui.QuitSession):
                self.play(answer)
            rest = self.whole_lesson()
            self.assertEqual(len(asked) + len(rest), 9, on_result_screen)  # nothing is asked twice
            self.assertEqual(lesson.day_counts(self.ctx)["new"], 3)
            self.assertEqual(lesson.day_counts(self.ctx)["answered"], 3)
            self.assertTrue(all(s["box"] == 1 for s in lesson.state(self.profile)["words"].values()))
            self.assertNotIn("resume", lesson.state(self.profile))

    def test_a_missed_answer_still_comes_back_after_stopping_on_its_result(self):
        def answer(word, kind):
            stop = ui.QuitSession()
            stop.outcome = WRONG
            raise stop

        with self.assertRaises(ui.QuitSession):
            self.play(answer)
        self.assertEqual(len(self.whole_lesson()), 9)  # the missed one again, its follow-ups and the other two words

    def test_a_lesson_stopped_after_the_words_carries_on_with_the_practice(self):
        self.ctx.settings["zh_lesson_max_rounds"] = 3
        asked, answer = self.quit_after(11)
        with self.assertRaises(ui.QuitSession):
            self.play(answer)
        self.assertEqual(len(self.whole_lesson()), 15 - 11)  # the same lesson, not a second one
        self.assertEqual(len(self.whole_lesson()), 9)  # now a second one

    def test_a_finished_part_is_not_done_again(self):
        with mock.patch.object(daily, "extras", side_effect=[None, ui.QuitSession, None]) as extras:
            with self.assertRaises(ui.QuitSession):
                self.whole_lesson()
            self.assertEqual(self.whole_lesson(), [])
        self.assertEqual([c.args[1] for c in extras.call_args_list], ["story", "exam", "exam"])

    def test_a_lesson_that_runs_past_midnight_keeps_its_counts_and_time(self):
        self.ctx.clock = lambda: TODAY + timedelta(days=1)
        now = [0.0]
        self.ctx.timer = lambda: now[0]

        def answer(word, kind):
            now[0] += 10
            return CORRECT

        self.play(answer)
        self.assertIn("3 of 3 right", ui.console.file.getvalue())
        self.assertEqual(lesson.state(self.profile)["days"][(TODAY + timedelta(days=1)).isoformat()]["seconds"], 90)

    def test_yesterdays_unfinished_lesson_is_forgotten(self):
        asked, answer = self.quit_after(4)
        with self.assertRaises(ui.QuitSession):
            self.play(answer)
        self.ctx.today = TODAY + timedelta(days=1)
        self.assertGreaterEqual(len(self.whole_lesson()), 9)

    def test_the_menu_offers_to_carry_on(self):
        asked, answer = self.quit_after(4)
        with self.assertRaises(ui.QuitSession):
            self.play(answer)
        self.ctx.audio.problems = []
        ui.console.print(menu.banner(self.ctx))
        self.assertIn("carry on", ui.console.file.getvalue())

    def test_new_words_a_day_grow_every_three_days_up_to_the_limit(self):
        self.ctx.settings.update(zh_new_words=8, zh_new_words_max=10)
        days = lesson.state(self.profile)["days"]
        self.assertEqual(lesson.new_per_day(self.ctx), 8)
        for n in range(1, 10):
            days[(TODAY - timedelta(days=n)).isoformat()] = {"done": True}
        self.assertEqual(lesson.new_per_day(self.ctx), 10)  # 8 + 9 // 3 = 11, held at the limit

    def test_due_words_come_back_the_next_day(self):
        self.play(lambda word, kind: CORRECT)
        self.ctx.today = TODAY + timedelta(days=1)
        asked = []
        self.play(lambda word, kind: asked.append(word.id) or CORRECT)
        self.assertEqual(len(asked), 12)  # 3 due + 3 new asked three ways each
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
                self.assertIn(lesson.kind_for(self.ctx, word, box), ("meaning", "recall", "pinyin", "measure", "gap", "sentence"))

    def test_choices_hold_the_answer_once(self):
        word = self.ctx.words[0]
        for field in ("en", "hanzi"):
            options = lesson.choices(self.ctx, word, field)
            self.assertEqual(len(options), 4)
            self.assertEqual(options.count(getattr(word, field)), 1)


class LooksWrong(unittest.TestCase):
    def setUp(self):
        Lesson.setUp(self)

    def press(self, keys, typed=""):
        return (mock.patch.object(ui, "keys", side_effect=list(keys)),
                mock.patch.object(ui, "ask", return_value=typed))

    def marked(self):
        return list(lesson.state(self.profile).get("flags", {}).values())

    def test_the_flag_is_saved_with_the_note_and_the_prompt_comes_back(self):
        word = self.ctx.words[0]
        keys, ask = self.press(["w", "r"], "bad English")
        with keys as shown, ask:
            chosen = flags.keys(self.ctx, {"": "next", "r": "again"}, "word", word.id, word)
        self.assertEqual(chosen, "r")
        self.assertIn(flags.KEY, shown.call_args_list[0].args[0])
        self.assertNotIn(flags.KEY, shown.call_args_list[1].args[0])
        [flag] = self.marked()
        self.assertEqual((flag["item"], flag["where"], flag["note"]), (word.id, "word", "bad English"))
        self.assertIn(word.hanzi, flag["text"])
        logged = telemetry.telemetry_path(self.profile).read_text(encoding="utf-8")
        self.assertIn('"content_flag"', logged)
        self.assertIn("bad English", logged)

    def test_stopping_at_the_note_keeps_the_flag(self):
        word = self.ctx.words[0]
        with mock.patch.object(ui, "keys", return_value="w"), \
                mock.patch.object(ui, "ask", side_effect=ui.QuitSession):
            with self.assertRaises(ui.QuitSession):
                flags.keys(self.ctx, {"": "next"}, "word", word.id, word)
        self.assertEqual(len(self.marked()), 1)

    def test_a_wrong_answer_can_be_flagged_and_stays_wrong(self):
        keys, ask = self.press(["?", "w", ""])
        with keys, ask:
            self.assertEqual(lesson.ask(self.ctx, self.ctx.words[0], "meaning", "1"), WRONG)
        self.assertEqual(self.marked()[0]["where"], "lesson.meaning")

    def test_the_new_word_card_offers_it(self):
        keys, ask = self.press(["w", ""])
        with keys, ask:
            lesson.show_card(self.ctx, self.ctx.words[0], "1")
        self.assertEqual(self.marked()[0]["where"], "card")

    def test_word_cards_take_w_and_a_number(self):
        with mock.patch.object(ui, "keys", return_value="1"), \
                mock.patch.object(ui, "ask", side_effect=["w 2", "tone", "b"]):
            menu.word_cards(self.ctx)
        shown = [w for w in self.ctx.words if w.level == 1]
        self.assertEqual(self.marked()[0]["item"], shown[1].id)

    def test_an_exam_question_is_picked_by_number(self):
        e = quiz.content("exams")[0]
        with mock.patch.object(exam, "_ask", return_value=""), \
                mock.patch.object(ui, "keys", side_effect=["w", ""]), \
                mock.patch.object(ui, "ask", side_effect=["1", "two right answers"]):
            exam.run_exam(self.ctx, e)
        self.assertEqual(self.marked()[0]["item"], f"zh.{e['id']}.reading.1")

    def test_the_report_lists_it_until_the_content_changes(self):
        word = self.ctx.words[0]
        keys, ask = self.press(["w", ""], "bad English")
        with keys, ask:
            flags.keys(self.ctx, {"": "next"}, "word", word.id, word)
        lines = "\n".join(report.zh_lines(self.profile, TODAY))
        self.assertIn("looks wrong", lines)
        self.assertIn("bad English", lines)
        self.marked()[0]["version"] = "gone"
        self.assertNotIn("looks wrong", "\n".join(report.zh_lines(self.profile, TODAY)))


class Writing(unittest.TestCase):
    def setUp(self):
        Lesson.setUp(self)
        self.word = next(w for w in self.ctx.words if w.hanzi == "他")

    def typed(self, *lines):
        return mock.patch.object(ui, "ask", side_effect=list(lines))

    def test_characters_are_read_and_punctuation_dropped(self):
        with self.typed("他 很 好。"):
            self.assertEqual(hanzi.read(), "他很好")

    def test_pinyin_letters_and_nothing_are_asked_again(self):
        with self.typed("", "ta", "他"):
            self.assertEqual(hanzi.read(), "他")

    def test_full_width_keys_from_a_chinese_keyboard_work(self):
        with self.typed("\uff1f"):
            self.assertEqual(hanzi.read(), "")
        with self.typed("", "他"):
            replay = mock.Mock()
            self.assertEqual(hanzi.read(replay), "他")
            replay.assert_called_once()
        with self.typed("\uff51"), self.assertRaises(ui.QuitSession):
            hanzi.read()
        with mock.patch.object(ui, "_read", return_value="\uff11"):
            self.assertEqual(ui.keys({"1": "one"}), "1")

    def test_pasted_text_is_thrown_away_and_asked_again(self):
        with self.typed("\x1b[200~他\x1b[201~", "我"), mock.patch.object(ui, "flush_input") as flushed:
            before = ui.paste_count()
            self.assertEqual(hanzi.read(), "我")
        self.assertEqual(ui.paste_count(), before + 1)
        flushed.assert_called()  # the later lines of a long paste

    def test_what_is_on_the_clipboard_cannot_be_the_answer(self):
        for clip, typed in (("他", "他"), ("他很好。", "他很好"), ("他很好", "我说他很好"), ("他是我同学", "他")):
            with mock.patch.object(hanzi, "clipboard", return_value=clip), self.typed(typed, "我们"):
                self.assertEqual(hanzi.read(), "我们", (clip, typed))

    def test_an_unrelated_clipboard_is_left_alone(self):
        for clip in ("", "hello", "的", "今天天气很好"):
            with mock.patch.object(hanzi, "clipboard", return_value=clip), self.typed("他说的"):
                self.assertEqual(hanzi.read(), "他说的", clip)

    def test_something_copied_before_the_question_counts_too(self):
        with mock.patch.object(hanzi, "clipboard", side_effect=["他", "x", "", ""]), self.typed("他", "我"):
            self.assertEqual(hanzi.read(), "我")

    def test_the_clipboard_is_locked_and_old_keys_dropped_before_typing(self):
        events = []

        @contextlib.contextmanager
        def lock():
            events.append("lock")
            yield True
            events.append("unlock")

        for read in (lambda: hanzi.read(), lambda: hanzi.ask_pinyin("?")):
            events.clear()
            with mock.patch.object(hanzi, "locked_clipboard", lock), \
                    mock.patch.object(ui, "flush_input", side_effect=lambda: events.append("flush")), \
                    mock.patch.object(hanzi, "clipboard", side_effect=AssertionError("not needed when locked")), \
                    mock.patch.object(ui, "ask", side_effect=lambda *a, **k: events.append("ask") or "他"):
                read()
            self.assertEqual(events, ["lock", "flush", "ask", "unlock"])

    def test_pasting_cannot_pass_the_typing_check(self):
        with mock.patch.object(hanzi, "clipboard", return_value="中文"), \
                self.typed("中文"), mock.patch.object(ui, "keys", return_value=""):
            menu.writing(self.ctx)
        self.assertFalse(lesson.state(self.profile).get("can_type"))

    def test_what_was_typed_and_a_claim_reach_the_parent(self):
        with self.typed("我"), mock.patch.object(ui, "keys", return_value=ui.CLAIM_KEY), \
                mock.patch.object(lesson, "show_card"):
            outcome = lesson.ask(self.ctx, self.word, "write", "1")
        lesson._answer(self.ctx, self.word, "write", outcome, True, "zh.lesson")
        [claim] = claims.collect([self.profile], {})
        self.assertEqual((claim.task, claim.response, claim.can_add), ("write", "我", False))
        with mock.patch.object(claims, "load_reviewed", return_value={}):
            lines = "\n".join(report.claim_lines(self.profile, types.SimpleNamespace(words={})))
        self.assertIn("write 他", lines)
        self.assertIn("我", lines)

    def test_a_typed_answer_is_logged_without_a_claim(self):
        with self.typed("我"), mock.patch.object(ui, "keys", return_value=""):
            outcome = lesson.ask(self.ctx, self.word, "write", "1")
        lesson._answer(self.ctx, self.word, "write", outcome, True, "zh.lesson")
        [event] = [e for e in attempts.read(self.profile) if e["type"] == "attempt"]
        self.assertEqual(event["response"], "我")
        self.assertEqual(claims.collect([self.profile], {}), [])

    def test_grading_a_word(self):
        self.assertEqual(hanzi.grade_word(self.ctx.words, "他", self.word), CORRECT)
        self.assertEqual(hanzi.grade_word(self.ctx.words, "她", self.word), ALMOST)
        self.assertEqual(hanzi.grade_word(self.ctx.words, "我", self.word), WRONG)
        self.assertEqual(hanzi.grade_word(self.ctx.words, "", self.word), WRONG)

    def test_grading_a_sentence_ignores_punctuation(self):
        self.assertEqual(hanzi.grade_sentence("我很好", "我很好。"), CORRECT)
        self.assertEqual(hanzi.grade_sentence("我好", "我很好。"), WRONG)

    def test_writing_a_word_in_the_lesson(self):
        with self.typed("他"), mock.patch.object(ui, "keys", return_value=""):
            self.assertEqual(lesson.ask(self.ctx, self.word, "write", "1"), CORRECT)

    def test_a_wrong_character_can_be_claimed(self):
        with self.typed("我"), mock.patch.object(ui, "keys", return_value=ui.CLAIM_KEY):
            self.assertEqual(lesson.ask(self.ctx, self.word, "write", "1"), CORRECT)

    def test_writing_a_heard_sentence(self):
        sentence = self.word.example[0]
        with self.typed(sentence), mock.patch.object(speaking, "hear") as heard, \
                mock.patch.object(ui, "keys", return_value=""):
            self.assertEqual(lesson.ask(self.ctx, self.word, "dictation", "1"), CORRECT)
        heard.assert_any_call(self.ctx, sentence)

    def test_the_lesson_asks_to_write_only_once_typing_works(self):
        def kinds():
            return {lesson.kind_for(self.ctx, self.word, 3) for _ in range(200)}
        self.assertNotIn("write", kinds())
        lesson.state(self.profile)["can_type"] = True
        self.assertIn("write", kinds())
        self.assertNotIn("dictation", kinds())  # no voice here
        self.ctx.audio.can_speak = True
        self.assertIn("dictation", kinds())

    def test_the_typing_check_turns_writing_on(self):
        with self.typed("zhongwen"), mock.patch.object(ui, "keys", return_value=""):
            menu.writing(self.ctx)
        self.assertFalse(lesson.state(self.profile).get("can_type"))
        with self.typed("\u4e2d\u6587"), mock.patch.object(ui, "keys", return_value=""):
            menu.writing(self.ctx)
        self.assertTrue(lesson.state(self.profile)["can_type"])

    def test_a_round_of_words_is_recorded_and_moves_no_box(self):
        lesson.state(self.profile)["can_type"] = True
        with mock.patch.object(lesson, "ask", return_value=CORRECT) as asked, \
                mock.patch.object(ui, "keys", side_effect=["1", ""]):
            menu.writing(self.ctx)
        self.assertEqual(asked.call_count, menu.WRITE_ROUNDS)
        self.assertEqual({c.args[2] for c in asked.call_args_list}, {"write"})
        self.assertEqual(lesson.state(self.profile)["words"], {})

    def test_it_can_be_turned_off(self):
        lesson.state(self.profile)["can_type"] = True
        with mock.patch.object(ui, "keys", return_value="x"):
            menu.writing(self.ctx)
        self.assertFalse(lesson.state(self.profile)["can_type"])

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
        _, printed = self.run_menu(["7", "", ""])
        self.assertIn("HSK 1: 200 started", printed)
        self.assertIn("8 new", printed)

    def test_word_cards(self):
        _, printed = self.run_menu(["6", "1", ""], asked=["", "2", "b"])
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
        self.assertTrue(settings.get("speech_check", True))  # words are checked, never tones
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


class Content(unittest.TestCase):
    def test_the_shipped_grammar_stories_and_exams_pass_the_checks(self):
        self.assertEqual(validate_zh.check_all(), [])

    def test_a_phrase_cannot_take_the_wrong_reading(self):
        words_ = validate_zh.lexicon(6, {})
        self.assertEqual(validate_zh.check_text("睡不着", "shui4 bu4 zhao2", words_), [])
        self.assertTrue(validate_zh.check_text("睡不着", "shui4 bu4 zhe5", words_))

    def test_the_checker_catches_bad_content(self):
        words_ = validate_zh.lexicon(1, {})
        self.assertEqual(validate_zh.check_text("我喝茶。", "wo3 he1 cha2", words_), [])
        self.assertIn("above the level", validate_zh.check_text("经济", "jing1 ji4", words_)[0])
        self.assertIn("pinyin does not fit", validate_zh.check_text("我喝茶", "wo3 he1 cha1", words_)[0])
        self.assertIn("syllables", validate_zh.check_text("我喝茶", "wo3 he1", words_)[0])
        self.assertTrue(validate_zh.check_choice("x", {"options": ["a", "a"], "answer": "a"}))
        self.assertTrue(validate_zh.check_choice("x", {"options": ["", "a"], "answer": ""}))
        self.assertTrue(validate_zh.check_order("x", {"chunks": ["我", "好"], "answers": ["我很好"]}))


class Study(unittest.TestCase):
    """Grammar, stories and exam practice, played through by a kid who always picks the right answer."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Profile(Path(folder.name) / "kid.json", {"name": "Kid", "days": {}, "words": {}})
        self.ctx = lesson.ZhContext({}, words.load(), self.profile, random.Random(2), TODAY,
                                    audio=types.SimpleNamespace(can_speak=True))
        self.out = io.StringIO()
        for patch in (mock.patch.object(ui, "console", Console(file=self.out, width=100, theme=ui.THEME)),
                      mock.patch.object(ui, "clear"), mock.patch.object(speaking, "hear"),
                      mock.patch.object(ui, "keys", return_value="")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_grammar(self):
        point = quiz.content("grammar")[0]
        answers = {i["zh"]: i["answer"] for i in point["items"] if i["kind"] == "gap"}
        orders = {tuple(sorted(i["chunks"])): i["answers"][0] for i in point["items"] if i["kind"] == "order"}
        printed = []
        with mock.patch.object(quiz, "pick", side_effect=lambda options, extra=None: answers[printed[-1]]), \
                mock.patch.object(quiz, "put_in_order", side_effect=lambda c, chunks: orders[tuple(sorted(chunks))]):
            original = grammar.ask

            def ask(ctx, p, item, heading):
                printed.append(item.get("zh", ""))
                return original(ctx, p, item, heading)

            with mock.patch.object(grammar, "ask", side_effect=ask):
                grammar.practise(self.ctx, point)
        self.assertIn(f"{len(point['items'])} of {len(point['items'])} right", self.out.getvalue())
        self.assertEqual(grammar.states(self.ctx)[point["id"]]["box"], 1)
        self.assertIsNone(grammar.next_point(self.ctx, [point]))

    def test_the_lesson_reviews_only_grammar_already_studied(self):
        with mock.patch.object(grammar, "ask") as ask:
            grammar.review(self.ctx)
            self.assertEqual(ask.call_count, 0)
            point = quiz.content("grammar")[0]
            grammar.states(self.ctx)[point["id"]] = {}
            grammar.review(self.ctx)
        self.assertEqual([c.args[1]["id"] for c in ask.call_args_list], [point["id"]] * grammar.IN_LESSON)

    def test_the_daily_lesson_teaches_one_grammar_point_after_another(self):
        with mock.patch.object(grammar, "explain") as explain, mock.patch.object(grammar, "ask", return_value=True), \
                mock.patch.object(ui, "keys", return_value=""):
            grammar.todays_point(self.ctx)
            grammar.todays_point(self.ctx)
        taught = [c.args[1] for c in explain.call_args_list]
        self.assertEqual([p["id"] for p in taught], [p["id"] for p in quiz.content("grammar")[:2]])

    def test_put_in_order(self):
        with mock.patch.object(ui, "ask", side_effect=["1 1", "?"]):
            self.assertEqual(quiz.put_in_order(self.ctx, ["我", "很", "好"]), "")

    def test_story(self):
        story = quiz.content("stories")[0]
        right = iter(q["answer"] for q in story["questions"])
        with mock.patch.object(quiz, "pick", side_effect=lambda options, extra=None: next(right)):
            stories.run_story(self.ctx, story)
        self.assertEqual(lesson.state(self.profile)["stories"][story["id"]]["right"], len(story["questions"]))

    def test_exam_passes_and_lists_mistakes(self):
        exam_ = quiz.content("exams")[0]
        choose = [q["answer"] for part in ("listening", "reading") for q in exam_[part]]
        choose[0] = ""
        right = iter(choose)
        orders = iter(q["answers"][0] for q in exam_["order"])
        with mock.patch.object(quiz, "pick", side_effect=lambda options, extra=None: next(right)), \
                mock.patch.object(quiz, "put_in_order", side_effect=lambda *a: next(orders)):
            exam.run_exam(self.ctx, exam_)
        total = sum(len(exam_[part]) for part in exam.PARTS)
        percent = round(100 * (total - 1) / total)
        self.assertIn(f"{total - 1} of {total} = {percent}%", self.out.getvalue())
        self.assertIn(f"It's: {exam_['listening'][0]['answer']}", self.out.getvalue())
        self.assertEqual(lesson.state(self.profile)["exams"][exam_["id"]], percent)

    def test_exam_without_sound_leaves_listening_out(self):
        self.ctx.audio.can_speak = False
        with mock.patch.object(quiz, "pick", return_value=""), mock.patch.object(quiz, "put_in_order", return_value=""):
            exam_ = quiz.content("exams")[0]
            exam.run_exam(self.ctx, exam_)
        self.assertIn("Listening was left out", self.out.getvalue())
        self.assertIn(f"0 of {len(exam_['reading']) + len(exam_['order'])} =", self.out.getvalue())


class Sentences(unittest.TestCase):
    def setUp(self):
        Study.setUp(self)
        self.word = next(w for w in self.ctx.words if w.example and w.level == 1)

    def test_every_word_has_a_sentence_containing_it(self):
        for w in self.ctx.words:
            self.assertTrue(w.example and w.hanzi in w.example[0], w.hanzi)

    def test_fill_the_gap_hides_the_word(self):
        with mock.patch.object(lesson, "_pick", return_value=self.word.hanzi) as pick, \
                mock.patch.object(ui, "pause"), mock.patch.object(lesson, "hear"):
            self.assertEqual(lesson.ask(self.ctx, self.word, "gap", "x"), CORRECT)
        self.assertIn(self.word.hanzi, pick.call_args.args[0])
        self.assertIn(self.word.example[0].replace(self.word.hanzi, "___"), self.out.getvalue())

    def test_hearing_a_sentence(self):
        with mock.patch.object(lesson, "_pick", return_value=self.word.example[2]), \
                mock.patch.object(ui, "pause"), mock.patch.object(lesson, "hear"):
            self.assertEqual(lesson.ask(self.ctx, self.word, "sentence", "x"), CORRECT)
        speaking.hear.assert_called_with(self.ctx, self.word.example[0])


class DailyParts(unittest.TestCase):
    def setUp(self):
        Study.setUp(self)

    def know(self, n):
        lesson.state(self.profile)["words"] = {w.id: {"box": 2, "due": "9999"} for w in self.ctx.words[:n]}

    def test_beginners_get_only_the_words(self):
        self.know(daily.STORY_FROM - 1)
        with mock.patch.object(stories, "run_story") as story, mock.patch.object(daily, "exam_part") as part:
            daily.extras(self.ctx, "story")
            daily.extras(self.ctx, "exam")
        self.assertFalse(story.called or part.called)

    def test_a_story_is_new_first_and_comes_back_later(self):
        self.know(daily.STORY_FROM)
        with mock.patch.object(quiz, "pick", return_value=""):
            daily.story_part(self.ctx)
        (story_id, state), = lesson.state(self.profile)["stories"].items()
        self.assertEqual(state["due"], (TODAY + timedelta(days=1)).isoformat())
        self.ctx.today = TODAY + timedelta(days=1)
        self.assertEqual(daily.due_look_back(self.ctx, quiz.content("stories"))["id"], story_id)
        with mock.patch.object(quiz, "pick", return_value="") as pick:
            daily.story_part(self.ctx)
        self.assertEqual(pick.call_count, daily.HEARD)
        self.assertEqual(state["due"], (self.ctx.today + timedelta(days=3)).isoformat())

    def test_exam_questions_are_not_repeated_until_all_are_seen(self):
        self.know(daily.EXAM_FROM)
        with mock.patch.object(quiz, "pick", return_value=""), mock.patch.object(quiz, "put_in_order", return_value=""):
            daily.exam_part(self.ctx)
            daily.exam_part(self.ctx)
        seen = lesson.state(self.profile)["exam_seen"]
        self.assertEqual(len(seen), 2 * daily.EXAM_QUESTIONS)
        self.assertEqual(len(set(seen)), len(seen))

    def test_higher_words_keep_the_highest_stories_and_exams(self):
        lesson.state(self.profile)["words"] = {next(w.id for w in self.ctx.words if w.level == 6): {}}
        top = max(e["level"] for e in quiz.content("exams"))
        self.assertGreaterEqual(top, 4)
        self.assertEqual(daily.level(self.ctx), top)


class ParentReport(unittest.TestCase):
    def setUp(self):
        Study.setUp(self)

    def test_nothing_for_a_kid_who_never_started_chinese(self):
        self.assertEqual(report.zh_lines(self.profile, TODAY), [])

    def test_words_days_and_exams(self):
        zh = lesson.state(self.profile)
        zh["words"] = {w.id: {"box": 5, "due": "9999"} for w in self.ctx.words[:10]}
        zh["days"] = {TODAY.isoformat(): {"new": 8, "answered": 8, "right": 6, "done": True}}
        zh["exams"] = {"e2-mock3": 70}
        text = "\n".join(report.zh_lines(self.profile, TODAY))
        self.assertIn("10 of 497 started, [good]10 learned", text)
        self.assertIn("1 lessons finished, 6 of 8", text)
        self.assertIn("HSK 2 no. 3 70%", text)


class Audit(unittest.TestCase):
    def setUp(self):
        Lesson.setUp(self)

    def word(self, hanzi_):
        return next(w for w in self.ctx.words if w.hanzi == hanzi_)

    def test_no_choice_means_the_same_as_the_asked_word(self):
        for asked, twins in (("你", {"您", "你们"}), ("听到", {"听见"}), ("汉语", {"中文"})):
            word = self.word(asked)
            for seed in range(150):
                self.ctx.rng = random.Random(seed)
                self.assertFalse(twins & set(lesson.choices(self.ctx, word, "hanzi")), asked)

    def test_the_general_measure_word_is_never_a_wrong_choice(self):
        word = next(w for w in self.ctx.words if w.measure and "个" not in w.measure)
        offered = []
        with mock.patch.object(lesson, "_pick", side_effect=lambda options: offered.extend(options) or ""), \
                mock.patch.object(ui, "keys", return_value=""):
            for _ in range(100):
                lesson.ask(self.ctx, word, "measure", "1")
        self.assertNotIn("个", offered)

    def test_pinyin_cannot_be_pasted(self):
        with mock.patch.object(ui, "ask", side_effect=["ni3 hao3", "ni3"]) as asked, \
                mock.patch.object(hanzi, "clipboard", side_effect=["ni3 hao3", "ni3 hao3", "", ""]):
            self.assertEqual(lesson._type_pinyin(), "ni3")
        self.assertTrue(all(c.kwargs.get("typed") for c in asked.call_args_list))

    def test_a_grammar_claim_reaches_the_parent(self):
        point = quiz.content("grammar")[0]
        item = next(i for i in point["items"] if i["kind"] == "order")
        with mock.patch.object(quiz, "put_in_order", return_value="".join(reversed(item["chunks"]))), \
                mock.patch.object(ui, "keys", return_value=ui.CLAIM_KEY):
            self.assertTrue(grammar.ask(self.ctx, point, item, "1"))
        [claim] = claims.collect([self.profile], {})
        self.assertFalse(claim.can_add)
        with mock.patch.object(claims, "load_reviewed", return_value={}):
            lines = "\n".join(report.claim_lines(self.profile, types.SimpleNamespace(words={})))
        self.assertIn(point["title"], lines)

    def test_an_exam_question_has_one_id_in_the_exam_and_in_the_lesson(self):
        e = quiz.content("exams")[0]
        with mock.patch.object(exam, "_ask", return_value=""), mock.patch.object(ui, "keys", return_value=""):
            exam.run_exam(self.ctx, e)
        ids = {event["item"] for event in attempts.read(self.profile) if event["type"] == "attempt"}
        self.assertIn(f"zh.{e['id']}.order.1", ids)

    def test_grammar_alone_shows_in_the_report(self):
        lesson.state(self.profile)["grammar"] = {"g1-x": {"box": 1, "due": "2026-12-20"}}
        self.assertTrue(report.zh_lines(self.profile, TODAY))

    def test_grammar_and_exams_are_picked_by_level(self):
        top = max(p["level"] for p in quiz.content("grammar"))
        with mock.patch.object(ui, "keys", side_effect=[str(top), "b"]), \
                mock.patch.object(grammar, "explain") as explained, mock.patch.object(grammar, "practise"):
            grammar.run(self.ctx)
        self.assertEqual(explained.call_args.args[1]["level"], top)
        with mock.patch.object(ui, "keys", side_effect=["2", "1"]), mock.patch.object(exam, "run_exam") as ran:
            exam.run(self.ctx)
        self.assertEqual(ran.call_args.args[1]["level"], 2)


class SecondAudit(unittest.TestCase):
    def setUp(self):
        Lesson.setUp(self)

    def test_meanings_carry_no_leftovers_of_the_dictionary_markup(self):
        leftovers = re.compile(r"\(\s*\)|\s\)|\(\s|\(CL:|pr\. \[|\(Note|\s;|;\s*$|\(abbr\. for\s*\)|\bends in\s*;|\+ …|(?<!\()\bfor\s*\)")
        for w in self.ctx.words:
            self.assertIsNone(leftovers.search(w.en), f"{w.hanzi}: {w.en}")
            self.assertLessEqual(len(w.en), 120, f"{w.hanzi}: {w.en}")

    def test_a_story_read_from_the_menu_comes_back_later(self):
        story = quiz.content("stories")[0]
        with mock.patch.object(ui, "keys", side_effect=["1", "1"]), mock.patch.object(stories, "run_story") as ran:
            ran.side_effect = lambda ctx, s: lesson.state(self.profile).setdefault("stories", {}).setdefault(s["id"], {})
            stories.run(self.ctx)
        done = lesson.state(self.profile)["stories"][story["id"]]
        self.assertEqual((done["step"], done["due"]), (1, (TODAY + timedelta(days=1)).isoformat()))

    def test_a_second_lesson_with_nothing_due_adds_no_story_or_exam(self):
        lesson.day_counts(self.ctx)["done"] = True
        self.ctx.settings["zh_new_words"] = 0
        with mock.patch.object(ui, "keys", return_value=""), mock.patch.object(daily, "extras") as extras, \
                mock.patch.object(grammar, "review") as review:
            lesson.run_lesson(self.ctx)
        extras.assert_not_called()
        review.assert_not_called()

    def test_progress_shows_grammar_stories_and_exams(self):
        lesson.state(self.profile).update(grammar={quiz.content("grammar")[0]["id"]: {}},
                                          exams={quiz.content("exams")[0]["id"]: 80})
        with mock.patch.object(ui, "keys", return_value=""):
            menu.progress(self.ctx)
        printed = ui.console.file.getvalue()
        self.assertIn("grammar 1 of 15", printed)
        self.assertIn("stories 0 of 13", printed)
        self.assertIn("exams 1 of 3 (best 80%)", printed)


    def test_dictionary_shorthand_is_written_out(self):
        for w in self.ctx.words:
            self.assertIsNone(re.search(r"\b(sb|sth)\b", w.en), f"{w.hanzi}: {w.en}")
        from tools import build_zh
        self.assertEqual(build_zh.plain("to let sb do sth; sb's turn"), "to let someone do something; someone's turn")

    def test_common_grammar_words_carry_their_main_use(self):
        gloss = {(w.hanzi, w.pinyin): w.en for w in self.ctx.words}
        self.assertIn("passive", gloss[("被", "bei4")])
        self.assertIn("object before the verb", gloss[("把", "ba3")])
        self.assertIn("only then", gloss[("才", "cai2")])
        self.assertNotIn("actually", gloss[("所", "suo3")])
        self.assertTrue(gloss[("或", "huo4")].startswith("or"))


class GrammarFlow(unittest.TestCase):
    def setUp(self):
        Study.setUp(self)

    def test_the_next_point_follows_until_the_kid_goes_back(self):
        level = 1
        shown = []
        with mock.patch.object(ui, "keys", side_effect=[str(level), "", "", "b"]), \
                mock.patch.object(grammar, "explain", side_effect=lambda ctx, p: shown.append(p["id"])), \
                mock.patch.object(grammar, "practise", side_effect=lambda ctx, p: grammar.states(ctx).setdefault(
                    p["id"], {"box": 1, "due": "2099-01-01"})):
            grammar.run(self.ctx)
        self.assertEqual(len(shown), 3)  # level menu, then "next point" twice, then back
        self.assertEqual(len(set(shown)), 3)

    def test_the_last_point_ends_the_round(self):
        points = [p for p in quiz.content("grammar") if p["level"] == 1]
        for p in points[:-1]:
            grammar.states(self.ctx)[p["id"]] = {"box": 1, "due": "2099-01-01"}
        with mock.patch.object(ui, "keys", side_effect=["1", "", ""]), \
                mock.patch.object(grammar, "explain"), \
                mock.patch.object(grammar, "practise", side_effect=lambda ctx, p: grammar.states(ctx).setdefault(
                    p["id"], {"box": 1, "due": "2099-01-01"})):
            grammar.run(self.ctx)
        self.assertIn("last one for today", self.out.getvalue())


class AnswerLength(unittest.TestCase):
    def test_a_right_answer_that_is_usually_the_longest_is_caught(self):
        q = {"options": ["A place to talk as well as books", "Cheaper", "Bigger"], "answer": "A place to talk as well as books"}
        story = {"level": 1, "questions": [q] * 10}
        self.assertTrue(validate_zh.check_answer_length([story], []))
        q2 = {"options": ["Yes", "Maybe not today", "No"], "answer": "Yes"}
        self.assertEqual(validate_zh.check_answer_length([{"level": 1, "questions": [q2] * 10}], []), [])


class ResumeExam(unittest.TestCase):
    """q in a practice exam: the answers given so far are still there later the same day."""

    def test_the_exam_carries_on_with_the_next_question(self):
        from app.zh import exam, flags
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        profile = Profile(Path(folder.name) / "kid.json", {"name": "Kid", "days": {}, "words": {}})
        ctx = lesson.ZhContext({}, words.load(), profile, random.Random(1), TODAY,
                               audio=types.SimpleNamespace(can_speak=False, can_record=False))
        paper = {"id": "t", "title": "T", "level": 1,
                 "reading": [{"lines": [{"zh": "好"}], "q": f"q{i}", "options": ["a", "b"], "answer": "a"}
                             for i in range(3)]}
        asked = []

        def ask(ctx, part, q, stop_at=None):
            if len(asked) == stop_at:
                raise ui.QuitSession
            asked.append(q["q"])
            return "a"

        with mock.patch.object(ui, "console", Console(file=io.StringIO(), theme=ui.THEME)), \
                mock.patch.object(ui, "clear"), mock.patch.object(ui, "keys", return_value=""), \
                mock.patch.object(flags, "mark"):
            with mock.patch.object(exam, "_ask", lambda c, p, q: ask(c, p, q, stop_at=2)), \
                    self.assertRaises(ui.QuitSession):
                exam.run_exam(ctx, paper)
            with mock.patch.object(exam, "_ask", ask):
                exam.run_exam(ctx, paper)
        self.assertEqual(asked, ["q0", "q1", "q2"])  # nothing asked twice
        self.assertEqual(lesson.state(profile)["exams"]["t"], 100)  # all three count
        self.assertNotIn("exam_open", lesson.state(profile))
