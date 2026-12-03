# OSN Classes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build OSN Biologi and OSN Kimia as real classes (engine + full OSN-K syllabus with OSN-P stretch, all fact-checked), hidden behind `released` until the design's completion checklist is true.

**Architecture:** New package `app/osn/` reusing `ui`, `Profile`, `attempts`, `srs`, `telemetry`, `pictures`. Content is JSON under `content/osn/<subject>/`, produced by a four-stage agent pipeline (Sonnet maps, Sonnet writes in chunks, a separate Sonnet fact-checks blind, `tools/validate_osn.py` checks format) run topic by topic.

**Tech Stack:** Python 3, rich, unittest + unittest.mock; Workflow/Agent tool for the content pipeline (models: `sonnet` for mapping, writing and checking — user asked for no Fable to save tokens; `haiku` only for mechanical merging if useful).

**Spec:** `docs/superpowers/specs/2026-12-03-osn-classes-design.md` (section numbers below refer to it).

## Global Constraints

- German course behaviour unchanged; the whole existing suite stays green: `/tmp/gtenv/bin/python -m unittest discover tests`.
- All OSN student-facing text in Indonesian. Subjects: `biologi`, `kimia`.
- Content never executed: calculation formulas go through `app/osn/evaluate.py` only.
- Ladder from `app/srs.py` unchanged (boxes 1–7, intervals 1/3/7/16/35/75/150).
- OSN progress lives in `profile.data["osn"][subject]`; answers via `attempts.record(..., competency="osn-<subject>")`.
- Telemetry: answers already upload through the attempt log (competency `osn-<subject>`); add only `osn_session` events; light (no heartbeats).
- New-atom cap: `ceil(K_not_started / (days_to_exam − 30))` clamped 4–12; default 8 with no exam date; then GTutor-style adaptation.
- K atoms open before any P atom; prerequisites must be at box ≥ 2.
- Confidence keys 1 = yakin, 2 = ragu; right+ragu → `ALMOST`.
- Classes stay "coming soon" until `released: true` in `syllabus.json`; `gtutor --osn-preview` opens unreleased classes.
- Every commit is pushed straight away (`git push`). Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

- Content with a broken item (missing explanation, bad formula) reaching a kid: loader must skip it with a logged problem, never crash mid-lesson.
- Calculation answers typed with comma decimals (`0,25`), scientific notation (`1.2e-3`, `1,2×10^-3`) or a unit: accepted when within tolerance.
- A kid who skips many days: due pile capped by `session_minutes`, no new atoms while catching up.
- Ctrl+C / `q` mid-lesson or mid-exam: progress so far saved, attempts logged, no traceback.
- Exam date in the past or < 30 days away: cap falls back to 12, no division by zero or negative days.

---

## Part A — Engine (TDD; each task ends with full suite green, commit, push)

Test fixtures: a tiny hand-written subject in `tests/fixtures/osn/demo/` (2 topics, 6 atoms incl. 1 P atom and a prereq chain, one item of each kind, cards, one 4-question exam) created in Task 1 and used by all engine tests.

### Task 1: Content model and loader

**Files:** Create `app/osn/__init__.py`, `app/osn/content.py`, `tests/fixtures/osn/demo/…`, `tests/test_osn_content.py`. Modify `app/config.py` (add `OSN_DIR = CONTENT_DIR / "osn"`), `CONTENT_FORMAT.md` (OSN section, field list from spec 6.1/5.2).

**Interfaces — Produces:**
- `@dataclass Atom(id, topic, title, prereqs: list[str], level: "K"|"P", weight: int, kind: "fact"|"concept"|"skill")`
- `@dataclass Topic(id, title, atoms: list[str])`
- `@dataclass Card(atom: str, title: str, body: str, picture: str | None)`
- `@dataclass Statement(text, truth: bool, atom, why, true_version: str | None, misconception: str | None)`
- `@dataclass Item(id, kind: "bs"|"mc"|"calc", topic, atoms: list[str], stem, statements: list[Statement], options: list[dict], answer, template: dict | None, explanation: str, exam_only: bool)`
- `@dataclass ExamFormat(questions: int, minutes: int, kinds: list[str], source: str, scoring: dict)` — `scoring` holds the official rule, e.g. `{"bs": {"4": 1.0, "3": 0.6, "2": 0.2, "1": 0, "0": 0}, "mc": {"right": 1, "wrong": 0, "blank": 0}}` (statements right → points); filled from the Panduan in Task 11; demo fixture carries one.
- `is_released(name: str, root: Path = OSN_DIR) -> bool` — reads only the `released` key of `syllabus.json`; missing/corrupt file → False; never raises (used on every start, must stay cheap).
- `@dataclass Subject(name, title, released: bool, topics: dict[str, Topic], atoms: dict[str, Atom], cards: dict[str, Card], items: dict[str, Item], exams: list[dict], exam_format: ExamFormat, problems: list[str])`
- `load_subject(name: str, root: Path = OSN_DIR) -> Subject` — bad files/items go to `problems`, never raise.

- [ ] Step 1: tests `test_loads_demo` (counts match fixture), `test_bad_item_skipped_with_problem` (an item without explanation → not in `items`, one problem naming its id), `test_missing_subject_is_empty_unreleased`, `test_is_released_corrupt_file_false`, `test_exam_format_scoring_loaded`.
- [ ] Step 2: run → FAIL (no module).
- [ ] Step 3: implement.
- [ ] Step 4: run module tests + full suite → PASS.
- [ ] Step 5: commit + push.

### Task 2: Safe evaluator, calculation templates, answer checking

**Files:** Create `app/osn/evaluate.py`, `app/osn/answers.py`, `tests/test_osn_evaluate.py`.

**Interfaces — Produces:**
- `evaluate(expr: str, env: dict[str, float]) -> float` — `ast` parse; allowed: numbers, names from env and constants (`pi, e, R=8.314, F=96485, NA=6.022e23, Kw=1e-14`), `+ - * / **`, unary `-`, calls `log` (base 10), `ln`, `exp`, `sqrt`, `abs`, `round`. Anything else → `ValueError`.
- `instantiate(template: dict, rng: random.Random) -> dict` → `{"values", "answer", "steps": [{"text", "value"}], "unit", "tolerance"}`; template fields: `vars: {name: [lo, hi, decimals]}`, `answer: expr`, `steps: [{text, expr}]`, `unit`, `tolerance` (default 0.01).
- `parse_number(text: str) -> float | None` (comma decimals, `e`, `×10^`, trailing unit ignored).
- `check_number(text, answer, tolerance) -> bool`; `normalize_formula(text) -> str` (case kept, spaces/`_`/`^` removed, unicode sub/superscripts mapped).
- `check_bs(text: str, truths: list[bool]) -> list[bool]` (accepts `BSSB`, `b s s b`, `TFFT`).

- [ ] Step 1: tests: `evaluate("log(x)", {"x":100}) == 2`; `__import__`/attribute/lambda → ValueError; `instantiate` same seed → same values, answer equals evaluate of answer expr; `parse_number("1,2×10^-3") == 0.0012`; `check_number("0,25 M", 0.2512, 0.01)` True; `normalize_formula("H₂SO₄") == normalize_formula("H2SO4")`; `check_bs("b s s b", [True,False,False,True]) == [True]*4`.
- [ ] Steps 2–5: fail, implement, pass + suite, commit + push.

### Task 3: Format validator

**Files:** Create `tools/validate_osn.py`, `tests/test_validate_osn.py`.

**Interfaces — Produces:** `check_subject(name: str, root: Path = OSN_DIR, require_reviews: bool = True) -> list[str]` (errors); CLI `python tools/validate_osn.py [subject] [--no-reviews]` prints errors, exit 1 if any.
Rules (spec 6.3 stage 4 + 6.2): JSON schema per file; unique stable ids; prereqs exist, no cycles; every atom: 1 card, ≥3 items, ≥1 in exam kinds; Kimia skill atoms ≥1 calc template; every false statement has `true_version` + `misconception`; every mc wrong option has `misconception`; every item/statement has `why`/explanation; no duplicate stems (normalised); every template evaluates for 20 random draws and at range ends; every exam references existing `exam_only` items and matches `exam_format.questions`; with `require_reviews`, every item and card has review verdict `ok`.

- [ ] Step 1: tests: demo fixture → `[]`; mutated copies (in a temp dir) each produce exactly the expected error: cycle, missing card, false statement without true_version, template dividing by zero at range end, exam count mismatch, missing review.
- [ ] Steps 2–5.

### Task 4: Scheduler

**Files:** Create `app/osn/schedule.py`, `tests/test_osn_schedule.py`.

**Interfaces — Consumes:** Task 1 `Subject`. **Produces:**
- `state(profile, subject) -> dict` → `profile.data["osn"][subject]` with keys `atoms: {id: srs state}`, `exam_date: str|None`, `days: {}`, `exams: []`.
- `open_atoms(subj: Subject, atoms: dict) -> list[str]` — not started, prereqs at box ≥ 2, all K before P, then weight desc, then syllabus order.
- `new_cap(k_left: int, exam_date: date|None, today: date) -> int` — spec formula, clamp 4–12, default 8, past/<31 days → 12.
- `adapt(cap: int, recent: list[str], overdue: int) -> int` — 0 while overdue > 2 days of reviews; −2 when recent right rate < 70%; +1 when > 92%.
- `due_atoms(atoms: dict, today: date, rng) -> list[str]` — due ≤ today, most overdue first, then shuffled within the same day to interleave topics.
- `record(profile, subj, item, atom_outcomes: dict[str, str], today, context: str, response: str)` — `srs.apply_result` per atom, `attempts.record(... competency=f"osn-{subj.name}", subcompetency=topic, schedule="result", store=f"osn-{subj.name}")` (`attempts.rebuild` only replays stores in `attempts.STORES`, so OSN lines are skipped there and German boxes stay untouched), and implicit credit: for a right answer, prereqs of the item's atoms that are due within 3 days get `due` moved as if answered right (box unchanged).

- [ ] Step 1: tests per function, including: P atom never opens while a K atom is open; atom with prereq at box 1 not open; `new_cap(1000, today+150d, today) == 9`; past date → 12; implicit credit moves a due prereq; attempts file gets one line per call; `attempts.rebuild` over a log mixing German and OSN events gives the same German states as the German events alone.
- [ ] Steps 2–5.

### Task 5: Asking a question and feedback

**Files:** Create `app/osn/ask.py`, `tests/test_osn_ask.py`.

**Interfaces — Consumes:** Tasks 1, 2. **Produces:**
- `@dataclass Result(item_id, right: bool, sure: bool, per_atom: dict[str, str], response: str)`
- `ask_item(item: Item, subj: Subject, rng, feedback: bool = True, faded: int = 0) -> Result` — renders stem; bs: types 4 letters; mc: letter A–E; calc: instantiate, number (+unit) or formula; then confidence 1/2 (skipped in exam mode); per-atom outcome CORRECT / ALMOST (right+ragu) / WRONG (a bs statement wrong → its atom WRONG).
- `show_feedback(item, result, subj)` — spec 5.3 exactly: right+yakin → one line + `[Enter] lanjut [p] penjelasan [k] kartu`; else full: per statement ✓/✗ + why + true version; mc why right + chosen option's misconception; calc worked steps with the kid's numbers.
- `show_card(card: Card, settings)`; `twin(item, subj, used: set[str]) -> Item | None` (another item sharing an atom, not `exam_only`, not in `used`).
- `worked_example(item, rng)` and `faded` param: `faded=n` blanks the last n steps, each typed and checked with `check_number`.

- [ ] Step 1: tests with `ui.ask`/`ui.keys` patched: bs all right + yakin → short feedback printed (no "Salah"); bs one wrong → full feedback contains that statement's `true_version`; mc wrong shows chosen option's misconception; calc accepts `0,25`; right+ragu → per_atom ALMOST; twin never returns the same item or an exam_only item.
- [ ] Steps 2–5.

### Task 6: Daily lesson

**Files:** Create `app/osn/lesson.py`, `tests/test_osn_lesson.py`.

**Interfaces — Consumes:** Tasks 4, 5. **Produces:** `run_lesson(ctx: OsnContext) -> dict` (summary counts) and `@dataclass OsnContext(settings, subject: Subject, profile, rng, today, preview: bool)`.
Flow (spec 5.4): review due (≈25% of `session_minutes`, by `attempts.seconds_per_item`) → new atoms up to `adapt(new_cap(...))`: card, skill atoms worked → faded(1) → solo, 2 checks → exam-format set (≈25%) from started atoms weakest first → misses again until right (twin first) → `telemetry.log_event(profile, "osn_session", subject, minutes, answered, right)`. `QuitSession` saves and re-raises.

- [ ] Step 1: tests with a scripted answerer (patch `ask.ask_item` returning Results): new atoms respect cap and K-before-P; a missed atom is asked again (via twin) before the lesson ends; time budget stops reviews; quitting mid-lesson leaves states saved and attempts logged.
- [ ] Steps 2–5.

### Task 7: Practice exam

**Files:** Create `app/osn/exam.py`, `tests/test_osn_exam.py`.

**Interfaces — Produces:** `run_exam(ctx: OsnContext, exam: dict) -> dict` (score, per-topic). Timer from `exam_format.minutes` shown in each question header; no feedback until the end; then a review list (`[n]` to open question n with full feedback and card); scoring read from `exam_format.scoring` (bs: points by number of statements right; mc: right/wrong/blank), never hard-coded; results appended to `state["exams"]`; misses fed to scheduling as WRONG on their atoms.

- [ ] Step 1: tests: no feedback printed during the exam; bs scoring follows `exam_format.scoring` (fixture rule, 3 of 4 right → 0.6); time up ends the exam and unanswered count as wrong; result stored.
- [ ] Steps 2–5.

### Task 8: OSN menu, progress, placement, exam date, routing

**Files:** Create `app/osn/menu.py`, `app/osn/placement.py`, `tests/test_osn_menu.py`. Modify `app/main.py` (`choose_class` shows "coming soon" only for unreleased subjects unless preview; returns `"gtutor" | "biologi" | "kimia"`; `main()` adds `--osn-preview`, routes OSN to `osn.menu.run(subject, profile, settings, preview)` without loading `Audio`), `tests/test_class_chooser.py`.

**Interfaces — Produces:** `run(subject: str, profile, settings, preview: bool) -> None`; menu 1 Pelajaran hari ini, 2 Latihan ujian, 3 Kartu belajar, 4 Kemajuan saya (per topic started/learned/total, exam scores, weakest misconceptions, `t` set exam date), 5 Placement; first visit asks the OSN-K date (Enter = skip). The OSN path never runs GTutor's onboarding (German welcome, mic test, "Do you already know some German?" placement, goals); `choose_class` decides released-ness with `content.is_released` only. `placement.run(ctx) -> list[str]` — per topic, 2 questions from its highest-weight atoms; both right → that topic's K atoms with no wrong answer seeded box 2, due within 14 days.

- [ ] Step 1: tests: unreleased + no preview → coming soon (existing test still passes); unreleased + preview → returns `"biologi"`; released → returns subject; `main(["--osn-preview"])` with chooser returning `"kimia"` calls `osn.menu.run` and never constructs `Audio`; first visit asks date and stores ISO date; placement seeds box 2; a corrupt `content/osn/*/syllabus.json` still shows the chooser and starts GTutor; a new profile created via the OSN path never calls `main.welcome`, `goals.choose` or German `placement.run`.
- [ ] Steps 2–5.

### Task 9: Parent report

**Files:** Modify `app/report.py`; Test `tests/test_osn_report.py`.
**Produces:** `osn_lines(profile, subjects: dict[str, Subject]) -> list[str]` added to each kid's report when they have OSN data: per subject coverage (K atoms learned/total), last 3 practice-exam scores vs `settings.get("osn_target", 70)`%, minutes per day last 7 days.
- [ ] Steps 1–5 (test: profile with OSN state prints the lines; profile without prints none).

### Task 9b: Fritz & Pip celebrations (spec 5.5)

**Files:** Create `app/osn/milestones.py`, `tests/test_osn_milestones.py`. Modify `app/mascot.py` (`celebration` gains optional `cheers: list[tuple[str, str]] | None = None` and `proud: str | None = None`; defaults keep the German page byte-for-byte), `app/osn/lesson.py` and `app/osn/exam.py` (call at the end), `tests/test_celebration.py` (German page unchanged).

**Interfaces — Produces:** `reached(subject: Subject, osn: dict, today: date, exam_result: dict | None = None) -> list[str]` returns Indonesian lines for milestones newly reached and records their keys in `osn["milestones"]` (list); keys: `lesson:<iso date>` (only lessons that ran to the end), `topic:<topic id>`, `exam:<n>` (+ `best` line when the score beats every earlier one), `coverage:25|50|75|100` (K atoms with box ≥ 3), `streak:7|30|100` (consecutive days with a finished lesson, from `osn["lesson_days"]`). `celebrate(console, name, lines, width)` prints one `mascot.celebration` page with Indonesian cheers (e.g. "Hebat!", "Luar biasa!") and "Fritz & Pip bangga padamu!".

- [ ] Step 1: tests: German `celebration()` output unchanged for a fixed rng; finishing a lesson gives the lesson line once per day; a topic whose atoms all reach box 3 gives its line once, never again; 3 of 6 demo K atoms learned → `coverage:50` reached and 25 too if not yet shown, in one page; streak of 7 days → streak line; exam with a better score → personal-best line; quitting mid-lesson gives no lesson celebration.
- [ ] Steps 2–5.

## Part B — Content pipeline

The pipeline is run with the Workflow tool (user opted in to agents). Prompts live in `tools/osn_prompts/` so every batch uses the same instructions. Writers never see the checker's prompt; checkers get the item file + `syllabus.json` + the atom's card.

### Task 10: Prompts and merge helper

**Files:** Create `tools/osn_prompts/map.md`, `map_check.md`, `write.md`, `check.md`, `exam.md`; `tools/osn_pipeline.py`; `tests/test_osn_pipeline.py`.
- Writers get 5–8 atoms per call (never a whole topic) so replies are not truncated.
- The checker is blind first: it answers every B/S statement, MC question and calc item itself without the key, then compares; any disagreement is a `fix`. Only after that does it review explanations, cards and misconceptions.
- Prompts state: Indonesian; OSN-K level depth for K atoms; original text only (no copying past papers); exact JSON shapes from `CONTENT_FORMAT.md`; misconception-based false statements; `why` on everything; Kimia templates in evaluator grammar; checker returns `{"id", "verdict": "ok"|"fix", "problem"}` per item/card and recomputes every template answer with `python -I tools/osn_pipeline.py eval`.
- `osn_pipeline.py` CLI: `todo <subject>` (topics lacking material or `ok` reviews, JSON list), `merge <subject> <topic> <file>` (write cards/items for a topic, bump `content/item_versions.json`), `review <subject> <topic> <file>` (write verdicts), `eval <template-json>` (instantiate + print), `status` (counts per subject vs. checklist 10–12).
- [ ] Steps 1–5 (tests for `todo`, `merge` idempotence, `review`, `status` on the demo fixture).

### Task 11: Syllabus maps (Sonnet)

- [ ] For each subject: Sonnet agent (general-purpose, has WebFetch/WebSearch) fetches the newest official silabus + Panduan OSN, starting from `https://pusatprestasinasional.kemendikdasmen.go.id/uploads/lampiran/Panduan%20OSN%20SMA%20Tahun%202025..pdf` (record edition/URL; the scoring rule goes into `exam_format.scoring`), writes `content/osn/<subject>/syllabus.json` (spec 5.1 fields, `released: false`, exam_format with source, every silabus line mapped in `silabus_map`). Target 1,000–1,200 K atoms + P stretch.
- [ ] Second, separate Sonnet agent checks coverage, prereq errors, atom size; fixes applied; `python tools/validate_osn.py <subject> --no-reviews` reports only "missing material" errors.
- [ ] Commit + push.

### Task 12: The content loop (until `osn_pipeline.py status` shows every topic complete)

Repeat, a batch of topics per Workflow run (both subjects interleaved), until `todo` is empty for both:
- [ ] Writer (sonnet) per chunk of 5–8 atoms → JSON → `merge`.
- [ ] `validate_osn.py --no-reviews` on the topic; format errors back to the writer (max 2 tries).
- [ ] Blind checker (sonnet, fresh agent) per topic → `review`. `fix` items back to the writer with the problem; recheck; after 3 failed rounds drop the item, flag the atom; flagged atoms get a fresh writer.
- [ ] After each batch: full suite + `validate_content.py` green; commit + push (`OSN content: <subject> <topics> written and checked`).
- [ ] Ledger line per batch with `status` output.

### Task 13: Practice exams

- [ ] Per subject, ≥3 exams in the recorded OSN-K format from new `exam_only` items (writer sonnet with `exam.md`, blind checker sonnet, fresh agent), merged, validated, committed + pushed.

## Part C — Release

### Task 14: Docs, release, final checks

- [ ] `README.md` OSN section; `CONTENT_FORMAT.md` complete.
- [ ] `python tools/validate_osn.py` (with reviews) → 0 problems for both; `validate_content.py` passes; full suite passes.
- [ ] Walk the completion checklist (spec section 7) line by line with evidence in the ledger.
- [ ] Set `released: true` for both subjects; test that the chooser opens them; commit + push.
