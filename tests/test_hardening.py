"""Audit 2026-12-27: things from outside (uploads, other computers, damaged files, hand-edited settings, a failed
install) must never break the app or the dashboard."""
import http.client
import json
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from unittest import mock

from app import attempts, config, genders, presence, resume, telemetry, update, warmup
from app.answers import CORRECT, WRONG
from app.content import Word
from app.profile import Profile
from app.ui import QuitSession, console
from server import analytics_server
from tests.test_flows import make_ctx
from tests.test_presence import TODAY, packet, summary

KEY = "k" * 20


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


class ServerUploads(unittest.TestCase):
    def setUp(self):
        self.store = analytics_server.Store(":memory:")

    def event(self, **fields):
        self.sent = getattr(self, "sent", 0) + 1
        return {"type": "attempt", "id": str(self.sent), "date": date.today().isoformat(),
                "item": "w1", "score": {"kind": "dichotomous", "correct": True}, **fields}

    def ingest(self, *events):
        return self.store.ingest({"learner": "Anna", "events": list(events)})

    def test_a_bad_day_does_not_break_the_dashboard(self):
        self.ingest(self.event(date="zzz"), self.event())
        summary_ = self.store.summary()
        self.assertEqual(summary_["learners"][0]["answers"], 2)
        json.dumps(summary_, allow_nan=False)

    def test_a_bad_day_already_in_the_database_is_ignored(self):
        self.ingest(self.event())
        with self.store.db:
            self.store.db.execute("UPDATE events SET day = 'zzz'")
        self.store.summary()

    def test_numbers_and_shapes_sqlite_cannot_read_are_skipped(self):
        deep: list = []
        for _ in range(1500):
            deep = [deep]
        bad = [self.event(seconds=float("inf"), type="session_end"), self.event(extra=float("nan")),
               self.event(extra=deep), self.event(item="\ud800"),
               self.event(type="session_end", seconds=10 ** 400),
               self.event(score={"kind": "polytomous", "points": 1, "max": 10 ** 400})]
        self.ingest(*bad, self.event())  # the good one still arrives: the app must not retry for ever
        summary_ = self.store.summary()
        json.dumps(summary_, allow_nan=False)
        self.assertGreaterEqual(summary_["learners"][0]["answers"], 1)

    def test_a_silent_connection_is_dropped(self):
        handler = analytics_server.make_handler(self.store, KEY)
        self.assertTrue(handler.timeout and handler.timeout <= 60)

    def test_a_deeply_nested_body_gets_an_answer(self):
        httpd = analytics_server.serve("127.0.0.1", 0, ":memory:", KEY)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        body = b"[" * 100_000 + b"]" * 100_000
        request = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/ingest", data=body,
                                         method="POST", headers={"X-API-Key": KEY})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(caught.exception.code, 400)


class Uploading(Folder):
    def uploader(self):
        profile = Profile(self.dir / "anna.json", {"name": "Anna"})
        telemetry.log_event(profile, "session_start")
        return profile, telemetry.Uploader(profile, "http://127.0.0.1:1", KEY)

    def test_a_damaged_upload_bookmark_starts_again(self):
        profile, uploader = self.uploader()
        for text in ("[1, 2]", '{"telemetry": "x"}', '{"telemetry": -5}'):
            telemetry._offsets_path(profile).write_text(text, encoding="utf-8")
            with mock.patch.object(uploader, "_post", return_value=True):
                self.assertTrue(uploader.flush(), text)

    def test_a_broken_reply_does_not_stop_uploading(self):
        _, uploader = self.uploader()
        with mock.patch("urllib.request.urlopen", side_effect=http.client.BadStatusLine("?")):
            self.assertFalse(uploader.flush())


class Updating(Folder):
    def test_a_failed_library_install_is_tried_again_next_time(self):
        (self.dir / ".git").mkdir()
        installs = []
        head = iter(["old", "new", "new", "new", "new", "new"])
        hashes = iter(["a", "b", "b", "b", "b", "b"])

        def git(*args):
            out = next(head) if args[0] == "rev-parse" else ""
            return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

        def install():
            installs.append(1)
            return subprocess.CompletedProcess([], 1 if len(installs) == 1 else 0)

        with mock.patch.multiple(update, ROOT=self.dir, _git=git, _install_libraries=install,
                                 _requirements_hash=lambda: next(hashes), _download_missing=lambda: None,
                                 load_content=lambda: mock.Mock(words={}, books=[])), console.capture():
            self.assertEqual(update.run_update(), 1)
            self.assertEqual(update.run_update(), 0)  # "already up to date", but the libraries aren't
            self.assertEqual(update.run_update(), 0)
        self.assertEqual(len(installs), 2)


class OtherComputers(unittest.TestCase):
    def setUp(self):
        self.p = presence.Presence("Anna")
        self.p.today = {"date": TODAY, **summary()}

    def test_an_impossible_port_is_not_kept(self):
        for n, port in enumerate((99999, 0, -1, True, "5")):
            self.p.receive(packet(peer_id=f"b{n}", name=f"Ben{n}", duel_port=port,
                                  invite={"to": self.p.id, "id": f"i{n}"}), "192.168.1.7")
        ports = [i["port"] for i in self.p.invites.values()] + [o["duel_port"] for o in self.p.online()]
        self.assertTrue(ports)
        self.assertTrue(all(type(x) is int and 0 < x < 65536 for x in ports), ports)

    def test_days_and_challenges_need_real_dates(self):
        self.p.receive(packet(days={"\x1b]0;evil\x07": summary(warmups=1)}), "192.168.1.7")
        self.assertEqual(self.p.friends.get("Ben", {}), {})
        challenge = {"id": "c1", "from": "Ben", "to": "Anna", "created": "zzzzzzzzzz", "answers": {},
                     "questions": [{"direction": "en2de", "word": {"de": "Haus", "en": ["house"]}}]}
        self.assertIsNone(presence._clean_challenge(challenge))
        self.assertIsNotNone(presence._clean_challenge({**challenge, "created": TODAY}))


class DamagedAndEditedFiles(Folder):
    def test_one_broken_byte_does_not_lose_the_answer_log(self):
        profile = Profile(self.dir / "anna.json", {"name": "Anna"})
        profile.attempts_path.write_bytes(b'{"type": "attempt", "id": "1"}\n\xff\xfe{"ty\n{"type": "x"}\n')
        self.assertEqual([e["type"] for e in attempts.read(profile)], ["attempt", "x"])

    def test_saving_survives_a_file_held_for_a_moment(self):
        profile = Profile(self.dir / "anna.json", {"name": "Anna"})
        real, failures = __import__("os").replace, [PermissionError("in use")] * 2

        def replace(a, b):
            if failures:
                raise failures.pop()
            real(a, b)
        with mock.patch("app.profile.os.replace", replace), mock.patch("app.profile.time.sleep", lambda s: None):
            profile.save()
        self.assertTrue(profile.path.exists())

    def test_a_setting_of_the_wrong_kind_falls_back(self):
        path = self.dir / "config.json"
        path.write_text(json.dumps({"session_minutes": "30", "units_per_day": "two", "reading_tasks": 3,
                                    "warmup_max": 80, "speech_check": "no", "share_on_wifi": False,
                                    "osn_target": 80}), encoding="utf-8")
        with mock.patch.object(config, "CONFIG_FILE", path), mock.patch("sys.stderr"):
            settings = config.load_settings()
        for key in ("session_minutes", "units_per_day", "reading_tasks", "speech_check"):
            self.assertEqual(settings[key], config.DEFAULTS[key], key)
        self.assertEqual((settings["warmup_max"], settings["share_on_wifi"], settings["osn_target"]), (80, False, 80))
        path.write_text(json.dumps({"session_minutes": 25}), encoding="utf-8")
        with mock.patch.object(config, "CONFIG_FILE", path):
            self.assertEqual(config.load_settings()["session_minutes"], 25)


class RepeatsAfterAnUpdate(Folder):
    def test_a_noun_that_lost_its_gender_is_not_drilled(self):
        ctx = make_ctx(str(self.dir))
        ctx.content.words["x1"] = Word(id="x1", bank="daily", de="die Leute", en=["people"], pos="noun",
                                       plural="die Leute")
        self.assertFalse(genders.eligible(ctx.content.words["x1"]))
        from app import resume
        resume.set_part(ctx, "repeats", {"words": [], "verbs": [], "genders": ["x1"], "grammar": []})
        seen = []
        with mock.patch("app.genders.repeat_genders", lambda c, ids: seen.extend(ids)), \
                mock.patch("app.verbs.repeat_verbs", lambda *a: None), \
                mock.patch("app.grammar.repeat_grammar", lambda *a: None), \
                mock.patch("app.warmup.repeat_until_right", lambda *a: None):
            warmup.repeat_missed(ctx, warmup.WarmupResult(), [])
        self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()


class Housekeeping(unittest.TestCase):
    def test_voice_temp_folders_are_removed_on_exit(self):
        from app import sysvoice
        cleanups = []
        with mock.patch("atexit.register", lambda fn, *a, **k: cleanups.append(lambda: fn(*a, **k))):
            folder = sysvoice.temp_folder("gtutor-test-")
        (folder / "1.wav").write_bytes(b"x")
        for cleanup in cleanups:
            cleanup()
        self.assertFalse(folder.exists())


class NumbersTheDashboardCannotShow(unittest.TestCase):
    def test_a_huge_number_in_an_osn_upload_does_not_break_the_page(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = analytics_server.Store(Path(folder.name) / "a.db")
        session = {"type": "osn_session", "mode": "exam", "subject": "kimia", "date": "2026-12-27", "exam": "e", "max": 1}
        for n, number in enumerate((10 ** 400, 9 * 10 ** 18, 9 * 10 ** 18)):  # too big to show, too big to add up
            store.ingest({"learner": "K" if n == 0 else "L", "events": [{**session, "id": str(n), "minutes": number, "score": number}]})
        json.dumps(store.summary(), allow_nan=False)  # "Infinity" is not something the browser can read


class StoppingInTheDrills(Folder):
    """Cards missed before a stop in verbs, der/die/das or grammar still come back."""

    def setUp(self):
        super().setUp()
        self.ctx = make_ctx(str(self.dir), genders_per_day=5)
        for target, value in (("app.ui.clear", lambda: None), ("app.ui.keys", lambda *a, **k: ""),
                              ("app.ui.pause", lambda *a, **k: None), ("app.warmup.show_card", lambda *a: None),
                              ("app.warmup.quiz", lambda *a, **k: CORRECT)):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def stop_after_two_missed_genders(self):
        asked = []

        def card(ctx, word, heading, repeat=False):
            if len(asked) == 2:
                raise QuitSession
            asked.append(word.id)
            return WRONG

        with mock.patch("app.genders.card", card), console.capture(), self.assertRaises(QuitSession):
            warmup.run_warmup(self.ctx)
        return asked

    def test_the_missed_cards_are_kept(self):
        asked = self.stop_after_two_missed_genders()
        self.assertEqual(sorted(resume.part(self.ctx, "repeats")["genders"]), sorted(asked))

    def test_starting_the_warmup_again_does_not_drop_them(self):
        asked = self.stop_after_two_missed_genders()
        again = []
        with mock.patch("app.genders.card", lambda ctx, word, heading, repeat=False:
                        (again.append(word.id) if repeat else None) or CORRECT), \
                mock.patch("app.warmup.quiz", lambda ctx, word, direction, second_chance=False:
                           CORRECT if second_chance else WRONG), \
                mock.patch("app.warmup.run_extras", side_effect=QuitSession), console.capture(), \
                self.assertRaises(QuitSession):
            warmup.run_warmup(self.ctx)
        self.assertEqual(sorted(resume.part(self.ctx, "repeats")["genders"]), sorted(asked))


class MoreThingsFromOutside(Folder):
    def test_a_family_code_written_as_a_number_still_counts(self):
        path = self.dir / "config.json"
        path.write_text('{"wifi_code": 1234}', encoding="utf-8")
        with mock.patch.object(config, "CONFIG_FILE", path):
            self.assertEqual(config.load_settings()["wifi_code"], "1234")

    def test_a_strange_upload_bookmark_file_does_not_stop_the_app(self):
        (self.dir / "kid.json").write_text('{"name": "Kid"}', encoding="utf-8")
        (self.dir / "kid_upload.json").write_text("5", encoding="utf-8")
        with mock.patch("app.profile.PROFILES_DIR", self.dir):
            self.assertEqual([p.name for p in Profile.list_all([])], ["Kid"])
