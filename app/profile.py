"""One progress file per kid: data/profiles/<name>.json (+ a translation journal and a log of every answer)."""
from __future__ import annotations

import json
import shutil
import time
import os
import re
from datetime import date, timedelta
from pathlib import Path

from . import srs
from .config import PROFILES_DIR


JOURNAL_MAX_BYTES = 2_000_000  # the translation journal is cut back to its newest JOURNAL_KEEP entries
JOURNAL_KEEP = 1500
_WINDOWS_DEVICES = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}


def day_streak(days: set[str], today: date, open_today: bool = True) -> int:
    """Days in a row ending today, or (open_today) ending yesterday when today isn't done yet. The one place every
    streak (German, Chinese, OSN) is counted."""
    d = today if today.isoformat() in days or not open_today else today - timedelta(days=1)
    n = 0
    while d.isoformat() in days:
        n += 1
        d -= timedelta(days=1)
    return n


class Profile:
    def __init__(self, path: Path, data: dict):
        self.path = path
        self.data = data
        self.restored = False  # loaded from the daily backup because the file was damaged
        self.is_new = False  # created in this run (shows the first-time welcome)
        for key, default in (("vocab", {}), ("books", {}), ("days", {}), ("current_book", None),
                             ("paragraph_reviews", {}), ("reading_words", []), ("verbs", {}), ("genders", {})):
            data.setdefault(key, default)

    @property
    def name(self) -> str:
        return self.data.get("name", self.path.stem)

    @property
    def journal_path(self) -> Path:
        return self.path.with_name(self.path.stem + "_journal.jsonl")

    @property
    def attempts_path(self) -> Path:
        """Every answer, only ever appended (see attempts.py)."""
        return self.path.with_name(self.path.stem + "_attempts.jsonl")

    @staticmethod
    def _has_name(path: Path) -> bool:
        data = json.loads(path.read_text(encoding="utf-8"))
        return isinstance(data, dict) and "name" in data

    @staticmethod
    def move_ghosts_aside() -> None:
        """Older versions listed the analytics bookmark `anna_upload.json` as a kid; a click made it a profile
        (and then `anna_upload_upload.json`, …) that uploaded under its own name. A profile whose name ends in
        _upload and whose base profile exists is one of those: move it and its files to data/profiles/ghosts/
        (kept, not deleted; the folder isn't read as profiles)."""
        try:
            stems = {p.stem for p in PROFILES_DIR.glob("*.json")}
        except OSError:
            return
        ghosts = []
        for path in sorted(PROFILES_DIR.glob("*.json")):
            stem = path.stem
            if stem.endswith("_upload") and stem[:-7] in stems:
                try:
                    named = Profile._has_name(path)
                except (OSError, ValueError):
                    continue
                if named:
                    ghosts.append(stem)
        for stem in ghosts:
            for suffix in (".json", "_attempts.jsonl", "_telemetry.jsonl", "_upload.offsets", "_alive.offsets",
                           "_upload.json"):
                path = PROFILES_DIR / (stem + suffix)
                if path.exists():
                    try:
                        (PROFILES_DIR / "ghosts").mkdir(exist_ok=True)
                        path.replace(PROFILES_DIR / "ghosts" / path.name)
                    except OSError:
                        pass

    @classmethod
    def list_all(cls, unreadable: list[Path] | None = None) -> list["Profile"]:
        """All profiles. A damaged file is skipped (and added to `unreadable`) so the other kids still work."""
        profiles = []
        cls.move_ghosts_aside()
        for path in sorted(PROFILES_DIR.glob("*.json")):
            if path.stem.endswith("_upload"):  # an old analytics bookmark, not a kid (it has no "name")
                try:
                    if not cls._has_name(path):
                        continue
                except (OSError, ValueError):
                    continue
            try:
                profiles.append(cls.load(path))
            except (OSError, ValueError, AttributeError):
                if unreadable is not None:
                    unreadable.append(path)
        return profiles

    @staticmethod
    def last_used(profiles: list["Profile"]) -> "Profile | None":
        """The profile saved most recently (every lesson step saves, so this is whoever practised last)."""
        return max(profiles, key=lambda p: p.path.stat().st_mtime, default=None)

    @classmethod
    def load(cls, path: Path) -> "Profile":
        try:
            with path.open(encoding="utf-8") as f:
                return cls(path, json.load(f))
        except (json.JSONDecodeError, UnicodeDecodeError):
            backup = path.with_suffix(".bak")
            if not backup.exists():
                raise
            with backup.open(encoding="utf-8") as f:  # the last good copy (at most a day old)
                data = json.load(f)
            os.replace(path, path.with_suffix(".damaged"))  # kept, in case someone wants to look
            profile = cls(path, data)
            profile.restored = True
            print(f"Note: {path.name} was damaged; restored yesterday's copy (the damaged file is kept as .damaged).")
            profile.save()
            return profile

    @classmethod
    def open_or_create(cls, name: str, save: bool = True) -> "Profile":
        name = name.strip()
        legacy = PROFILES_DIR / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name).strip('_').lower() or 'student'}.json"
        if legacy.exists() and cls.load(legacy).name.casefold() == name.casefold():
            return cls.load(legacy)  # created before file names kept letters like ü
        slug = re.sub(r"[^\w-]+", "_", name).strip("_").lower() or "student"
        if slug in _WINDOWS_DEVICES:  # "Con", "Nul" ...: on Windows con.json is the console, not a file
            slug += "_kid"
        n = 1
        while True:
            path = PROFILES_DIR / (f"{slug}.json" if n == 1 else f"{slug}_{n}.json")
            if not path.exists():
                break
            existing = cls.load(path)
            if existing.name.casefold() == name.casefold():
                return existing
            n += 1  # a different student already uses this file name
        profile = cls(path, {"name": name, "created": date.today().isoformat()})
        profile.is_new = True
        if save:  # save=False (teacher preview): the new profile stays in memory only
            profile.save()
        return profile

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            try:
                os.chmod(self.path.parent, 0o700)
            except OSError:
                pass
        self._daily_backup()
        tmp = self.path.with_suffix(f".{os.getpid()}.tmp")  # two windows never write the same temp file
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))  # compact: 6x faster than indented, and it runs after every answer
            f.flush()
            os.fsync(f.fileno())  # on disk before it replaces the old file, so a power cut can't leave it empty
        for wait in (0.1, 0.3, None):
            try:
                os.replace(tmp, self.path)
                break
            except PermissionError:  # Windows: a virus scanner or cloud sync holds the file for a moment
                if wait is None:
                    raise
                time.sleep(wait)
        if os.name == "posix":  # a kid's results are for the family, not for other users of the computer
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass

    def _daily_backup(self) -> None:
        """Before the first save of a day replaces the file, keep the old one as <name>.bak (it was readable then)."""
        backup = self.path.with_suffix(".bak")
        try:
            if self.path.exists() and (not backup.exists() or
                                       date.fromtimestamp(backup.stat().st_mtime) < date.today()):
                json.loads(self.path.read_text(encoding="utf-8"))  # never back up a damaged file
                shutil.copyfile(self.path, backup)
        except (OSError, ValueError):
            pass

    def word_state(self, word_id: str) -> dict:
        return self.data["vocab"].setdefault(word_id, srs.new_state())

    def book_state(self, book_id: str) -> dict:
        return self.data["books"].setdefault(book_id, {"next": 1})

    def day(self, today: date) -> dict:
        """Today's counters (read-only: an empty dict until something is practised)."""
        return self.data["days"].get(today.isoformat(), {})

    def count(self, today: date, **amounts: int) -> None:
        day = self.data["days"].setdefault(
            today.isoformat(), {"words": 0, "right": 0, "almost": 0, "new": 0, "units": 0, "warmups": 0})
        for key, amount in amounts.items():
            day[key] = day.get(key, 0) + amount

    def add_time(self, today: date, seconds: int) -> None:
        """Practice time, only on days something was practised (opening a lesson and quitting adds nothing)."""
        day = self.data["days"].get(today.isoformat())
        if day is not None and seconds > 0:
            day["seconds"] = day.get("seconds", 0) + seconds

    def practice_days(self, before: date) -> int:
        """Days with a finished warm-up before the given day (drives the warm-up size)."""
        return sum(1 for d, c in self.data["days"].items() if d < before.isoformat() and c.get("warmups", 0))

    @staticmethod
    def practised(counts: dict) -> bool:
        """A practice day: a finished warm-up or a finished paragraph (the streak and the report both use this)."""
        return bool(counts.get("warmups", 0) or counts.get("units", 0))

    def streak(self, today: date) -> int:
        """Consecutive practice days up to today (or yesterday, if today hasn't been practised yet)."""
        return day_streak({d for d, c in self.data["days"].items() if self.practised(c)}, today)

    def chinese_days(self) -> set[str]:
        """Days with a finished Chinese lesson (kept apart from the German days)."""
        days = (self.data.get("zh") or {}).get("days") or {}
        return {d for d, c in days.items() if c.get("done")}

    def chinese_streak(self, today: date) -> int:
        """Days in a row with a finished Chinese lesson (today may still be open)."""
        return day_streak(self.chinese_days(), today)

    def add_journal(self, entry: dict) -> None:
        self.journal_path.parent.mkdir(parents=True, exist_ok=True)
        with self.journal_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        try:
            big = self.journal_path.stat().st_size > JOURNAL_MAX_BYTES
        except OSError:
            big = False
        if big:  # keep the newest entries only, so the file doesn't grow for years
            kept = self.read_journal(JOURNAL_KEEP)
            tmp = self.journal_path.with_suffix(".tmp")
            tmp.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in kept), encoding="utf-8")
            tmp.replace(self.journal_path)

    def read_journal(self, limit: int | None = 10) -> list[dict]:
        """The newest `limit` entries (all of them for None). Only the end of the file is read for a small limit."""
        if not self.journal_path.exists():
            return []
        if limit is None:
            data = self.journal_path.read_bytes()
        else:
            with self.journal_path.open("rb") as f:
                f.seek(0, 2)
                size = f.tell()
                want = max(64 * 1024, limit * 4096)
                f.seek(max(0, size - want))
                data = f.read()
                if size > want:  # the first line is cut in the middle: drop it
                    data = data.partition(b"\n")[2]
        entries = []
        for line in data.decode("utf-8", errors="replace").splitlines():
            try:
                entries.append(json.loads(line))
            except ValueError:
                pass  # a half-written line (e.g. the computer turned off mid-save)
        return entries if limit is None else entries[-limit:]
