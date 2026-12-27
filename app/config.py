"""Paths and user-adjustable settings (config.json overrides DEFAULTS)."""
from __future__ import annotations

import json
import re
import sys
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT / "content"
VOCAB_DIR = CONTENT_DIR / "vocab"
BOOKS_DIR = CONTENT_DIR / "books"
VERBS_DIR = CONTENT_DIR / "verbs"
OSN_DIR = CONTENT_DIR / "osn"
VOICES_DIR = ROOT / "voices"
CONTENT_CACHE = ROOT / "data" / "content.cache"  # the loaded word bank and books (app/content.py)
PROFILES_DIR = Path(os.environ.get("GTUTOR_PROFILES") or ROOT / "data" / "profiles")  # tests use their own folder
CONFIG_FILE = ROOT / "config.json"

DEFAULTS = {
    # Minutes a day (warm-up + reading): the warm-up holds as many questions as fit at the kid's own pace,
    # due words first; the rest waits for tomorrow. A kid's profile can have its own "session_minutes".
    "session_minutes": {"weekday": 40, "weekend": 40},
    "warmup_start": 90,          # questions in the first warm-up (and never fewer)
    "warmup_max": 120,           # most questions in a warm-up (keeps a lesson near 40 minutes)
    "warmup_growth": 0.52,       # more questions per day practised (90 -> 120 in about 2 months of daily practice)
    "new_word_share": 0.25,      # part of the day's first warm-up that is new words
    "min_new_words": 3,          # at least this many new words per day, when the due reviews leave room
    "new_word_max": 10,          # at most this many new words per day (more are forgotten before they stick)
    # Slow start (spaced-repetition practice for typed recall: begin low, the review load arrives a week later):
    # day 1 has `new_word_start` new words, one more every `new_word_ramp_days` days practised, up to the max.
    "new_word_start": 5,
    "new_word_ramp_days": 3,
    # New words, new verb cards and new der/die/das cards share this many new items a day.
    "new_item_budget": 18,
    "bank_shares": {"daily": 0.6, "stem": 0.25, "admin": 0.15},  # mix of new words per word list
    "units_per_day": 2,          # new book paragraphs per day before asking "another one?"
    "speak_chance": 0.25,        # how often a word must be said into the microphone
    # Exercises for looking back (0 = never): read out loud, translate either way, listen and type a sentence,
    # shadow (hear a sentence, say it straight after).
    "reading_tasks": {"read_aloud": 1, "de2en": 1, "en2de": 1, "dictation": 1, "shadow": 1},
    "shadow_sentences": 5,       # sentences in a row when shadowing
    "look_back_sentences": 3,    # sentences in a row to translate when looking back at a paragraph
    "paragraph_reviews_per_session": 6,  # most earlier paragraphs to look back at in one session (oldest first)
    "verbs_per_day": 2,          # new irregular verbs (past + perfect) from the books, in the first warm-up
    "reading_words_per_day": 16,  # key words of read paragraphs added to the day's first warm-up (new or known)
    "due_cards_max": 30,         # most verb cards, and most der/die/das cards, to review in a day
    "genders_per_day": 5,        # most new der/die/das cards per day (nouns already started), plus the due ones
    "grammar_per_day": 12,       # grammar questions from real sentences in the day's first warm-up
    # Some warm-up questions about words already met use the word's example sentence instead:
    # fill the gap, or listen and type the sentence (shares of those questions; 0 = never).
    "sentence_tasks": {"gap": 0.2, "dictation": 0.1},
    "speech_check": True,        # check with offline speech recognition that words were really said
    # Find the other kids on the same Wi-Fi: see who's online, get "… just finished a warm-up" news,
    # challenge each other to a duel. It sends the kid's name and results to every computer on the Wi-Fi, so:
    # "ask" = each kid is asked once (and can change it in menu 8); true = always on; false = always off
    # (nothing is sent or received; typing the host's address for a duel still works).
    "share_on_wifi": "ask",
    "word_record_seconds": 3,
    "voice": "de_DE-thorsten-medium",
    "wifi_code": "",  # a family code, the same on every computer: only messages signed with it are accepted
    "show_content_problems": False,  # True: say at start how many content problems there are (for the teacher)
    "zh_voice": "zh_CN-huayan-medium",
    "zh_speed": 1.15,
    "zh_lesson_max_rounds": 3,   # most times the Chinese lesson goes through its words (stops at session_minutes)
    "zh_known_words": 200,       # a kid starts the Chinese class with this many first words counted as known
    "zh_lesson_words": 90,       # words in a Chinese daily lesson, however many the kid knows
    "zh_new_words": 8,           # new Chinese words a day to begin with; one more every 3 days practised ...
    "zh_new_words_max": 12,      # ... up to this many
    # "auto": the offline Piper voice, or the computer's own German voice if Piper can't run here (e.g. Windows
    # Smart App Control blocks it); "piper" or "system" to choose one.
    "voice_engine": "auto",
    "word_speed": 1.15,          # >1 is slower; words are read slowly for learners
    "text_speed": 1.0,
    "input_device": None,        # sounddevice device index/name, None = system default
    "output_device": None,
    "sound_effects": True,
    # Pictures in the terminal: "auto" (real pixels where the terminal can, else coloured blocks),
    # "sixel", "blocks" or "off" (written descriptions instead). Menu 7 can switch one computer to blocks.
    "pictures": "auto",
    # Seconds before the next question starts by itself after a right / a wrong or almost answer
    # (Enter goes on at once; any other key stops the clock).
    "auto_next": {"right": 1.5, "wrong": 4},       # retro sounds for right / wrong answers and for pressing Enter too fast
}


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _same_kind(key: str, value) -> bool:
    """Whether a value from config.json is the kind of thing the standard one is."""
    standard = DEFAULTS[key]
    if key == "session_minutes":  # one number, or {"weekday": …, "weekend": …}
        return _number(value) or isinstance(value, dict) and all(_number(v) for v in value.values())
    if key == "share_on_wifi":
        return value in (True, False, "ask")
    if standard is None:  # a sound device: a number or a name
        return True
    if isinstance(standard, bool):
        return isinstance(value, bool)
    if _number(standard):
        return _number(value)
    if isinstance(standard, dict):
        return isinstance(value, dict) and all(_number(v) for v in value.values())
    return isinstance(value, type(standard))


def load_settings() -> dict:
    settings = json.loads(json.dumps(DEFAULTS))
    if CONFIG_FILE.exists():
        try:
            with CONFIG_FILE.open(encoding="utf-8") as f:
                user = json.load(f)
            if isinstance(user, dict) and _number(user.get("wifi_code")):
                user["wifi_code"] = str(user["wifi_code"])  # a family code of digits, typed without quotes
            if not isinstance(user, dict):
                raise ValueError("it must be a list of settings in { }")
        except (ValueError, UnicodeDecodeError) as exc:  # a typo from hand-editing: don't lock the kid out
            where = f" near line {exc.lineno}" if isinstance(exc, json.JSONDecodeError) else ""
            print(f"config.json has a mistake{where} ({exc}). Using the standard settings for now.", file=sys.stderr)
            user = {}
        for key, value in user.items():
            if key.startswith("_"):
                continue
            if key in DEFAULTS and not _same_kind(key, value):  # "30" for 30 would stop the app mid-lesson
                print(f"config.json: '{key}' can't be {json.dumps(value)}. Using the standard setting.", file=sys.stderr)
                continue
            settings[key] = value
    for key in ("voice", "zh_voice"):  # a voice name becomes a file name: letters, digits, _ and - only
        if not isinstance(settings.get(key), str) or not re.fullmatch(r"[A-Za-z0-9_-]+", settings[key]):
            print(f"config.json: '{key}' isn't a voice name ({settings.get(key)!r}). Using {DEFAULTS[key]}.", file=sys.stderr)
            settings[key] = DEFAULTS[key]
    return settings
