# How the code is laid out

One Python program (`tutor.py` → `app/main.py`), no AI at runtime, no server needed (the analytics server in
`server/` is optional and separate). Plain text files in `content/` hold everything taught; each kid's progress is
a few files in `data/profiles/`.

## Start-up (`app/main.py`)
`main()` reads the arguments (`parse_args`), loads `config.json` (`app/config.py`), starts loading the German word
bank in a background thread (`_Background`, cached in `data/content.cache` by `content.load_content_cached`), asks
which class (German, Chinese, OSN Biologi, OSN Kimia), and runs it: `_run_german`, `_run_chinese` or `_run_osn`.
The voice loads in the background while the name is typed. `_close` always saves and ends analytics.

## The German class
| Area | Modules |
|---|---|
| Daily lesson and menu | `main.py` (menu, finish screens), `warmup.py` (words), `reading.py` (books), `exam_practice.py` + `exams.py` (A2/B1 exams), `resume.py` (carry on where you stopped), `repeats.py` ("again until it sticks") |
| Practice kinds | `verbs.py`, `genders.py`, `grammar.py`, `sentences.py` (gap in a sentence), `phrasecards.py` (gap cards from writing), `placement.py` |
| Learning rules | `srs.py` (Leitner boxes), `goals.py`, `coverage.py`, `graph.py` (skill graph), `attempts.py` (the answer log, only appended), `versions.py` (item versions) |
| Checking answers | `answers.py` (the typed-answer scorer; rules and test vectors in [TEXT_SCORER_SPEC.md](TEXT_SCORER_SPEC.md)), `writing_check.py`, `foul.py`, `claims.py` |
| Sound | `audio.py` (Piper voice, microphone), `listen.py` (Vosk speech check), `speaking.py`, `sfx.py`, `sysvoice.py` / `sysrecognize.py` (the computer's own voice and recogniser when Piper/Vosk are blocked), `phonemes.py`, `problemlog.py` |
| Screen | `ui.py` (prompts, keys, layout, paste lock), `clipboard.py`, `pictures.py`, `mascot.py` |
| Together on the Wi-Fi | `lan.py` (messages, the family code), `presence.py` (finding each other, sharing results), `duel.py` |
| Profile and reports | `profile.py` (one JSON per kid, journal, streaks), `report.py` (`gtutor report`), `telemetry.py` (optional analytics upload), `update.py` (`gtutor update`) |

## The Chinese class (`app/zh/`)
`lesson.py` (daily words), `daily.py` (stories and exam questions after the words), `grammar.py`, `stories.py`,
`exam.py`, `speak.py` + `heard.py` (speaking, toneless check), `hanzi.py` (typing characters), `pinyin.py`,
`recordings.py` (real word recordings), `flags.py` ("this looks wrong"), `menu.py`. Content is `content/zh/`
(see its README); built by `tools/build_zh*.py`.

## The OSN classes (`app/osn/`, Indonesian)
`schedule.py` (which atoms open, what is due), `lesson.py`, `ask.py` (one question + feedback), `exam.py` (a full
timed paper), `placement.py`, `milestones.py` (celebrations), `menu.py`, `answers.py` (numbers, formulas, B/S sets),
`evaluate.py` (safe arithmetic for calculation items), `content.py` (loader). Content is `content/osn/<subject>/`;
the writing and checking workflow is `tools/osn_workflow/LOOP.md`; status in [OSN_STATUS.md](OSN_STATUS.md).

## Things shared on purpose
- **One scorer** for every typed answer: `answers.py` (German and English). OSN has its own for numbers and
  formulas (`osn/answers.py`); Chinese compares pinyin/characters (`zh/pinyin.py`, `zh/hanzi.py`).
- **One streak counter:** `profile.day_streak` (German, Chinese and OSN days).
- **One party page:** `mascot.celebration` (German, Chinese and OSN pass their own cheers).
- **One scheduler for boxes:** `srs.apply_result` / `srs.apply_practice` (OSN uses them through `osn/schedule.py`).
- **One content loader per class**, and one validator each: `tools/validate_content.py`, `validate_zh.py`,
  `validate_osn.py`.

## Tests and checks
`python -m unittest discover -s tests -t .` (about 900 tests; GitHub Actions runs them on Python 3.10 and 3.12 and
runs the four validators). The scorer is pinned by `tests/vectors/text_scorer.json`. Tests use temporary folders;
`tests/__init__.py` keeps the problem log out of the real `data/`.

## Where things are saved
`data/profiles/<name>.json` (progress), `_attempts.jsonl` (every answer), `_journal.jsonl` (translations),
`data/crash.log`, `data/problems.log`, `data/content.cache`. All of `data/` is ignored by git.

## Other documents
[README.md](../README.md) (install, use, parents) · [CONTENT_FORMAT.md](../CONTENT_FORMAT.md) (how to add words, books,
OSN and Chinese content) · [LEARNING_DESIGN.md](LEARNING_DESIGN.md) · [RECOMMENDATIONS.md](RECOMMENDATIONS.md) ·
[SCHEDULER_POLICY.md](SCHEDULER_POLICY.md) · [OLR_INTEGRATION.md](OLR_INTEGRATION.md).

## Rules every daily lesson follows (German, Chinese, OSN)

- About 40 minutes (`session_minutes`): a planned size, not a quota. Quitting early is fine.
- The length does not grow with the words known: every review part has a daily limit.
- Stopping or closing the window loses nothing: opening the lesson again the same day carries on.
- The day counts once the main part is done (German warm-up words, Chinese words, OSN reviews and new atoms).
- A second lesson the same day brings other material.
