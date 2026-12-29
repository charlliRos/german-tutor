"""The download and content-building tools: a stopped or mistyped run must not destroy or half-install anything."""
import contextlib
import http.client
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tools import build_zh_audio, download_speech_model, download_voice, review_claims, split_text, validate_zh

ROOT = Path(__file__).resolve().parent.parent


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)


class Downloads(Folder):
    def test_a_speech_model_stopped_while_unpacking_is_fetched_again(self):
        def download(url, target):
            with zipfile.ZipFile(target, "w") as z:
                z.writestr("model/a", "a")
                z.writestr("model/b", "b")

        def stopped(archive, path):
            archive.extract("model/a", path)
            raise KeyboardInterrupt

        model = self.dir / "model"
        with mock.patch.object(download_speech_model, "VOICES_DIR", self.dir), \
                mock.patch.object(download_speech_model, "download", download):
            with mock.patch.object(zipfile.ZipFile, "extractall", stopped), self.assertRaises(KeyboardInterrupt):
                download_speech_model._fetch("model", model)
            self.assertFalse(model.exists())  # or the next update would call it "already there" for ever
            download_speech_model._fetch("model", model)
        self.assertEqual(sorted(p.name for p in model.iterdir()), ["a", "b"])
        self.assertEqual([p.name for p in self.dir.iterdir()], ["model"])

    def test_a_connection_cut_short_is_an_ordinary_failed_download(self):
        with mock.patch("urllib.request.urlopen", side_effect=http.client.IncompleteRead(b"")), \
                self.assertRaises(OSError):
            download_voice.download("https://example.invalid/x", self.dir / "x")


class ContentTools(Folder):
    def test_a_word_order_answer_must_be_made_of_the_tiles(self):
        q = {"chunks": ["起来", "大家", "都", "笑了"], "answers": ["大家都笑起来了"]}
        self.assertTrue(validate_zh.check_order("x", q))
        good = {"chunks": ["起来了", "大家", "都", "笑"], "answers": ["大家都笑起来了"]}
        self.assertFalse(validate_zh.check_order("x", good))
        # the app compares exactly: a full stop the tiles don't have could never be typed
        self.assertTrue(validate_zh.check_order("x", {**good, "answers": ["大家都笑起来了。"]}))

    def test_a_wrong_recordings_folder_deletes_nothing(self):
        (self.dir / "audio").mkdir()
        (self.dir / "audio" / "keep.mp3").write_bytes(b"x")
        (self.dir / "words.json").write_text("[]", encoding="utf-8")
        with mock.patch.object(build_zh_audio, "ZH", self.dir):
            self.assertEqual(build_zh_audio.main(self.dir / "typo"), 1)
        self.assertTrue((self.dir / "audio" / "keep.mp3").exists())

    def test_splitting_text_never_overwrites_a_book(self):
        source, book = self.dir / "in.txt", self.dir / "01_book.json"
        source.write_text("Ein Satz.", encoding="utf-8")
        book.write_text("translated", encoding="utf-8")
        argv = ["split_text", str(source), str(book), "--title", "t", "--author", "a"]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            split_text.main()
        self.assertEqual(book.read_text(encoding="utf-8"), "translated")

    def test_ctrl_c_in_the_claim_review_keeps_the_decisions_made(self):
        claim = mock.Mock(key="k", kind="other", item="i", task="t", response="r", count=1, kids={"Kid"})
        second = mock.Mock(key="l", kind="other", item="j", task="t", response="s", count=1, kids={"Kid"})
        saved = []
        with mock.patch.object(review_claims.claims, "load_reviewed", return_value={}), \
                mock.patch.object(review_claims.claims, "collect", return_value=[claim, second]), \
                mock.patch.object(review_claims.claims, "save_reviewed", saved.append), \
                mock.patch.object(review_claims, "load_content"), \
                mock.patch.object(review_claims.Profile, "list_all", return_value=[]), \
                mock.patch("builtins.input", side_effect=["n", KeyboardInterrupt]), \
                mock.patch.dict(sys.modules, {"item_versions": mock.Mock()}), \
                self.assertRaises(KeyboardInterrupt):
            review_claims.main([])
        self.assertEqual(saved, [{"k": "rejected"}])

    def test_a_checkers_fix_is_not_recorded_as_ok(self):
        pilot, content = self.dir / "pilot", self.dir / "content" / "osn" / "kimia"
        for folder in (pilot, content / "cards", content / "items", self.dir / "tools"):
            folder.mkdir(parents=True)
        (self.dir / "tools" / "osn_pipeline.py").write_text("", encoding="utf-8")
        (content / "cards" / "t.json").write_text('{"cards": []}', encoding="utf-8")
        (content / "items" / "t.json").write_text('{"items": []}', encoding="utf-8")
        (pilot / "check-t-part-1.json").write_text(json.dumps(
            [{"id": "a", "verdict": "ok", "problem": ""}, {"id": "b", "verdict": "fix", "problem": "wrong key"}]))
        subprocess.run([sys.executable, str(ROOT / "tools" / "osn_workflow" / "finish.py"), str(pilot), "kimia", "t",
                        "m"], cwd=self.dir, check=True, capture_output=True)
        verdicts = json.loads((pilot / "t-verdicts.json").read_text())
        self.assertEqual([(v["id"], v["verdict"]) for v in verdicts], [("a", "ok"), ("b", "fix")])

    def test_the_benchmark_only_clears_its_own_profiles(self):
        data = self.dir / "out"
        data.mkdir()
        (data / "keep.txt").write_text("mine")
        script = self.dir / "s.json"
        script.write_text(json.dumps({"start": "2026-09-28", "days": 0, "pattern": ["right"], "data": str(data)}))
        subprocess.run([sys.executable, str(ROOT / "tools" / "bench_replay.py"), str(script)], check=True,
                       capture_output=True, timeout=120)
        self.assertTrue((data / "keep.txt").exists())
