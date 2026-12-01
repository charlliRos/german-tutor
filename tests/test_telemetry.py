"""Analytics upload: answers and session events reach the server once, offline loses nothing."""
import json
import tempfile
import threading
import unittest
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
        self.httpd = analytics_server.serve("127.0.0.1", 0, ":memory:", KEY)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.store = self.httpd.RequestHandlerClass  # handler closes over the store; query through a fresh summary
        self.uploader = telemetry.Uploader(self.profile, self.url, KEY)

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

    def test_off_without_settings(self):
        with mock.patch.object(telemetry, "SETTINGS_FILE", self.dir / "none.json"), mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(telemetry.server_settings())
            self.assertIsNone(telemetry.begin(self.profile, {}))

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
