"""Quitting in the middle of a lesson keeps the work that was already done."""
import io
import random
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from app import profile as profile_module, reading, ui, verbs, warmup
from app.answers import WRONG, check_english
from app.config import load_settings
from app.content import Book, Content, Unit, Verb, Word
from app.profile import Profile
from app.ui import QuitSession, console

TODAY = date(2026, 9, 17)


def make_ctx(tmp: str, **settings) -> SimpleNamespace:
    # The der/die/das, grammar and sentence questions are off unless a test turns them on.
    settings = {"genders_per_day": 0, "grammar_per_day": 0, "sentence_tasks": {"gap": 0, "dictation": 0},
                "units_per_day": 1,  # these tests check one paragraph's flow; the shipped default is tested below
                **settings}
    words = {f"w{i}": Word(id=f"w{i}", bank="daily", de=f"das Wort{i}", en=[f"word {i}"], pos="noun", rank=i)
             for i in range(12)}
    units = [Unit(n=i, de=f"Satz {i}.", en=f"Sentence {i}.", part=i) for i in (1, 2)]
    book = Book(id="b", title="Buch", author="A", year=1900, level="B1", intro_en="", units=units,
                total_parts=2, short_title="Buch")
    return SimpleNamespace(settings={**load_settings(), **settings}, content=Content(words, [book]),
                           profile=Profile(Path(tmp) / "kid.json", {"name": "Kid"}),
                           audio=SimpleNamespace(can_speak=False, problems=[]),
                           rng=random.Random(1), today=TODAY, step="")


class QuitMidLesson(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        for target, value in (("app.ui.clear", lambda: None), ("app.ui.keys", lambda options: ""),
                              ("app.warmup.show_card", lambda *a: None)):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_warmup_counts_when_quitting_during_second_chances(self):
        ctx = make_ctx(self.tmp)

        def quiz(ctx, word, direction, second_chance=False):
            if second_chance:
                raise QuitSession
            return WRONG

        with mock.patch("app.warmup.quiz", quiz), console.capture():
            with self.assertRaises(QuitSession):
                warmup.run_warmup(ctx)
        self.assertEqual(ctx.profile.day(TODAY)["warmups"], 1)
        self.assertEqual(ctx.profile.streak(TODAY), 1)

    def test_typed_translation_kept_when_quitting_at_the_self_grade(self):
        ctx = make_ctx(self.tmp)
        with mock.patch("app.ui.ask_multiline", lambda prompt: "Sentence one."), \
                mock.patch("app.reading._self_grade", mock.Mock(side_effect=QuitSession)), console.capture():
            with self.assertRaises(QuitSession):
                reading.run_reading(ctx)
        journal = ctx.profile.read_journal(None)
        self.assertEqual([(e["answer"], e["self_grade"]) for e in journal], [("Sentence one.", "not graded")])
        # All 3 rounds weren't done: the same paragraph starts again next time.
        self.assertEqual(ctx.profile.book_state("b")["next"], 1)
        self.assertEqual(ctx.profile.day(TODAY).get("units", 0), 0)


class FinishedOnTheNextDay(unittest.TestCase):
    """Left open mid-lesson and finished the next day: it counts for the day it's finished (the streak)."""

    TOMORROW = TODAY + timedelta(days=1)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for target, value in (("app.ui.clear", lambda: None), ("app.ui.keys", lambda options: ""),
                              ("app.warmup.show_card", lambda *a: None)):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.ctx = make_ctx(tmp.name)
        self.ctx.clock = lambda: self.TOMORROW  # the night passed while a question was waiting
        self.ctx.profile.data["resume"] = {"date": TODAY.isoformat(), "lesson": "warmup"}

    def test_warmup_counts_for_the_day_it_is_finished(self):
        def quiz(ctx, word, direction, second_chance=False):
            if second_chance:
                raise QuitSession
            return WRONG

        with mock.patch("app.warmup.quiz", quiz), console.capture():
            with self.assertRaises(QuitSession):
                warmup.run_warmup(self.ctx)
        self.assertEqual(self.ctx.profile.day(self.TOMORROW).get("warmups"), 1)
        self.assertEqual(self.ctx.today, self.TOMORROW)
        self.assertEqual(self.ctx.profile.data["resume"]["date"], self.TOMORROW.isoformat())
        self.assertEqual(self.ctx.profile.data["resume"]["lesson"], "warmup")  # the lesson carries on

    def test_extra_practice_over_midnight_leaves_the_new_day_its_first_warmup(self):
        self.ctx.profile.count(TODAY, warmups=1)  # today's real warm-up is done: this one is extra
        self.ctx.profile.data.pop("resume")
        for wid in self.ctx.content.words:  # words already started, so there is something to practise
            self.ctx.profile.word_state(wid).update(box=2, due=TODAY.isoformat())
        with mock.patch("app.warmup.quiz", lambda *a, **k: WRONG), mock.patch("app.warmup.repeat_until_right"), \
                console.capture():
            warmup.run_warmup(self.ctx)
        self.assertEqual(self.ctx.profile.day(self.TOMORROW).get("warmups", 0), 0)

    def test_paragraph_counts_for_the_day_it_is_finished(self):
        with mock.patch("app.reading._three_rounds", return_value=({}, {})), console.capture():
            reading.lesson(self.ctx, self.ctx.content.books[0], set())
        self.assertEqual(self.ctx.profile.day(self.TOMORROW).get("units"), 1)
        self.assertEqual(self.ctx.profile.day(TODAY).get("units", 0), 0)


class Repetition(unittest.TestCase):
    """A new paragraph in 3 rounds, then look backs in the next 2 sessions and on days 1, 3, 7, 16, 35."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        units = [Unit(n=i, de=f"Satz {i}.", en=f"Sentence {i}.", part=i, word_ids=[f"w{i}"]) for i in range(1, 60)]
        book = Book(id="b", title="Buch", author="A", year=1900, level="B1", intro_en="", units=units,
                    total_parts=59, short_title="Buch")
        self.ctx = make_ctx(tmp.name)
        self.ctx.content.books = [book]
        self.grade = "mostly right"
        self.log = []

        def translate(ctx, book, unit, direction, heading, review=False):
            self.log.append((unit.part, "look back" if review else heading))
            return {"self_grade": self.grade}

        def read_aloud(ctx, book, unit, heading):
            self.log.append((unit.part, "look back" if heading.startswith("Look") else heading))
            return True  # heard

        for target, value in (("app.ui.clear", lambda: None), ("app.ui.keys", lambda options: ""),
                              ("app.reading._translate", translate), ("app.reading._read_aloud", read_aloud)):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def session(self, day: int) -> list:
        self.ctx.today = TODAY + timedelta(days=day)
        self.log = []
        with console.capture():
            reading.run_reading(self.ctx)
        return self.log

    def test_new_paragraph_has_three_rounds_and_queues_its_words(self):
        self.assertEqual(self.session(0), [(1, "Round 1 of 3"), (1, "Round 2 of 3"), (1, "Round 3 of 3")])
        self.assertEqual(self.ctx.profile.data["reading_words"], ["w1"])
        self.assertEqual(self.ctx.profile.day(TODAY)["units"], 1)

    def test_session_three_repeats_sessions_one_and_two_after_the_new_paragraph(self):
        self.session(0)
        self.assertEqual(self.session(1)[3:], [(1, "look back")])
        self.assertEqual(self.session(2)[:3], [(3, "Round 1 of 3"), (3, "Round 2 of 3"), (3, "Round 3 of 3")])
        self.assertEqual(self.log[3:], [(1, "look back"), (2, "look back")])

    def test_review_days_then_learned(self):
        self.session(0)
        looked_back = [day for day in range(1, 40) if (1, "look back") in self.session(day)]
        # sessions 1 and 2 (days 1, 2), then days 3, 7, 16, 35
        self.assertEqual(looked_back, [1, 2, 3, 7, 16, 35])
        self.assertNotIn("b:1", self.ctx.profile.data["paragraph_reviews"])

    def test_two_new_paragraphs_a_day_still_get_their_early_look_backs(self):
        self.ctx.settings["units_per_day"] = 2
        for day in range(25):
            log = self.session(day)
        # paragraphs 47 and 48 were learned on day 23: both are looked back at on day 24
        self.assertIn((47, "look back"), log)
        self.assertIn((48, "look back"), log)

    def test_a_paragraph_learned_again_waits_for_the_next_session(self):
        self.session(0)
        for day in (1, 2, 3, 7, 16, 35):
            self.session(day)
        self.ctx.profile.book_state("b")["next"] = 1  # "start again from the beginning"
        log = self.session(36)
        self.assertEqual(log[:3], [(1, "Round 1 of 3"), (1, "Round 2 of 3"), (1, "Round 3 of 3")])
        self.assertNotIn((1, "look back"), log)
        self.assertEqual(self.ctx.profile.data["paragraph_reviews"]["b:1"]["sessions_left"], 2)
        self.assertIn((1, "look back"), self.session(37))

    def test_a_book_that_fails_to_load_keeps_its_look_backs(self):
        self.session(0)
        books, self.ctx.content.books = self.ctx.content.books, []
        self.assertEqual(reading.due_reviews(self.ctx), [])
        self.assertIn("b:1", self.ctx.profile.data["paragraph_reviews"])
        self.ctx.content.books = books

    def test_needs_work_comes_back_next_session(self):
        self.ctx.settings["reading_tasks"] = {"read_aloud": 0, "de2en": 1, "en2de": 1}  # graded look backs only
        self.session(0)
        self.grade = "needs work"
        self.session(1)
        self.grade = "mostly right"
        self.assertIn((1, "look back"), self.session(2))
        self.assertEqual(self.ctx.profile.data["paragraph_reviews"]["b:1"]["sessions_left"], 1)


class RepeatUntilRight(unittest.TestCase):
    def run_repeats(self, answers):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            asked, shown = [], []

            def quiz(ctx, word, direction, second_chance=False):
                asked.append(word.id)
                return answers[word.id].pop(0)

            with mock.patch("app.ui.clear", lambda: None), mock.patch("app.warmup.quiz", quiz), \
                    mock.patch("app.ui.keys", lambda options: ""), mock.patch("app.warmup.hear", lambda *a, **k: None), \
                    mock.patch("app.warmup.word_details", lambda word, hook="": shown.append(word.id) or ""), \
                    console.capture():
                warmup.repeat_until_right(ctx, [ctx.content.words[w] for w in answers])
            return sorted(asked), shown

    def test_missed_words_come_back_until_right_and_almost_counts(self):
        from app.answers import ALMOST
        asked, shown = self.run_repeats({"w1": [WRONG, ALMOST], "w2": [warmup.AUTO_NEXT]})
        self.assertEqual(asked, ["w1", "w1", "w2"])  # a small slip counts as stuck
        self.assertEqual(shown, ["w1"])  # round 2: the answer is shown first

    def test_from_round_two_the_answer_is_shown_first(self):
        asked, shown = self.run_repeats({"w1": [WRONG, WRONG, warmup.AUTO_NEXT]})
        self.assertEqual(asked, ["w1"] * 3)
        self.assertEqual(shown, ["w1", "w1"])  # rounds 2 and 3: seen once more before typing it


class ListenAndType(unittest.TestCase):
    def test_marks_words_right_slipped_and_missing(self):
        text, score = reading.mark_words("Der Hunt bellt", "Der Hund bellt laut.")
        self.assertEqual(score, (1 + 0.5 + 1 + 0) / 4)
        self.assertEqual(text.plain, "Der Hund ~ bellt laut. ✗ ")  # a text mark as well as the colour
        self.assertEqual(reading.mark_words("der hund bellt laut", "Der Hund bellt laut.")[1], 1.0)
        self.assertEqual(reading.mark_words("Muede", "Müde!")[1], 1.0)  # ue for ü is fine
        self.assertEqual(reading.mark_words("Nun (da Sie es sagen) bitte ich.", "Nun (da Sie es sagen) bitte ich.")[1], 1.0)

    def test_look_back_counts_only_when_mostly_right(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            ctx.audio.can_speak = True
            unit = Unit(n=1, de="Der Hund bellt heute sehr laut.", en="The dog barks loudly today.", part=1)
            book = ctx.content.books[0]
            for typed, expected in (("Der Hund bellt heute sehr laut", True), ("Der Hund", False), ("?", False)):
                with mock.patch("app.ui._read", mock.Mock(side_effect=[typed])), \
                        mock.patch("app.reading.hear", lambda *a, **k: None), mock.patch("app.ui.clear", lambda: None), \
                        mock.patch("app.ui.keys", lambda options: ""), console.capture():
                    self.assertEqual(reading._dictation(ctx, book, unit, "Look back"), (expected, ""), typed)


class SentenceLookBack(unittest.TestCase):
    def run_look_back(self, grades, typed="My answer."):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp, look_back_sentences=2)
            pairs = [("Der Hund bellt laut.", "The dog barks loudly."), ("–", "–"),
                     ("Die Katze schläft jetzt.", "The cat is asleep now."), ("Wir gehen nach Hause.", "We go home.")]
            unit = Unit(n=1, de=" ".join(d for d, _ in pairs), en="…", part=1, sentence_pairs=pairs)
            grades = iter(grades)
            with mock.patch("app.ui._read", lambda *a, **k: typed), mock.patch("app.ui.clear", lambda: None), \
                    mock.patch("app.ui.keys", lambda options: ""), \
                    mock.patch("app.reading._self_grade", lambda *a: next(grades)), console.capture():
                ok = reading._sentence_look_back(ctx, ctx.content.books[0], unit, "de2en", "Look back")
            return ok, ctx.profile.read_journal(None)

    def test_two_sentences_in_a_row_skipping_bits_of_punctuation(self):
        (ok, caught), journal = self.run_look_back(["mostly right", "nailed it"])
        self.assertTrue(ok)
        self.assertEqual(caught, "")
        self.assertEqual(len(journal), 2)
        self.assertTrue(all(e["reference"] != "–" and e["review"] for e in journal))

    def test_one_needs_work_means_it_comes_back(self):
        self.assertEqual(self.run_look_back(["nailed it", "needs work"])[0], (False, ""))
        self.assertEqual(self.run_look_back([], typed="?")[0], (False, ""))

    def test_any_typed_answer_is_a_serious_try(self):
        # 2026-12-04: no more "random" check: even keys like these are graded, never caught.
        (ok, caught), journal = self.run_look_back(["needs work", "needs work"], typed="asdf jkl")
        self.assertFalse(ok)
        self.assertEqual(caught, "")
        self.assertFalse(any(e.get("caught") or e.get("skipped") for e in journal))

    def test_no_sentence_pairs_falls_back_to_the_paragraph(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            unit = ctx.content.books[0].units[0]
            self.assertIsNone(reading._sentence_look_back(ctx, ctx.content.books[0], unit, "en2de", "Look back"))


class Shadowing(unittest.TestCase):
    def test_hear_then_say_each_sentence_in_a_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp, shadow_sentences=2)
            ctx.audio.can_speak = True
            unit = Unit(n=1, de="x", en="x", part=1, sentence_pairs=[
                ("Der Hund bellt laut.", "The dog barks."), ("„Ruhe!", "'Quiet!"), ("Die Katze schläft jetzt.", "The cat sleeps.")])
            events = []
            with mock.patch("app.reading.hear", lambda ctx, text, slow=True: events.append(("hear", text))), \
                    mock.patch("app.reading.speak_and_compare", lambda ctx, text, **k: events.append(("say", text)) or True), \
                    mock.patch("app.ui.clear", lambda: None), console.capture():
                ctx.rng = random.Random(0)
                reading._shadow(ctx, ctx.content.books[0], unit, "Look back")
            self.assertEqual(len(events), 4)  # 2 sentences (the 1-word one is left out), each heard then said
            self.assertEqual([e[0] for e in events], ["hear", "say", "hear", "say"])
            self.assertEqual(events[0][1], events[1][1])
            self.assertEqual(ctx.profile.day(TODAY)["shadowed"], 2)

    def test_only_with_a_voice(self):
        from types import SimpleNamespace as NS
        ctx = NS(settings={"reading_tasks": {"shadow": 1, "de2en": 0, "en2de": 0, "read_aloud": 0, "dictation": 0}},
                 audio=NS(can_speak=False), rng=random.Random(1))
        self.assertNotEqual(reading._review_task(ctx, ""), "shadow")
        ctx.audio.can_speak = True
        self.assertEqual(reading._review_task(ctx, ""), "shadow")


class BookSentences(unittest.TestCase):
    def test_sentences(self):
        from app.content import sentences
        self.assertEqual(sentences("Er kam z. B. spät. »Wo warst du?« fragte sie.\nAugust 1904"),
                         ["Er kam z. B. spät.", "»Wo warst du?« fragte sie.", "August 1904"])

    def test_the_word_in_its_book_sentence(self):
        from app.content import story_sentence
        text = "Er war traurig. Sie traute sich nicht. Die Staatsanwälte kamen."
        self.assertEqual(story_sentence("sich trauen", text, "verb"), "Sie traute sich nicht.")
        self.assertEqual(story_sentence("der Staatsanwalt", text, "noun", "die Staatsanwälte"), "Die Staatsanwälte kamen.")
        self.assertEqual(story_sentence("gehen", text, "verb"), "")

    def test_quote_marks_balanced_when_a_sentence_stands_alone(self):
        from app.content import balance_quotes
        self.assertEqual(balance_quotes("„Komm her.", "de"), "„Komm her.“")
        self.assertEqual(balance_quotes("Er ging.“ Dann kam sie.", "de"), "„Er ging.“ Dann kam sie.")
        self.assertEqual(balance_quotes("»Ja!« – »Nein«", "de"), "»Ja!« – »Nein«")
        self.assertEqual(balance_quotes("' I said.", "en"), "I said.")  # the quote closed before this sentence
        self.assertEqual(balance_quotes("He said: 'Stop!", "en"), "He said: 'Stop!'")
        self.assertEqual(balance_quotes("Mendel's son went to the Skowronneks' shop.", "en"),
                         "Mendel's son went to the Skowronneks' shop.")
        self.assertEqual(balance_quotes("in which 'side matters' now went on.", "en"), "in which 'side matters' now went on.")

    def test_closing_marks_stay_with_their_sentence(self):
        from app.content import sentences
        self.assertEqual(sentences("»Das Meer . . . « sagte sie. »Ja?‹ Er nickte.")[0], "»Das Meer . . . « sagte sie.")
        self.assertEqual(sentences("›März, nicht wahr?‹ Ich nickte."), ["›März, nicht wahr?‹", "Ich nickte."])

    def test_key_word_options_and_english_in_brackets(self):
        from app.content import key_word
        self.assertEqual(key_word({"de": "der/die Angestellte", "en": "employee"})[0],
                         ["der Angestellte", "die Angestellte"])
        self.assertEqual(key_word({"de": "Angst haben/bekommen", "en": "to be afraid"})[0],
                         ["Angst haben", "Angst bekommen"])
        self.assertEqual(key_word({"de": "anzünden", "en": "to light (a candle, fire); to kindle"})[2],
                         ["to light (a candle, fire)", "to kindle"])

    def test_book_sentence_really_uses_the_word(self):
        from app.content import story_sentence
        text = "Da stand der kleine Gegenstand. Sie trug ein rotes Kleid. Er dachte an meinem Otto."
        self.assertEqual(story_sentence("das Kleid", text, "noun"), "Sie trug ein rotes Kleid.")
        self.assertEqual(story_sentence("meinen", text, "verb"), "")
        self.assertEqual(story_sentence("die Beschwerde", "Er beschwert sich.", "noun"), "")

    def test_card_shows_the_book_sentence(self):
        word = Word(id="x", bank="reading", de="der Hund", en=["dog"], pos="noun",
                    story_de="Der Hund bellt.", story_from="Buch")
        with console.capture() as cap:
            console.print(warmup.word_details(word))
        self.assertIn("in the book", cap.get())
        self.assertIn("Der Hund bellt.", cap.get())


class IrregularVerbs(unittest.TestCase):
    gehen = Verb(inf="gehen", en="to go", past="ging", perfect="ist gegangen")

    def test_past_forms(self):
        self.assertEqual(self.gehen.past_forms, ["ging", "gingst", "gingen", "gingt"])
        self.assertEqual(Verb("halten", "to hold", "hielt", "hat gehalten").past_forms,
                         ["hielt", "hieltest", "hielten", "hieltet"])

    def test_checking_forms(self):
        from app.answers import ALMOST, CORRECT
        check = lambda answer, kind, expected: verbs.check_form(answer, self.gehen, kind, expected).outcome  # noqa: E731
        self.assertEqual(check("gingen", "past", "gingen"), CORRECT)
        self.assertEqual(check("ging", "past", "gingen"), ALMOST)  # right verb, wrong person
        self.assertEqual(check("gehte", "past", "ging"), WRONG)
        self.assertEqual(check("er ist gegangen", "perfect", "ist gegangen"), CORRECT)
        self.assertEqual(check("gegangen", "perfect", "ist gegangen"), ALMOST)
        self.assertEqual(check("hat gegangen", "perfect", "ist gegangen"), ALMOST)

    def test_verbs_join_once_read_and_misses_repeat(self):
        from app.content import VerbHit
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            ctx.content.verbs = {"gehen": self.gehen}
            ctx.content.verb_hits = {"gehen": [VerbHit("b", 1, "Er ging nach Hause.", "ging", "past")]}
            self.assertEqual(verbs.plan(ctx, True), [])  # paragraph 1 not read yet
            ctx.profile.book_state("b")["next"] = 2
            self.assertEqual(verbs.plan(ctx, True), ["gehen|past", "gehen|perfect"])
            typed = iter(["gehte", "ist gegangen", "ging"])  # past wrong, perfect right, then past again
            with mock.patch("app.ui._read", lambda *a, **k: next(typed)), mock.patch("app.ui.clear", lambda: None), \
                    mock.patch("app.ui.keys", lambda options: ""), console.capture() as cap:
                ctx.rng = random.Random(0)
                result = verbs.run_verbs(ctx, True)
                verbs.repeat_verbs(ctx, result.missed)
            self.assertEqual((result.right, result.total, result.missed), (1, 2, []))  # the miss stuck in the repeats
            self.assertEqual(next(typed, "all used"), "all used")  # the missed card came back once more
            self.assertIn("Er _____ nach Hause.", cap.get())
            self.assertEqual(ctx.profile.data["verbs"]["gehen|perfect"]["box"], 1)
            self.assertIn("A new irregular verb", cap.get())  # the forms were shown before the first question
            past = ctx.profile.data["verbs"]["gehen|past"]
            self.assertEqual((past["box"], past.get("wrong", 0)), (1, 0))  # a first-ever miss isn't a miss
            self.assertEqual(verbs.plan(ctx, False), [])  # nothing due today any more

    def test_a_verb_left_halfway_gets_its_missing_card(self):
        from app.content import VerbHit
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            ctx.content.verbs = {"gehen": self.gehen}
            ctx.content.verb_hits = {"gehen": [VerbHit("b", 1, "Er ging.", "ging", "past")]}
            ctx.profile.book_state("b")["next"] = 2
            ctx.profile.data["verbs"]["gehen|past"] = {"box": 1, "due": "2099-01-01"}
            self.assertEqual(verbs.plan(ctx, True), ["gehen|perfect"])

    def test_pronouns_other_standard_forms_and_other_verbs(self):
        from app.answers import CORRECT
        send = Verb("senden", "to send", "sandte", "hat gesandt", alt=["sendete", "hat gesendet"])
        singen = Verb("singen", "to sing", "sang", "hat gesungen")
        sinken = Verb("sinken", "to sink", "sank", "ist gesunken")
        others = {"sank": "sinken", "sang": "singen"}
        self.assertEqual(verbs.check_form("er ging", self.gehen, "past", "ging").outcome, CORRECT)
        self.assertEqual(verbs.check_form("sendete", send, "past", "sandte").outcome, CORRECT)
        self.assertEqual(verbs.check_form("hat gesendet", send, "perfect", "hat gesandt").outcome, CORRECT)
        wrong = verbs.check_form("sank", singen, "past", "sang", others)
        self.assertEqual((wrong.outcome, wrong.message), (WRONG, "That's a form of sinken. Here we need singen."))
        self.assertEqual(verbs.check_form("sang", sinken, "past", "sank", others).outcome, WRONG)

    def test_gap_with_a_spoken_s(self):
        from app.content import VerbHit
        self.assertEqual(verbs._cloze(VerbHit("b", 1, "Und dann war's still.", "war", "past")),
                         ("Und dann _____'s still.", "war"))


class RestartBook(unittest.TestCase):
    def _choose(self, answers):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            ctx.profile.book_state("b")["next"] = 2
            given = iter(answers)
            with mock.patch("app.ui.ask", lambda prompt: "1"), mock.patch("app.ui.keys", lambda options: next(given)), \
                    console.capture():
                reading.choose_book(ctx)
            return ctx.profile.book_state("b")["next"]

    def test_start_a_half_read_book_again_after_asking_sure(self):
        self.assertEqual(self._choose(["r", "y"]), 1)

    def test_not_sure_keeps_the_place(self):
        self.assertEqual(self._choose(["r", ""]), 2)


class ReadingWordsInWarmup(unittest.TestCase):
    def test_key_words_of_read_paragraphs_come_first_in_the_next_warmup(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            ctx.profile.data["reading_words"] = ["w11", "w10"]
            seen = []
            with mock.patch("app.ui.clear", lambda: None), mock.patch("app.ui.keys", lambda options: ""), \
                    mock.patch("app.warmup.show_card", lambda ctx, word, i, total: seen.append(word.id)), \
                    mock.patch("app.warmup.quiz", lambda *a, **k: warmup.AUTO_NEXT), console.capture():
                warmup.run_warmup(ctx)
            self.assertEqual(seen[:2], ["w11", "w10"])
            self.assertEqual(ctx.profile.data["reading_words"], [])

    def test_paragraphs_read_before_the_update_bring_their_key_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            ctx.content.books[0].units[0].word_ids = ["w9", "w8"]
            ctx.profile.book_state("b")["next"] = 2  # paragraph 1 was read before key words joined the warm-up
            seen = []
            with mock.patch("app.ui.clear", lambda: None), mock.patch("app.ui.keys", lambda options: ""), \
                    mock.patch("app.warmup.show_card", lambda ctx, word, i, total: seen.append(word.id)), \
                    mock.patch("app.warmup.quiz", lambda *a, **k: warmup.AUTO_NEXT), console.capture():
                warmup.run_warmup(ctx)
            self.assertEqual(seen[:2], ["w9", "w8"])
            self.assertTrue(ctx.profile.data["reading_words_filled"])

    def test_reading_words_respect_the_daily_new_word_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            ctx.settings["new_word_max"] = 2
            ctx.settings["min_new_words"] = 2
            ctx.settings["new_word_share"] = 0.0
            ctx.profile.data["reading_words"] = ["w11", "w10", "w9", "w8"]
            seen = []
            with mock.patch("app.ui.clear", lambda: None), mock.patch("app.ui.keys", lambda options: ""), \
                    mock.patch("app.warmup.show_card", lambda ctx, word, i, total: seen.append(word.id)), \
                    mock.patch("app.warmup.quiz", lambda *a, **k: warmup.AUTO_NEXT), console.capture():
                warmup.run_warmup(ctx)
            self.assertEqual(seen, ["w11", "w10"])  # only two new words today, books included
            self.assertEqual(ctx.profile.data["reading_words"], ["w9", "w8"])  # the rest wait for another day

    def test_known_key_words_come_back_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = make_ctx(tmp)
            ctx.profile.data["vocab"]["w3"] = {"box": 4, "due": "2099-01-01", "seen": 5, "right": 5, "wrong": 0,
                                               "last": "2026-09-01"}
            ctx.profile.data["reading_words"] = ["w3"]
            asked = []
            quiz = lambda ctx, word, *a, **k: asked.append(word.id) or warmup.AUTO_NEXT  # noqa: E731
            with mock.patch("app.ui.clear", lambda: None), mock.patch("app.ui.keys", lambda options: ""), \
                    mock.patch("app.warmup.show_card", lambda *a: None), mock.patch("app.warmup.quiz", quiz), \
                    console.capture():
                warmup.run_warmup(ctx)
            self.assertEqual(asked.count("w3"), 1)
            self.assertEqual(ctx.profile.data["vocab"]["w3"]["box"], 4)  # extra practice: stays on schedule


class EnglishAnswers(unittest.TestCase):
    go = Word(id="t", bank="daily", de="gehen", en=["to go", "to walk"], pos="verb")

    def test_other_short_verb_is_not_a_typo(self):
        self.assertEqual(check_english("to do", self.go).outcome, WRONG)

    def test_listing_several_guesses_is_wrong(self):
        self.assertEqual(check_english("to be / to have / to go", self.go).outcome, WRONG)


class DamagedFiles(unittest.TestCase):
    def test_damaged_profile_and_journal_line_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(profile_module, "PROFILES_DIR", Path(tmp)):
            good = Profile.open_or_create("Anna")
            good.add_journal({"task": "de2en"})
            with good.journal_path.open("a", encoding="utf-8") as f:
                f.write('{"task": "en2')  # cut off mid-save
            (Path(tmp) / "ben.json").write_bytes(b"")
            damaged = []
            self.assertEqual([p.name for p in Profile.list_all(damaged)], ["Anna"])
            self.assertEqual([p.name for p in damaged], ["ben.json"])
            self.assertEqual(len(good.read_journal(None)), 1)


class HeldEnter(unittest.TestCase):
    """A held-down Enter sends many empty lines: they must not answer (and so skip) a question."""

    def typed(self, *lines):
        return mock.patch("app.ui._read", mock.Mock(side_effect=list(lines)))

    def test_empty_lines_do_not_answer(self):
        with self.typed("", "", "", "der Hund"), console.capture():
            self.assertEqual(ui.ask_answer("German:"), "der Hund")

    def test_question_mark_means_dont_know(self):
        with self.typed("", "?"), console.capture():
            self.assertEqual(ui.ask_answer("German:"), "")

    def test_translation_ignores_leading_empty_lines(self):
        with self.typed("", "", "Der Hund", "bellt.", "", ""), console.capture():
            self.assertEqual(ui.ask_multiline("Translate:"), "Der Hund\nbellt.")

    def test_translation_question_mark_skips(self):
        with self.typed("", "?"), console.capture():
            self.assertEqual(ui.ask_multiline("Translate:"), "")

    def drain_with(self, keys_at):
        """Run a _Drain over polls at the given times; True in keys_at means a key was waiting."""
        buzz, clock = mock.Mock(), iter(t for t, _ in keys_at)
        waiting = iter(k for _, k in keys_at)
        with mock.patch.object(ui, "BUZZ", [buzz]), mock.patch.object(ui, "_last_key", [0.0]), \
                mock.patch("app.ui.time.monotonic", lambda: next(clock)), \
                mock.patch("app.ui.key_pressed", lambda: next(waiting)), \
                mock.patch("app.ui._enter_held", lambda: False), mock.patch("app.ui.flush_input", lambda: None):
            drain = ui._Drain()
            for _ in keys_at:
                drain.keys_waiting()
        return buzz.call_count

    def test_an_answer_typed_early_is_kept_for_the_prompt(self):
        flushed = mock.Mock()
        with mock.patch.object(ui, "_last_key", [0.0]), mock.patch("app.ui.key_pressed", lambda: True), \
                mock.patch("app.ui.typing_waiting", lambda: True), mock.patch("app.ui._enter_held", lambda: False), \
                mock.patch("app.ui.flush_input", flushed), mock.patch.object(ui, "BUZZ", [mock.Mock()]):
            drain = ui._Drain()
            self.assertFalse(drain.keys_waiting())
            self.assertTrue(drain.typing)
        flushed.assert_not_called()

    def test_one_early_press_is_quiet(self):
        self.assertEqual(self.drain_with([(10.0, True), (10.5, False)]), 0)

    def test_held_enter_buzzes_once(self):
        self.assertEqual(self.drain_with([(10.0, True), (10.03, True), (10.06, True), (10.09, True)]), 1)


def pasted_check(pasted):
    """Stands in for reading._not_a_try: the answers in `pasted` count as pasted in."""
    return lambda pastes, answer, *a: "you pasted text in. Type it yourself!" if answer in pasted else ""


class NoCheating(unittest.TestCase):
    """Pasted answers: the work is redone at once and repeated extra. Typed answers are always a real try."""

    def test_wrong_typed_answers_are_never_caught(self):
        # Testers' honest tries were called random (2026-12-03); now no typed answer is.
        for typed in ("asdf jkl", "idk", "sie hort auf dem kuche", "Der alte Mann"):
            self.assertEqual(reading._not_a_try(ui.paste_count(), typed, "The old man.", "Der alte Mann."), "", typed)

    def run_lesson(self, answers, pasted=()):
        """`pasted`: the answers that are treated as pasted in."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx = make_ctx(tmp.name)
        with mock.patch("app.ui.ask_multiline", mock.Mock(side_effect=answers)) as asked, \
                mock.patch("app.reading._not_a_try", pasted_check(pasted)), \
                mock.patch("app.ui.clear", lambda: None), mock.patch("app.ui.keys", lambda options: ""), \
                mock.patch("app.reading._self_grade", lambda *a: "nailed it"), console.capture():
            reading.lesson(ctx, ctx.content.books[0])
        return ctx, asked.call_count

    def test_pasted_answer_means_that_round_again_and_extra_look_backs(self):
        ctx, asked = self.run_lesson(["pasted", "Sentence one.", "Satz 1."], pasted={"pasted"})
        self.assertEqual(asked, 3)  # round 1 twice, then round 3
        item = ctx.profile.data["paragraph_reviews"]["b:1"]
        self.assertEqual(item["sessions_left"], reading.REVIEW_SESSIONS + reading.CAUGHT_EXTRA_SESSIONS)
        self.assertEqual(ctx.profile.day(TODAY)["units"], 1)
        self.assertEqual(ctx.profile.day(TODAY)["caught"], 1)
        self.assertNotIn("caught", ctx.profile.book_state("b"))

    def test_pasted_last_round_keeps_rounds_one_and_two(self):
        # Tenzin, 2026-12-03: a rejected round 3 sent him back to round 1 of the paragraph.
        ctx, asked = self.run_lesson(["Sentence one.", "pasted", "Satz 1."], pasted={"pasted"})
        self.assertEqual(asked, 3)  # round 1 once, round 3 twice
        item = ctx.profile.data["paragraph_reviews"]["b:1"]
        self.assertEqual(item["sessions_left"], reading.REVIEW_SESSIONS + reading.CAUGHT_EXTRA_SESSIONS)
        self.assertEqual(ctx.profile.day(TODAY)["units"], 1)

    def test_honest_lesson_is_not_punished(self):
        ctx, asked = self.run_lesson(["asdf", "Satz 1."])  # however wrong, a typed answer is honest
        self.assertEqual(asked, 2)
        self.assertEqual(ctx.profile.data["paragraph_reviews"]["b:1"]["sessions_left"], reading.REVIEW_SESSIONS)
        self.assertNotIn("caught", ctx.profile.day(TODAY))

    def test_caught_look_back_is_redone_and_comes_back_more(self):
        ctx, _ = self.run_lesson(["Sentence one.", "Satz 1."])
        book = ctx.content.books[0]
        item = ctx.profile.data["paragraph_reviews"]["b:1"]
        with mock.patch("app.ui.ask_multiline", mock.Mock(side_effect=["pasted", "Sentence one."])), \
                mock.patch("app.reading._not_a_try", pasted_check({"pasted"})), \
                mock.patch("app.reading._review_task", lambda ctx, last: "de2en"), \
                mock.patch("app.ui.clear", lambda: None), mock.patch("app.ui.keys", lambda options: ""), \
                mock.patch("app.reading._self_grade", lambda *a: "nailed it"), console.capture():
            reading.review(ctx, book, book.units[0], item, 1, 1)
        # 2 extra for the pasted answer, 1 done by the honest redo
        self.assertEqual(item["sessions_left"], reading.REVIEW_SESSIONS + reading.CAUGHT_EXTRA_SESSIONS - 1)
        self.assertEqual(item["caught"], 1)

    def test_pasted_keys_are_thrown_away(self):
        out = io.StringIO()
        with mock.patch.object(console, "_file", out), mock.patch.object(ui, "BUZZ", [None]), \
                mock.patch.object(ui, "_pastes", [0]):
            editor = ui._LineEditor("German:")
            self.assertIsNone(ui._typed_keys(list("der "), editor))
            editor.times = [0.0] * len(editor.chars)  # typed long before the paste
            self.assertFalse(ui._is_paste(list("Hund")))
            self.assertTrue(ui._is_paste(list("der Hund bellt laut")))
            editor.pasted(time.monotonic())
            self.assertEqual(ui.paste_count(), 1)
            self.assertEqual(ui._typed_keys(list("Hun\bnd\r"), editor), "der Hund")
        self.assertIn("No pasting", out.getvalue())

    def test_backspace_goes_back_over_a_wrapped_line(self):
        out = io.StringIO()
        with mock.patch.object(console, "_file", out), mock.patch.object(ui._LineEditor, "_width", lambda self: 10):
            editor = ui._LineEditor("ab")  # "ab " = 3 cells
            ui._typed_keys(list("1234567"), editor)  # fills the row
            self.assertTrue(out.getvalue().endswith("7 \r"))
            ui._typed_keys(["\b"], editor)
            self.assertTrue(out.getvalue().endswith("\x1b[A\x1b[10G\x1b[K"))
            ui._typed_keys(["\b"], editor)
            self.assertTrue(out.getvalue().endswith("\b \b"))
            self.assertEqual(ui._typed_keys(["\r"], editor), "12345")

    def test_my_answer_was_right_too_still_comes_back_once(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx = make_ctx(tmp.name)
        again = []

        def quiz(ctx, word, direction, second_chance=False):
            if second_chance:
                again.append(word.id)
                return warmup.CORRECT
            return warmup.ONCE_MORE if not again and word.id == "w0" else warmup.CORRECT

        with mock.patch("app.warmup.quiz", quiz), mock.patch("app.ui.clear", lambda: None), \
                mock.patch("app.ui.keys", lambda options: ""), mock.patch("app.ui.pause", lambda *a, **k: None), \
                mock.patch("app.warmup.show_card", lambda *a: None), console.capture():
            result = warmup.run_warmup(ctx)
        self.assertEqual(again, ["w0"])
        self.assertEqual(result.correct, result.graded)  # it still counts as right


class ReadingAmount(unittest.TestCase):
    def test_a_session_reads_two_new_paragraphs(self):
        from app.config import DEFAULTS
        self.assertEqual(DEFAULTS["units_per_day"], 2)
        self.assertEqual(load_settings()["units_per_day"], 2)


if __name__ == "__main__":
    unittest.main()

