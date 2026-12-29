"""Download the offline speech recognizers (Vosk small models, German and Chinese, ~45 MB each) into voices/ (one time).

It lets the app check that a word or text was really said out loud. Usage: python tools/download_speech_model.py
"""
from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import VOICES_DIR  # noqa: E402
from app import listen  # noqa: E402
from app.zh import heard  # noqa: E402
from tools.download_voice import download  # noqa: E402

URL = "https://alphacephei.com/vosk/models/{}.zip"


def _fetch(name: str, folder: Path) -> None:
    if folder.exists():
        print(f"  {name}: already there")
        return
    VOICES_DIR.mkdir(exist_ok=True)
    archive = VOICES_DIR / f"{name}.zip"
    download(URL.format(name), archive)
    # Unpacked next to its place and moved there only when whole: a half-unpacked folder would look installed.
    unpacked = VOICES_DIR / f"{name}.unpack"
    shutil.rmtree(unpacked, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(unpacked)
    (unpacked / name).replace(folder)
    shutil.rmtree(unpacked)
    archive.unlink()
    print(f"  {name}: ready")


def main() -> int:
    _fetch(listen.MODEL_NAME, listen.MODEL_DIR)
    try:  # German speaking works without the Chinese one, so a failure here doesn't stop the setup
        _fetch(heard.MODEL_NAME, heard.MODEL_DIR)
    except OSError as exc:
        print(f"The Chinese speech checker couldn't be downloaded ({exc}). Run 'gtutor update' later.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OSError as exc:  # no network, or a download that failed its check
        print(f"Download failed: {exc}")
        sys.exit(1)
