"""Downloads are checked before they are installed."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import download_voice


class FakeResponse(io.BytesIO):
    def __init__(self, data, length):
        super().__init__(data)
        self.headers = {"Content-Length": str(length)}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Downloads(unittest.TestCase):
    def fetch(self, data, length, name="x.bin"):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("urllib.request.urlopen", lambda *a, **k: FakeResponse(data, length)):
            target = Path(tmp) / name
            try:
                download_voice.download("http://x", target)
            finally:
                exists, parts = target.exists(), list(Path(tmp).glob("*.part"))
            return exists, parts

    def test_complete_file_is_installed(self):
        self.assertEqual(self.fetch(b"abc", 3), (True, []))

    def test_cut_off_download_is_thrown_away(self):
        with self.assertRaises(OSError):
            self.fetch(b"ab", 3)

    def test_a_pinned_file_with_the_wrong_content_is_refused(self):
        with self.assertRaises(OSError):
            self.fetch(b"abc", 3, name="de_DE-thorsten-medium.onnx.json")
