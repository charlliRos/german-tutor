"""Chinese practice shows up beside German: the parent's overview, the dashboard and Wi-Fi sharing."""
import io
import json
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from rich.console import Console

from app import main, presence, report, ui
from app.content import load_content
from app.profile import Profile
from server import analytics_server

TODAY = date(2026, 9, 20)
ISO, BEFORE = TODAY.isoformat(), (TODAY - timedelta(days=1)).isoformat()


def chinese_kid(name="Lin"):
    days = {ISO: {"done": True, "answered": 9, "right": 8}, BEFORE: {"done": True}}
    return Profile(Path(f"{name}.json"), {"name": name, "zh": {"words": {}, "days": days}})


def german_kid(name="Anna"):
    return Profile(Path(f"{name}.json"), {"name": name, "days": {ISO: {"warmups": 1}}})


def overview(profiles, width=160):
    out = io.StringIO()
    with mock.patch.object(report, "console", Console(file=out, width=width, theme=ui.THEME)):
        report.console.print(report._overview(profiles, load_content(), TODAY))
    return " ".join(out.getvalue().split())


class ParentOverview(unittest.TestCase):
    def test_chinese_has_its_own_columns(self):
        text = overview([german_kid(), chinese_kid()])
        self.assertIn("Chinese in a row", text)
        self.assertIn("2 of 7 days", text)
        self.assertIn("2 days", text)
        self.assertNotIn("never", text)  # a kid who only does Chinese has practised

    def test_a_narrow_window_keeps_the_count(self):
        text = overview([german_kid(), chinese_kid()], width=80)
        self.assertIn("2 of 7 days", text)
        self.assertNotIn("in a row", text)

    def test_no_chinese_columns_when_nobody_does_chinese(self):
        self.assertNotIn("Chinese", overview([german_kid()]))


class Sharing(unittest.TestCase):
    def test_a_chinese_day_is_shared_apart_from_german(self):
        today = presence.today_summary(chinese_kid(), TODAY)
        self.assertEqual((today["chinese"], today["chinese_row"], today["streak"]), (1, 2, 0))
        self.assertEqual(sorted(presence.history(chinese_kid(), TODAY)), [BEFORE, ISO])
        self.assertEqual(presence.today_summary(german_kid(), TODAY)["chinese"], 0)
        self.assertNotIn("zh", german_kid().data)  # looking changes nothing
        self.assertEqual(presence.describe("Lin", today), "Chinese lesson (2 days in a row in Chinese)")

    def test_the_others_hear_about_a_chinese_lesson(self):
        anna = presence.Presence("Anna")
        anna.today = {"date": ISO}

        def hear(day):
            anna.receive(json.dumps({"app": presence.APP, "v": presence.VERSION, "id": "lin1", "name": "Lin",
                                     "days": {ISO: day}}).encode(), "192.168.1.7")
            return anna.take_news()

        self.assertEqual(hear({"warmups": 0}), [])  # also what an older app sends
        news = hear({"chinese": 1, "chinese_row": 3})
        self.assertIn("Lin just finished a Chinese lesson: Chinese lesson (3 days in a row in Chinese)", news[0])

    def test_in_the_chinese_class_duels_point_to_the_german_class(self):
        lin = presence.Presence("Lin")
        lin.in_chinese = True
        lin.receive(json.dumps({"app": presence.APP, "v": presence.VERSION, "id": "ben1", "name": "Ben", "days": {},
                                "invite": {"id": "i1", "to": lin.id}}).encode(), "192.168.1.7")
        self.assertIn("German class", lin.take_news()[0])


class ChineseClassLaunch(unittest.TestCase):
    """Sharing runs in the Chinese class too, and the others are told after each activity."""

    def test_the_chinese_class_shares(self):
        kid = chinese_kid()
        kid.data["share_on_wifi"] = True
        network = mock.Mock(**{"start.return_value": None, "keep.return_value": ({"Ben": {}}, [], {}),
                               "take_news.return_value": []})
        audio = mock.Mock(problems=[])
        with mock.patch.object(main, "choose_class", return_value="chinese"), \
                mock.patch.object(main, "choose_profile", return_value=kid), \
                mock.patch.object(main, "load_settings", return_value={**main.load_settings(), "share_on_wifi": "ask"}), \
                mock.patch.object(main, "crash_note", side_effect=AssertionError("the app crashed")), \
                mock.patch.object(main.telemetry, "begin", return_value=None), \
                mock.patch.object(main, "Audio", return_value=audio), \
                mock.patch.object(main.presence, "Presence", return_value=network), \
                mock.patch.object(main.zh_menu, "run", side_effect=lambda *a, **k: k["after"]()), \
                mock.patch.object(main.ui, "lock_console", return_value=lambda: None), \
                mock.patch.object(main.ui, "NEWS", [None]), mock.patch.object(main.ui, "BUZZ", [None]), \
                mock.patch.object(Profile, "save"):
            self.assertEqual(main.main([]), 0)
        self.assertIs(network.in_chinese, True)
        self.assertEqual([c.args for c in network.set_status.call_args_list], [("learning Chinese",)] * 2)
        self.assertEqual(kid.data["friends"], {"Ben": {}})
        network.stop.assert_called_once()

    def test_leaving_the_menu_says_goodbye_once(self):
        kid = chinese_kid()
        kid.data["share_on_wifi"] = False
        out = io.StringIO()
        with mock.patch.object(main, "choose_class", return_value="chinese"), \
                mock.patch.object(main, "choose_profile", return_value=kid), \
                mock.patch.object(main, "crash_note", side_effect=AssertionError("the app crashed")), \
                mock.patch.object(main.telemetry, "begin", return_value=None), \
                mock.patch.object(main, "Audio", return_value=mock.Mock(problems=[])), \
                mock.patch.object(main, "console", Console(file=out, theme=main.ui.THEME)), \
                mock.patch.object(main.zh_menu, "run"), mock.patch.object(main.ui, "lock_console", return_value=lambda: None), \
                mock.patch.object(main.ui, "NEWS", [None]), mock.patch.object(main.ui, "BUZZ", [None]), \
                mock.patch.object(Profile, "save"):
            self.assertEqual(main.main([]), 0)
        self.assertEqual(out.getvalue().count("再见"), 1)


class Dashboard(unittest.TestCase):
    def test_chinese_is_counted_on_its_own(self):
        store = analytics_server.Store(":memory:")
        store.ingest({"learner": "Lin", "events": [
            {"id": str(i), "type": "attempt", "day": ISO, "context": context, "score": {"kind": "dichotomous",
             "correct": correct}} for i, (context, correct) in enumerate(
                [("zh.lesson", True), ("zh.story", False), ("warmup.words", True)])]})
        self.assertEqual(store.summary()["chinese"],
                         [{"learner": "Lin", "answers": 2, "accuracy": 50.0, "days_practised": 1, "last_day": ISO}])
        self.assertIn("d.chinese", analytics_server.DASHBOARD)


if __name__ == "__main__":
    unittest.main()
