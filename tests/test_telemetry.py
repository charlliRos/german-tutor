"""Analytics upload: answers and session events reach the server once, offline loses nothing."""
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from app import telemetry
from app.profile import Profile
from server import analytics_server

KEY = "k" * 20


class Telemetry(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.profile = Profile(self.dir / "anna.json", {"name": "Anna"})
        self.httpd = analytics_server.serve("127.0.0.1", 0, ":memory:", KEY, "upload-only-key-123456")
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.store = self.httpd.RequestHandlerClass  # handler closes over the store; query through a fresh summary
        self.uploader = telemetry.Uploader(self.profile, self.url, KEY)

    def test_upload_only_key_can_upload_but_not_read(self):
        import urllib.error
        import urllib.request
        self._attempt(1)
        self.assertTrue(telemetry.Uploader(self.profile, self.url, "upload-only-key-123456").flush())
        self.assertEqual(self._summary()["learners"][0]["answers"], 1)
        req = urllib.request.Request(self.url + "/api/summary", headers={"X-API-Key": "upload-only-key-123456"})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(req)
        self.assertEqual(caught.exception.code, 401)

    def test_the_upload_bookmark_is_not_listed_as_a_kid(self):
        from app import profile as profile_module
        self.profile.save()
        self._attempt(1)
        self.uploader.flush()
        names = sorted(p.name for p in self.dir.iterdir())
        self.assertNotIn("anna_upload.json", names)
        (self.dir / "tim_upload.json").write_text('{"attempts": 5}', encoding="utf-8")  # left by the first version
        with mock.patch.object(profile_module, "PROFILES_DIR", self.dir):
            self.assertEqual([p.name for p in profile_module.Profile.list_all()], ["Anna"])
        old = Profile(self.dir / "tim.json", {"name": "Tim"})
        self.assertTrue(str(telemetry._offsets_path(old)).endswith("tim_upload.offsets"))
        self.assertFalse((self.dir / "tim_upload.json").exists())  # moved to the new name

    def _attempt(self, n, correct=True):
        event = {"v": 1, "type": "attempt", "id": f"a{n}", "at": "2026-12-01T10:00:00+00:00", "date": "2026-12-01",
                 "learner": "Anna", "item": f"d-noun-{n:04d}", "competency": "vocabulary.production",
                 "context": "warmup.new", "task": "en2de", "score": {"kind": "dichotomous", "correct": correct}}
        with self.profile.attempts_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")

    def _summary(self):
        import urllib.request
        req = urllib.request.Request(self.url + "/api/summary", headers={"X-API-Key": KEY})
        return json.load(urllib.request.urlopen(req))

    def test_answers_and_sessions_arrive_once(self):
        for n in range(5):
            self._attempt(n, correct=n < 4)
        telemetry.log_event(self.profile, "session_start", day="2026-12-01")
        telemetry.log_event(self.profile, "session_end", day="2026-12-01", seconds=600)
        self.assertTrue(self.uploader.flush())
        self.assertTrue(self.uploader.flush())  # nothing new: nothing sent twice
        row = self._summary()["learners"][0]
        self.assertEqual((row["learner"], row["answers"], row["accuracy"], row["sessions"], row["minutes_in_app"]),
                         ("Anna", 5, 80.0, 1, 10.0))

    def test_a_window_closed_without_exit_still_gets_its_time(self):
        with mock.patch.object(telemetry, "server_settings", return_value=None):
            first = telemetry.Session(self.profile, {})
            first.beat()  # the minute tick; then the window is closed: no end()
            telemetry._alive_path(self.profile).write_text(
                json.dumps({"session": first.id, "day": "2026-12-01", "seconds": 600}), encoding="utf-8")
            second = telemetry.Session(self.profile, {})
        ends = [json.loads(l) for l in telemetry.telemetry_path(self.profile).read_text().splitlines()
                if '"session_end"' in l]
        self.assertEqual([(e["seconds"], e["recovered"]) for e in ends], [(600, True)])
        second.end()
        self.assertFalse(telemetry._alive_path(self.profile).exists())  # a clean exit leaves nothing to recover

    def test_a_window_left_open_counts_only_until_a_few_minutes_after_the_last_key(self):
        from app import ui
        with mock.patch.object(telemetry, "server_settings", return_value=None):
            session = telemetry.Session(self.profile, {})
        session.began = 1000.0
        with mock.patch.object(ui, "_last_key", [1000.0 + 3600]), mock.patch("time.monotonic", return_value=1000.0 + 3 * 3600):
            session.beat()  # an hour of answers, then two hours untouched
        seconds = json.loads(telemetry._alive_path(self.profile).read_text())["seconds"]
        self.assertEqual(seconds, 3600 + ui.IDLE_LIMIT)

    def test_ghost_upload_profiles_are_moved_aside(self):
        d = self.dir / "profiles"
        d.mkdir()
        for name in ("tenzin", "tenzin_upload", "tenzin_upload_upload"):
            (d / f"{name}.json").write_text(json.dumps({"name": name}), encoding="utf-8")
            (d / f"{name}_attempts.jsonl").write_text("{}\n", encoding="utf-8")
        (d / "tenzin_upload_upload_upload.json").write_text('{"attempts": 5}', encoding="utf-8")  # a bookmark
        with mock.patch("app.profile.PROFILES_DIR", d):
            names = [p.name for p in Profile.list_all()]
        self.assertEqual(names, ["tenzin"])
        self.assertTrue((d / "tenzin_attempts.jsonl").exists())
        self.assertTrue((d / "ghosts" / "tenzin_upload_attempts.jsonl").exists())
        self.assertTrue((d / "ghosts" / "tenzin_upload_upload.json").exists())

    def test_ghost_learners_are_not_stored(self):
        ghost = Profile(self.dir / "anna_upload.json", {"name": "anna_upload"})
        self._attempt(1)
        ghost_uploader = telemetry.Uploader(ghost, self.url, KEY)
        with ghost.attempts_path.open("w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "attempt", "id": "g1", "date": "2026-12-01", "competency": "x",
                                "score": {"kind": "dichotomous", "correct": True}}) + "\n")
        self.assertTrue(ghost_uploader.flush())
        self.uploader.flush()
        self.assertEqual([r["learner"] for r in self._summary()["learners"]], ["Anna"])

    def test_why_speaking_turns_were_missed(self):
        def miss(n, **extra):
            event = {"type": "attempt", "id": f"s{n}", "date": "2026-12-01", "item": "w", "context": "warmup.review",
                     "competency": "speaking.pronunciation", "score": {"kind": "dichotomous", "correct": False},
                     **extra}
            with self.profile.attempts_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event) + "\n")
        miss(1)
        miss(2, heard_as="", mic_peak=0.01)
        miss(3, heard_as="", mic_peak=0.3)
        miss(4, heard_as="bahn", mic_peak=0.3)
        self.assertTrue(self.uploader.flush())
        why = {r["why"]: r["answers"] for r in self._summary()["pronunciation_misses"]}
        self.assertEqual(why, {"before diagnostics": 1, "mic too quiet": 1, "nothing recognised": 1,
                               "heard something else": 1})

    def test_osn_section_shows_time_and_exam_scores_per_subject(self):
        telemetry.log_event(self.profile, "osn_session", subject="biologi", mode="lesson", minutes=30.5,
                            answered=20, right=15, done=True)
        telemetry.log_event(self.profile, "osn_session", subject="biologi", mode="exam", exam="bio-k-1",
                            score=14.4, max=24, minutes=50, answered=24, questions=24, time_up=False)
        telemetry.log_event(self.profile, "osn_session", subject="kimia", mode="lesson", minutes=10)
        telemetry.log_event(self.profile, "session_end", day="2026-12-01", seconds=600)  # German: not in OSN
        self.assertTrue(self.uploader.flush())
        summary = self._summary()
        rows = {r["subject"]: r for r in summary["osn"]}
        self.assertEqual(set(rows), {"biologi", "kimia"})
        bio = rows["biologi"]
        self.assertEqual((bio["learner"], bio["lessons"], bio["exams"], bio["minutes"]), ("Anna", 1, 1, 80.5))
        self.assertEqual(rows["kimia"]["exams"], 0)
        (exam,) = summary["osn_exams"]
        self.assertEqual((exam["subject"], exam["exam"], exam["score"], exam["max"], exam["percent"]),
                         ("biologi", "bio-k-1", 14.4, 24, 60.0))

    def test_needs_attention_and_unchecked_answers(self):
        from datetime import date, timedelta
        day = lambda n: (date.today() - timedelta(days=n)).isoformat()  # noqa: E731

        def answer(n, ago, correct, **extra):
            event = {"type": "attempt", "id": f"n{n}", "date": day(ago), "item": "w", "competency": "vocabulary.production",
                     "score": {"kind": "dichotomous", "correct": correct}, **extra}
            with self.profile.attempts_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event) + "\n")
        for n in range(5):
            answer(n, 10, True)        # the week before: all right
        for n in range(5, 10):
            answer(n, 4, n == 5)       # this week: mostly wrong, and the last practice was 4 days ago
        answer(20, 1, True, grader="unchecked")  # not graded by anyone: no practice, no accuracy
        self.assertTrue(self.uploader.flush())
        summary = self._summary()
        (row,) = summary["needs_attention"]
        self.assertIn("no practice for 4 days", row["why"])
        self.assertIn("accuracy fell", row["why"])
        self.assertEqual(summary["learners"][0]["accuracy"], round(100 * 6 / 10, 1))  # the unchecked one is left out

    @unittest.skipUnless(hasattr(time, "tzset"), "needs a settable time zone")
    def test_days_since_practice_are_counted_in_local_dates(self):
        # a zone whose date differs from UTC's right now, as Jakarta's does until 07:00
        zone = "Etc/GMT-14" if datetime.now(timezone.utc).hour >= 10 else "Etc/GMT+12"
        self.addCleanup(time.tzset)  # runs after TZ is put back
        with mock.patch.dict(os.environ, {"TZ": zone}):
            time.tzset()
            day = (date.today() - timedelta(days=3)).isoformat()
            with self.profile.attempts_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"type": "attempt", "id": "z", "date": day, "item": "w",
                                    "score": {"kind": "dichotomous", "correct": True}}) + "\n")
            self.assertTrue(self.uploader.flush())
            (row,) = self._summary()["needs_attention"]
        self.assertEqual(row["why"], "no practice for 3 days")

    def test_offline_keeps_the_queue_and_resumes(self):
        self._attempt(1)
        down = telemetry.Uploader(self.profile, "http://127.0.0.1:9", KEY)  # nothing listens there
        self.assertFalse(down.flush())
        self.assertTrue(self.uploader.flush())
        self.assertEqual(self._summary()["learners"][0]["answers"], 1)

    def test_replaying_the_whole_log_adds_nothing(self):
        self._attempt(1)
        self.uploader.flush()
        telemetry._offsets_path(self.profile).unlink()  # e.g. the offsets file was lost
        self.uploader.flush()
        self.assertEqual(self._summary()["learners"][0]["answers"], 1)

    def test_wrong_key_is_refused_and_half_written_line_waits(self):
        self._attempt(1)
        with self.profile.attempts_path.open("a", encoding="utf-8") as f:
            f.write('{"type": "attempt", "id": "half')  # power cut mid-line
        self.assertFalse(telemetry.Uploader(self.profile, self.url, "wrong-key-wrong-key").flush())
        self.assertTrue(self.uploader.flush())
        self.assertEqual(self._summary()["learners"][0]["answers"], 1)

    def _settings(self, own=None, shipped=None, env=None):
        def write(name, data):
            path = self.dir / name
            if data is not None:
                path.write_text(json.dumps(data), encoding="utf-8")
            return path
        with mock.patch.object(telemetry, "SETTINGS_FILE", write("own.json", own)), \
                mock.patch.object(telemetry, "DEFAULT_FILE", write("shipped.json", shipped)), \
                mock.patch.dict("os.environ", env or {}, clear=True):
            return telemetry.server_settings()

    def test_off_without_any_settings(self):
        self.assertIsNone(self._settings())

    def test_on_by_default_from_the_shipped_file(self):
        shipped = {"url": "https://x.example/", "key": "up-key"}
        self.assertEqual(self._settings(shipped=shipped), ("https://x.example", "up-key"))

    def test_own_file_and_environment_override_the_shipped_one(self):
        shipped = {"url": "https://x.example", "key": "up-key"}
        self.assertEqual(self._settings({"key": "mine"}, shipped), ("https://x.example", "mine"))
        self.assertEqual(self._settings({"key": "mine"}, shipped, {"GTUTOR_ANALYTICS_KEY": "env"}),
                         ("https://x.example", "env"))

    def test_can_be_switched_off(self):
        shipped = {"url": "https://x.example", "key": "up-key"}
        self.assertIsNone(self._settings({"enabled": False}, shipped))
        self.assertIsNone(self._settings(None, shipped, {"GTUTOR_ANALYTICS": "off"}))

    def test_shipped_default_exists_and_is_upload_only(self):
        shipped = json.loads((telemetry.ROOT / "analytics_default.json").read_text(encoding="utf-8"))
        self.assertTrue(shipped["url"].startswith("https://") and len(shipped["key"]) >= 16)

    def test_upload_names_itself_so_cloudflare_lets_it_through(self):
        seen = {}

        def fake(request, timeout=0):
            seen.update(request.headers)
            raise OSError("stop here")
        with mock.patch("urllib.request.urlopen", fake):
            self.uploader._post("attempts", [b"{}"])
        self.assertTrue(seen.get("User-agent", "").startswith("gtutor-analytics"))


if __name__ == "__main__":
    unittest.main()
