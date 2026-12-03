# Class Chooser Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A first screen on `gtutor` to choose GTutor (German), OSN Biologi or OSN Kimia; the OSN picks show "coming soon".

**Architecture:** One function `choose_class()` in `app/main.py`, called in `main()` just before `choose_profile()` when no `--profile` and no command is given. It loops until GTutor is chosen; `q` raises `QuitSession` via `ui.keys`.

**Tech Stack:** Python, rich (`ui.console`, `Panel`), unittest + `unittest.mock`.

**Spec:** `docs/superpowers/specs/2026-12-03-class-chooser-design.md`

## Global Constraints

- Options and copy: "GTutor · Pilih kelas · Choose your class"; 1 "GTutor: German" (default), 2 "OSN Biologi" (coming soon), 3 "OSN Kimia" (coming soon). Coming-soon panel: class name as title, "Segera hadir! · Coming soon!", a line pointing to GTutor.
- Keys: Enter/1 → GTutor, 2, 3, q quits.
- Skipped when `--profile` is given or a command runs (`report`, `update`, `host`, `join`).
- Nothing saved, nothing sent to analytics for an OSN pick. No Fritz & Pip on the chooser.
- Run tests: `/tmp/gtenv/bin/python -m unittest discover tests` (build the env per `requirements.txt` if missing).

## Review Focus

- Pressing 2 then Enter then 2 again repeatedly: loops back each time, never crashes or exits.
- Typing `q` / `quit` on the chooser: leaves cleanly (QuitSession), console unlocked, no profile saved.
- `gtutor host` / `gtutor join ADDR` / `--profile Anna`: no chooser shown.
- Narrow terminal (< 75 cols): panel still readable (plain Panel, `expand=False`).
- Junk input ("4", "x"): `ui.keys` already re-asks; covered by `ui.keys`, no new test.

---

### Task 1: `choose_class()` and wiring into `main()`

**Files:**
- Modify: `app/main.py` (new function near `choose_profile`, line ~111; call in `main()` before line 515)
- Test: `tests/test_class_chooser.py` (new)

**Interfaces:**
- Produces: `choose_class() -> str` returning `"gtutor"` (only value for now); module constant `OSN_CLASSES = {"2": "OSN Biologi", "3": "OSN Kimia"}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_class_chooser.py`, patching `app.main.ui.keys` with a side_effect list and capturing `app.main.console.print`:
  - `test_enter_picks_gtutor`: keys → `[""]`; `choose_class() == "gtutor"`.
  - `test_one_picks_gtutor`: keys → `["1"]`; returns `"gtutor"`.
  - `test_osn_shows_coming_soon_then_back`: keys → `["2", "", "3", "", "1"]`; returns `"gtutor"`; printed output contains "OSN Biologi", "OSN Kimia" and "Coming soon" ; `ui.keys` called 5 times.
  - `test_quit_raises`: keys side_effect `QuitSession`; `assertRaises(QuitSession)`.
  - `test_main_skips_chooser_with_profile`: patch `choose_class`, `choose_profile` (raise `QuitSession`), `load_settings`, `load_content` (return object with `problems=[]`), `ui.lock_console` (return no-op); call `main(["--profile", "Anna"])`; assert `choose_class` not called. Same test with `main([])` asserts it is called once.
- [ ] **Step 2: Run** `/tmp/gtenv/bin/python -m unittest tests.test_class_chooser -v` — Expected: FAIL (`choose_class` missing).
- [ ] **Step 3: Implement** `choose_class() -> str` in `app/main.py`: print a plain `Panel` (border `"cyan"`, `expand=False`) with the spec copy; `ui.keys({"": "GTutor", "1": "GTutor", "2": "OSN Biologi", "3": "OSN Kimia"})`; for "2"/"3" print the coming-soon Panel titled with the class name and `ui.keys({"": "back to classes"})`, then loop. In `main()`: `if not args.profile and not args.command: choose_class()` right before `choose_profile(args.profile)` (inside the existing `try`, so `q` exits cleanly).
- [ ] **Step 4: Run** the new tests, then the whole suite. Expected: all pass (previous count + 6).
- [ ] **Step 5: Commit**
```bash
git add app/main.py tests/test_class_chooser.py docs/superpowers
git commit -m "Front page: choose GTutor, OSN Biologi or OSN Kimia (the OSN classes say coming soon)"
```
(message ends with the Co-Authored-By line)
