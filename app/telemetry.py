"""Analytics upload (internal use): sends each kid's answer log and session events to the developers' server.

On by default: analytics_default.json (shipped with the app) holds the server address and an upload-only key.
A computer can override it in analytics.json next to config.json (not committed), or with the environment
variables GTUTOR_ANALYTICS_URL and GTUTOR_ANALYTICS_KEY. To turn it off: {"enabled": false} in analytics.json,
or GTUTOR_ANALYTICS=off.

What is sent: every line of data/profiles/<name>_attempts.jsonl (every answer, as the app logged it) and
<name>_telemetry.jsonl (session start/end with the day's counters). Each file is read from a saved offset, so a
line is sent once and nothing is lost while offline: the next try carries on where it stopped. The app never
waits for the network: uploads run in a background thread, and every failure is silent.
"""
from __future__ import annotations

import http.client
import json
import os
import platform
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import date
from pathlib import Path

from .attempts import _now  # one clock stamp for both logs
from .config import ROOT

SETTINGS_FILE = ROOT / "analytics.json"            # this computer's own settings (never committed)
DEFAULT_FILE = ROOT / "analytics_default.json"     # shipped with the app: server address + upload-only key
BATCH_LINES = 300
BATCH_BYTES = 1_500_000
INTERVAL = 60           # seconds between uploads while the app is open
MAX_BACKOFF = 900
TIMEOUT = 10


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def server_settings() -> tuple[str, str] | None:
    """(url, key) when analytics is on, else None. Order: environment variables, then this computer's
    analytics.json, then the address and upload-only key shipped with the app (so `gtutor update` is enough).
    {"enabled": false} in analytics.json, or GTUTOR_ANALYTICS=off, turns it off."""
    own = _read(SETTINGS_FILE)
    if own.get("enabled") is False or os.environ.get("GTUTOR_ANALYTICS", "").lower() in ("off", "0", "false"):
        return None
    shipped = _read(DEFAULT_FILE)
    url = os.environ.get("GTUTOR_ANALYTICS_URL") or own.get("url") or shipped.get("url") or ""
    key = os.environ.get("GTUTOR_ANALYTICS_KEY") or own.get("key") or shipped.get("key") or ""
    return (str(url).rstrip("/"), str(key)) if url and key else None


def _app_version() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                             timeout=2)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def telemetry_path(profile) -> Path:
    return profile.path.with_name(profile.path.stem + "_telemetry.jsonl")


def _offsets_path(profile) -> Path:
    """Where the upload bookmark is kept. Not .json: the profile list reads every *.json in the folder."""
    path = profile.path.with_name(profile.path.stem + "_upload.offsets")
    old = profile.path.with_name(profile.path.stem + "_upload.json")  # the first version used this name
    if old.exists() and not path.exists():
        try:
            os.replace(old, path)
        except OSError:
            pass
    return path


def _alive_path(profile) -> Path:
    """One tiny file, overwritten every minute while the app is open (not .json: see _offsets_path)."""
    return profile.path.with_name(profile.path.stem + "_alive.offsets")


def log_event(profile, type_: str, **fields) -> None:
    """Append a session event to the profile's telemetry log (uploaded with the answers)."""
    event = {"v": 1, "type": type_, "id": uuid.uuid4().hex, "at": _now(), "learner": profile.name, **fields}
    try:
        path = telemetry_path(profile)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError:
        pass


class Uploader:
    def __init__(self, profile, url: str, key: str, beat=None):
        self.profile, self.url, self.key, self.beat = profile, url, key, beat
        self.install = self._install_id()
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None

    def _install_id(self) -> str:
        """One id per kid per computer (kept in the profile), to tell the two kids' computers apart."""
        if not self.profile.data.get("install_id"):
            self.profile.data["install_id"] = uuid.uuid4().hex[:16]
        return self.profile.data["install_id"]

    def _sources(self) -> list[tuple[str, Path]]:
        return [("attempts", self.profile.attempts_path), ("telemetry", telemetry_path(self.profile))]

    def _load_offsets(self) -> dict:
        try:
            saved = json.loads(_offsets_path(self.profile).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(saved, dict):
            return {}
        return {k: v for k, v in saved.items() if type(v) is int and v >= 0}

    def _save_offsets(self, offsets: dict) -> None:
        path = _offsets_path(self.profile)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")  # two windows never write the same temp file
        tmp.write_text(json.dumps(offsets), encoding="utf-8")
        os.replace(tmp, path)

    def _post(self, source: str, lines: list[bytes]) -> bool:
        events = []
        for line in lines:
            try:
                events.append(json.loads(line))
            except ValueError:
                pass  # a damaged line is skipped, never retried forever
        body = json.dumps({"learner": self.profile.name, "source": source, "install": self.install,
                           "events": events}, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.url + "/ingest", data=body, method="POST", headers={
            "Content-Type": "application/json", "X-API-Key": self.key,
            "User-Agent": "gtutor-analytics/1"})  # Cloudflare refuses Python's default user agent (403)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                return response.status == 200
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
            return False

    def flush(self) -> bool:
        """Upload everything not sent yet. True when nothing is left waiting (or there was nothing). Never raises:
        it runs in the background, where an error would end the uploading without a word."""
        try:
            return self._flush()
        except Exception:
            return False

    def _flush(self) -> bool:
        with self.lock:
            offsets = self._load_offsets()
            for source, path in self._sources():
                while True:
                    try:
                        size = path.stat().st_size
                    except OSError:
                        break
                    start = offsets.get(source, 0)
                    if start > size:
                        start = 0  # the log was replaced: begin again (the server ignores repeats)
                    if start == size:
                        break
                    with path.open("rb") as f:
                        f.seek(start)
                        chunk = f.read(BATCH_BYTES + 1_000_000)
                    lines, used = [], 0
                    for line in chunk.splitlines(keepends=True):
                        if not line.endswith(b"\n"):
                            break  # still being written
                        if lines and (len(lines) >= BATCH_LINES or used + len(line) > BATCH_BYTES):
                            break
                        lines.append(line)
                        used += len(line)
                    if not lines:
                        break
                    if not self._post(source, lines):
                        return False
                    offsets[source] = start + used
                    self._save_offsets(offsets)
            return True

    def _run(self) -> None:
        wait = INTERVAL
        while not self.stop_event.wait(wait):
            if self.beat:
                self.beat()
            wait = INTERVAL if self.flush() else min(wait * 2, MAX_BACKOFF)

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="gtutor-analytics", daemon=True)
        self.thread.start()

    def finish(self) -> None:
        """Last upload when the app closes (a few seconds at most; the rest goes next time)."""
        self.stop_event.set()
        worker = threading.Thread(target=self.flush, daemon=True)
        worker.start()
        worker.join(TIMEOUT)


class Session:
    """One run of the app: logs session_start, uploads in the background, logs session_end."""

    def __init__(self, profile, settings: dict):
        self.profile = profile
        self.began = time.monotonic()
        self.uploader: Uploader | None = None
        self.id = uuid.uuid4().hex
        self._recover_last_session()
        server = server_settings()
        if server:
            self.uploader = Uploader(profile, *server, beat=self.beat)
        log_event(profile, "session_start", day=date.today().isoformat(), app=_app_version(),
                  os=platform.system(), python=platform.python_version(),
                  install=profile.data.get("install_id", ""),
                  budget_minutes=settings.get("session_minutes"))
        if self.uploader:
            self.uploader.start()

    def _recover_last_session(self) -> None:
        """A window closed without a clean exit leaves no session_end: the alive file says how long it ran."""
        path = _alive_path(self.profile)
        try:
            last = json.loads(path.read_text(encoding="utf-8"))
            log_event(self.profile, "session_end", id="end-" + str(last["session"]), day=str(last["day"]),
                      seconds=int(last["seconds"]), recovered=True)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        try:
            path.unlink()
        except OSError:
            pass

    def beat(self) -> None:
        """Called every minute by the uploader: remember how long this run has lasted so far, up to a few
        minutes after the last key (a window left open overnight isn't counted as practice)."""
        from .ui import IDLE_LIMIT, _last_key
        until = min(time.monotonic(), max(_last_key[0], self.began) + IDLE_LIMIT)
        try:
            _alive_path(self.profile).write_text(json.dumps(
                {"session": self.id, "day": date.today().isoformat(),
                 "seconds": round(until - self.began)}), encoding="utf-8")
        except OSError:
            pass

    def end(self) -> None:
        today = date.today()
        log_event(self.profile, "session_end", day=today.isoformat(),
                  seconds=round(time.monotonic() - self.began),
                  today=self.profile.day(today), words_known=len(self.profile.data.get("vocab", {})),
                  streak=self.profile.streak(today))
        try:
            _alive_path(self.profile).unlink()  # a clean exit: nothing to recover
        except OSError:
            pass
        if self.uploader:
            self.uploader.finish()


def begin(profile, settings: dict) -> Session | None:
    """Start analytics for this run (None when it is off or anything goes wrong: it never stops the app)."""
    if server_settings() is None:
        return None
    try:
        return Session(profile, settings)
    except Exception:
        return None
