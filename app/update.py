"""`gtutor update`: download the latest app, words and books from GitHub.

Progress in data/ is not tracked by git, so updating never touches it. Local edits to
tracked files (e.g. config.json) are stashed and re-applied around the pull.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys

from .config import ROOT, VOICES_DIR, load_settings
from .content import load_content
from .ui import console


def _requirements_hash() -> str:
    return _file_hash("requirements.txt") + _file_hash("requirements.lock")


def _install_libraries():
    """Install the exact, hash-checked versions in requirements.lock; if that can't be done on this computer, the
    ranges in requirements.txt."""
    if (ROOT / "requirements.lock").exists():
        locked = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--require-hashes", "-r",
                                 "requirements.lock"], cwd=ROOT)
        if locked.returncode == 0:
            return locked
    return subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt"], cwd=ROOT)


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def _file_hash(name: str) -> str:
    path = ROOT / name
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def _libraries_pending():
    """Left behind while new libraries aren't installed, so the next update tries again."""
    return ROOT / "data" / "libraries.pending"


def version() -> str:
    """The installed version (git commit), '' when it isn't a git copy."""
    return _git("rev-parse", "HEAD").stdout.strip() if shutil.which("git") and (ROOT / ".git").exists() else ""


def start_latest(argv: list[str]) -> int | None:
    """`gtutor --latest`: update first, then start. When the update changed the app, it starts again as a new
    process (the running one still has the old code loaded) and returns its exit code; None: carry on here.
    No internet or no git: it just starts the version that is here."""
    before = version()
    if run_update() != 0:
        console.print("[hint]Starting the version you have.[/]")
        return None
    if not before or version() == before:
        return None
    args = [a for a in argv if a != "--latest"]
    return subprocess.run([sys.executable, str(ROOT / "tutor.py"), *args], cwd=ROOT).returncode


def run_update() -> int:
    if not shutil.which("git") or not (ROOT / ".git").exists():
        console.print("[warn]This copy wasn't installed with git, so it can't update itself.[/]\n"
                      "Download the new ZIP from GitHub, unzip it over this folder, and keep your data/ folder.")
        return 1

    before = _git("rev-parse", "HEAD").stdout.strip()
    requirements_before = _requirements_hash()
    with console.status("Checking GitHub for updates…"):
        pull = _git("pull", "--ff-only", "--autostash")
    if pull.returncode != 0:
        console.print("[red]Update failed.[/] Git said:\n" + (pull.stderr or pull.stdout).strip())
        console.print("[hint]Your progress is safe. Nothing was changed. "
                      "If this keeps happening, send this message to whoever set up the app.[/]")
        return 1

    # Git reports success even when re-applying local edits clashes with the update, leaving
    # conflict markers (e.g. a broken config.json). Use the new file; the old edits stay in the stash.
    clashes = _git("diff", "--name-only", "--diff-filter=U").stdout.split()
    if clashes:
        _git("checkout", "HEAD", "--", *clashes)
        console.print(f"[warn]Your own changes to {', '.join(clashes)} clashed with the update, "
                      "so the new version is used. Make your changes again if you still need them.[/]\n"
                      "[hint](The old version is kept: 'git stash show -p' shows it.)[/]")

    after = _git("rev-parse", "HEAD").stdout.strip()
    if before == after:
        console.print("[green]Already up to date.[/]")
    else:
        changes = _git("log", "--format=  • %s", f"{before}..{after}").stdout.rstrip()
        console.print(f"[green]Updated![/] What's new:\n{changes}")
    pending = _libraries_pending()
    if _requirements_hash() != requirements_before:
        pending.parent.mkdir(parents=True, exist_ok=True)
        pending.touch()
    if pending.exists():
        console.print("Installing new libraries…")
        if _install_libraries().returncode != 0:
            console.print("[red]Installing libraries failed.[/] Run setup.bat (or ./setup.sh) to repair.")
            return 1
        pending.unlink(missing_ok=True)
    # Also when already up to date: an older updater may have pulled a version that needs a new download.
    _download_missing()
    if before != after:
        content = load_content()
        console.print(f"[hint]{len(content.words)} words and {len(content.books)} books ready.[/]")
    return 0


def _download_missing() -> None:
    settings = load_settings()
    for language, voice in (("German", settings["voice"]), ("Chinese", settings["zh_voice"])):
        if not (VOICES_DIR / f"{voice}.onnx").exists():
            console.print(f"Downloading the {language} voice…")
            subprocess.run([sys.executable, str(ROOT / "tools" / "download_voice.py"), voice], cwd=ROOT)
    from . import listen
    from .zh import heard
    if not (listen.MODEL_DIR.exists() and heard.MODEL_DIR.exists()):
        console.print("Downloading the speech checker…")
        subprocess.run([sys.executable, str(ROOT / "tools" / "download_speech_model.py")], cwd=ROOT)
