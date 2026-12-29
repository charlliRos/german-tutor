"""Download an offline Piper voice into voices/ (one time, ~63 MB each).

Usage: python tools/download_voice.py [voice-name]   (default: the German voice in config)
The Chinese voice: python tools/download_voice.py zh_CN-huayan-medium
Browse other voices: https://huggingface.co/rhasspy/piper-voices/tree/main/de/de_DE
"""
from __future__ import annotations

import hashlib
import http.client
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import VOICES_DIR, load_settings  # noqa: E402

BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/{family}/{region}/{speaker}/{quality}/{name}{ext}?download=true"


# SHA-256 of the files the app is tested with. A file listed here must match, or it isn't installed.
# (Other voices still work: they only get the complete-download check.)
CHECKSUMS = {
    "de_DE-thorsten-medium.onnx": "fd270eb3d1ebf91d763f8a0f949b1b1bebdfefaea18c3aaf8577dd34536e064f",
    "de_DE-thorsten-medium.onnx.json": "e5bb7410dcbbcc0be6f4544f6bc66612b315ab5cb3099ec44bb46d860bc7cca9",
    "zh_CN-huayan-medium.onnx": "9929917bf8cabb26fd528ea44d3a6699c11e87317a14765312420be230be0f3d",
    "zh_CN-huayan-medium.onnx.json": "d521dc45504a8ccc99e325822b35946dd701840bfb07e3dbb31a40929ed6a82b",
    "vosk-model-small-cn-0.22.zip": "3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba",
    "vosk-model-small-de-0.15.zip": "b7e53c90b1f0a38456f4cd62b366ecd58803cd97cd42b06438e2c131713d5e43",
}


def download(url: str, target: Path) -> None:
    """Download to name.part, check it is complete (and matches CHECKSUMS), only then move it into place."""
    try:
        _download(url, target)
    except http.client.HTTPException as exc:  # the connection broke off: a failed download, not a crash
        raise OSError(f"{target.name}: the download stopped ({exc!r}). Run the update again.") from exc


def _download(url: str, target: Path) -> None:
    tmp = target.with_suffix(target.suffix + ".part")
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as response, tmp.open("wb") as out:
        total = int(response.headers.get("Content-Length", 0))
        done = shown = 0
        while chunk := response.read(1 << 16):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if total and done * 100 // total >= shown + 10:  # every 10%
                shown = done * 100 // total
                print(f"\r  {target.name}: {shown}%", end="", flush=True)
    expected = CHECKSUMS.get(target.name)
    if (total and done != total) or (expected and digest.hexdigest() != expected):
        tmp.unlink(missing_ok=True)
        raise OSError(f"{target.name}: the download is incomplete or not the expected file, so it was thrown away. "
                      "Run the update again; if it keeps failing, tell whoever set up the app.")
    tmp.replace(target)
    print(f"\r  {target.name}: done      ")


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else load_settings()["voice"]
    try:
        region, speaker, quality = name.split("-")  # de_DE-thorsten-medium
    except ValueError:
        print(f"Voice names look like de_DE-thorsten-medium, got {name!r}")
        return 1
    VOICES_DIR.mkdir(exist_ok=True)
    for ext in (".onnx.json", ".onnx"):
        target = VOICES_DIR / f"{name}{ext}"
        if target.exists() and target.stat().st_size > 0:
            print(f"  {target.name}: already there")
            continue
        download(BASE.format(family=region.split("_")[0], region=region, speaker=speaker, quality=quality, name=name, ext=ext), target)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OSError as exc:  # no network, or a download that failed its check
        print(f"Download failed: {exc}")
        sys.exit(1)
