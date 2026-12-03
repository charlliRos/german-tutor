# OSN Biologi & OSN Kimia classes — design

Status: draft for approval · 2026-12-03 · follows the class chooser (`docs/superpowers/specs/2026-12-03-class-chooser-design.md`)

## 1. Intent

`gtutor` already opens with a class chooser: GTutor (German), OSN Biologi, OSN Kimia. The two OSN classes say
"coming soon". This project builds them for real: an offline terminal course that gets Indonesian high-school
teenagers (the same kids as GTutor) through the **real OSN-K** (district round), with **OSN-P** (province) as the
stretch. Students start using it for the 2028 round or later, so the full syllabus is built properly before anyone
relies on it; there is no early partial release.

**What success looks like:** a kid who does the ~40-minute daily lesson covers the whole OSN-K syllabus, keeps it
(spaced review), and scores well on full timed practice exams in the real OSN-K format, with every question explained.

## 2. Goals, non-goals, anti-goals

**Goals**
- Two classes, OSN Biologi and OSN Kimia, built together on one shared engine.
- Full OSN-K syllabus for both subjects; OSN-P topics included and tagged as stretch.
- Teaching built on evidence: mastery gating on a knowledge map, spaced retrieval, interleaving, worked examples
  that fade (Kimia), misconception-based statements (Biologi), confidence ratings, immediate explained feedback.
- Practice exams in the real OSN-K format, with feedback after the exam.
- All material written for the app (by AI agents) and fact-checked by a second, stronger AI.

**Non-goals**
- The OSN national round and its lab practicals (can't be taught in a terminal).
- Any AI at runtime (the app stays fully offline after setup, like GTutor).
- Copying past OSN papers (link the official ones instead).
- Changes to the German course.

**Anti-goals (failure even if it "works")**
- A wrong science fact taught confidently.
- Material that's only "correct/wrong" without the why.
- Reviews piling up so a day takes far longer than 40 minutes.
- Breaking or slowing the German course for current testers.

## 3. Constraints

- Python, same app, same terminal UI (`app/ui.py`, rich), Windows/Linux/macOS, offline after setup.
- Content in **Indonesian** (questions, explanations, study cards, OSN screens). Chemical formulas and units as usual.
- Every answer is logged in the existing append-only attempt log (`app/attempts.py`) so schedules can be rebuilt.
- Analytics through the existing `app/telemetry.py` (light logs only, no per-minute heartbeats).
- Content is data files under `content/`, validated by a script, delivered by `gtutor update` like the German content.
- **Exam format (OSN-K), to be verified against the official Puspresnas Panduan OSN before the exam files are written:**
  Biologi: 50 questions, each a set of B/S (benar/salah) statements, 3 hours, no penalty, points per correct statement.
  Kimia: multiple choice; sources disagree (40–50 questions in ~100 minutes vs. 10 in 2 hours). The format the
  official guide states wins; it is recorded in the syllabus file with its source.
- Syllabus base: the official OSN silabus (Puspresnas/BPTI) for each subject, which follows IBO / IChO.
  *(Builder call)* The stage-1 agent fetches the newest official silabus and Panduan OSN from the web and records the
  edition and URL in `syllabus.json`. If the newest guide still leaves the Kimia format unclear, the exam engine takes
  the format (question count, time, types) from data, so either version works; the practice exams use the newest
  official one, and the choice is noted in `syllabus.json`.
- **Progressive release** *(user decision 2026-12-03, replaces "hidden until done")*: a subject is released
  (`"released": true` in `syllabus.json`) as soon as its first topic is written and fact-checked; each later topic
  goes live when it passes its fact check. Only checked content is ever pushed live. The release check needs every
  shipped item reviewed but not yet the 3 practice exams; the practice exam menu says no exam is ready yet until one
  exists. Developers can still open an unreleased class with `gtutor --osn-preview`.

## 4. Approaches (decided)

**App structure — picked A.**
- **A. A separate OSN part in the same app (picked).** New code in `app/osn/`, content in `content/osn/biologi/` and
  `content/osn/kimia/`. Reuses ui, profiles, attempt log, the Leitner ladder (`app/srs.py`), terminal pictures,
  telemetry and `gtutor update`. German code untouched. Cost: some ideas (skill graph, exam screens) get a second,
  OSN-shaped version.
- B. Generalise the German engine for any subject: less duplication later, but rewrites ~11k working lines testers
  use daily. Rejected for risk.
- C. A separate app: duplicates profiles, update, analytics; a second install. Rejected.

**Scheduling — reuse the existing ladder** (`app/srs.py`: boxes 1–7, intervals 1/3/7/16/35/75/150 days), one state
per atom. FSRS later is possible because the attempt log can rebuild every schedule.

**Content pipeline — four stages, cheapest capable model per stage (picked).**
1. Syllabus map (strongest model, once per subject).
2. Writing (mid-tier model), topic by topic.
3. Fact check (strongest model, a different model from the writer).
4. Format check (script, no AI).

## 5. The learning design

### 5.1 Knowledge map
- **Topic** → **atoms**. An atom is one testable fact, concept or skill (e.g. "C4 plants fix CO₂ with PEP
  carboxylase in mesophyll cells"; "pH of a weak acid from Ka and concentration").
- Each atom has: id, topic, title (Indonesian), prerequisites (atom ids, no cycles), level (`K` or `P`),
  OSN-K weight (how often the exam tests its topic: 1–3), kind (`fact` / `concept` / `skill`).
- A new atom opens only when all its prerequisites are at box ≥ 2 (mastery gating). Among open atoms, **all `K` atoms
  come before any `P` atom**; within a level, order of weight, then syllabus order.
- *(Builder call)* Each class is its own day: a kid taking both does a ~40-minute lesson in each (each has its own
  `session_minutes`).

### 5.2 Question types
- **B/S set (Biologi, also usable in Kimia):** a stem + 4 statements, each B or S. Each statement is tagged with the
  atom it tests; each false statement is tagged with the misconception it is built from and carries its true version.
- **Multiple choice (both):** stem + 5 options (A–E), one correct; every wrong option tagged with its misconception.
- **Calculation (Kimia):** a template with variables drawn from ranges, an answer formula, unit, tolerance (relative,
  default 1%) and significant-figure hint. Fresh numbers each time. Formulas are data evaluated by a small safe
  arithmetic evaluator (no `eval`/`exec` of content). Each template comes with a worked solution whose steps are
  also templated.
- **Worked example → faded → solo (Kimia skills):** the first time a skill atom is taught the kid sees the full
  worked solution, then the same template with 1–2 steps blank (typed answers for those steps), then solo.
- Answers are typed: B/S as a 4-letter string (e.g. `BSSB`) or one at a time; options as a letter; numbers with an
  optional unit; chemical formulas typed plainly (`H2SO4`, `Fe3+`) and compared normalised.

### 5.3 Feedback (every question, right or wrong)
- **Immediately after each answer:**
  - B/S: each statement marked right/wrong with its reason; a false statement also shows its true version.
  - Multiple choice: why the right option is right, and why the chosen wrong option is wrong (its misconception).
  - Calculation: the worked solution with the kid's numbers; where possible, the step the answer went wrong at
    (comparison with the intermediate values of common wrong paths).
- **Confidence:** after answering (before feedback), the kid presses 1 = yakin (sure), 2 = ragu (unsure).
  Right + sure → one-line feedback (keep it fast; full explanation one key away). Right + unsure, or wrong → full
  explanation, and the atom counts as a miss for scheduling if the answer was wrong, as "almost" if right-but-unsure.
- **Study card:** every atom has one one-screen card (Indonesian; may include a terminal picture). Feedback offers
  `[k] kartu` to open the card for the atom(s) the question tested.
- **Twin check:** a missed atom comes back later the same session with a *different* question on the same atom
  (never the same question twice in a row).
- **Practice exams:** no feedback until the end; then the full review with the same explanations and cards.

### 5.4 A day (~40 minutes, `session_minutes` like GTutor)
1. **Review (~10 min):** due atoms, mixed across topics (interleaved), one question each, most overdue first.
   A right answer on a question that tests several atoms also refreshes their prerequisites that are due
   (implicit repetition: their due date moves forward as if reviewed right).
2. **New topic (~20 min):** the next open atoms. Students usually start **about 6 months** before their OSN-K, so the
   number of new atoms a day is paced to finish every `K` atom 30 days before the exam (those last 30 days are for
   practice exams and weak spots): `ceil(K atoms not yet started / (days to exam − 30))`, kept between 4 and 12,
   default 8 when no exam date is set. No date is asked (user decision 2026-12-03: the drill is for long-term study), so the default 8 applies.
   Then it adapts like GTutor: fewer while reviews go badly, none while catching up after skipped days. For each: study card → (Kimia skills: worked example → faded) → 2 quick checks.
3. **Exam-format set (~10 min):** questions in the OSN-K format from atoms already started, weakest first.
- Misses come back at the end of the session until right (like GTutor).
- **Practice exam** (menu): a full timed OSN-K paper; score per topic afterwards.

### 5.5 Placement and progress
- Optional placement at the start (like GTutor): a short adaptive check per topic so a strong kid doesn't start at
  the beginning; atoms clearly known are seeded at box 2 and checked once within two weeks.
- **My progress:** per topic, atoms started / learned (box ≥ 3) / total; "ready for OSN-K" estimate from practice
  exams and coverage; the weakest misconceptions.
- **Parent report (`gtutor report`):** adds the OSN lines per kid: coverage, practice-exam scores vs. a target,
  minutes per day.
- **Celebrations (user decision 2026-12-03):** Fritz & Pip, the GTutor mascots, cheer in Indonesian with the same
  confetti page as the German class, at: today's OSN lesson done; a topic mastered (every atom in it learned, box ≥ 3);
  a practice exam finished (score shown, extra cheer for a personal best); 25/50/75/100% of the subject's K atoms
  learned; and lesson streaks of 7, 30 and 100 days. Each milestone is shown once per subject (remembered in the
  profile), and several reached at once share one page.

### 5.6 Screens
- Choosing OSN Biologi/Kimia on the class chooser → the existing name chooser (same profiles) → the OSN menu of that
  class (Indonesian): 1 Pelajaran hari ini (today's lesson), 2 Latihan ujian (practice exam), 3 Kartu belajar
  (browse study cards by topic), 4 Kemajuan saya (my progress), 5 Placement. A kid's OSN progress lives in their
  profile under `data["osn"][subject]`, separate from the German progress.
- The German course and its screens are unchanged.

## 6. Content

### 6.1 Files (all JSON, UTF-8)
```
content/osn/<subject>/syllabus.json   topics, atoms (id, title, prereqs, level, weight, kind), exam format + its source
content/osn/<subject>/cards/<topic>.json      one study card per atom
content/osn/<subject>/items/<topic>.json      questions (B/S sets, multiple choice, calculation templates)
content/osn/<subject>/exams/k_NN.json         full practice exams (OSN-K format), item ids or embedded items
content/osn/<subject>/review/<topic>.json     the fact-check record: per item/card, verdict, notes, model, date
```
`<subject>` is `biologi` or `kimia`. Ids are stable (`bio.genetika.hardy_weinberg.01`); a changed item gets a new
version in `content/item_versions.json` like German items. The format goes into `CONTENT_FORMAT.md`.

### 6.2 Amounts (minimums; the syllabus map decides the actual numbers)
- Every atom: 1 study card; at least 3 questions (so there is a twin and an exam-format question), at least one of
  them in the subject's OSN-K format.
- Every Kimia skill atom: at least 1 calculation template with a worked solution.
- At least 3 full practice exams per subject in the OSN-K format, from questions not used in the daily lessons.
- Atom size: aim for **about 1,000–1,200 `K` atoms per subject** (so the whole OSN-K syllabus fits in ~6 months at
  the paced rate), plus the `P` stretch atoms on top. An atom is one exam-testable idea, not one sentence.
- Budget: no limit (the user chose "whatever it takes"): full fact check and up to 3 rewrite rounds per item.

### 6.3 The pipeline
1. **Syllabus map** (strongest model, once per subject): read the official silabus + Panduan OSN; produce
   `syllabus.json`: topics, atoms, prereqs, level, weight, exam format with source. Checked by a second strongest-model
   pass for coverage gaps and prerequisite errors before any writing starts.
2. **Writing** (mid-tier model), one topic at a time: cards, items, explanations, misconception tags, Kimia templates.
3. **Fact check** (strongest model, different from the writer): every statement, option, explanation, card and
   template answer (it recomputes calculation answers through the evaluator). Verdict per item: `ok` / `fix` (with the
   problem). `fix` items go back to stage 2 and are checked again; an item that fails 3 times is dropped and its atom
   flagged for a fresh rewrite.
4. **Format check** (`tools/validate_osn.py`, no AI): schema, ids, prereqs exist and have no cycles, every atom has its
   minimum material, every false statement has a true version and misconception, every item has explanations,
   no duplicate stems, every template evaluates in its ranges, every item has an `ok` review.
- Runs topic by topic; finished topics are committed and pushed as they pass.

## 7. Completion checklist ("done")

The long run stops only when every line is true, each with evidence (a command and its output):

**Engine**
1. Class chooser: OSN Biologi and OSN Kimia open their class (`released` switched on; no more "coming soon");
   GTutor unchanged. Before this step they stay "coming soon" for testers.
2. OSN menu with today's lesson, practice exam, study cards, progress, placement, in Indonesian.
3. All question types of 5.2 work, including calculation templates with fresh numbers and formula input.
4. Feedback, confidence, study cards and twin checks as in 5.3; exam feedback only at the end.
5. Scheduling per atom on the ladder, mastery gating, interleaving, implicit repetition, new-atom adaptation, misses
   until right; answers in the attempt log; a day stays near `session_minutes`.
6. Practice exam: timed, OSN-K format, score per topic.
7. Progress screen and the OSN lines in `gtutor report`. Fritz & Pip celebrations at the milestones in 5.5.
8. Telemetry events for OSN answers and sessions.
9. Tests for each of the above; the whole suite passes (`python -m unittest discover tests`).

**Content (both subjects)**
10. `syllabus.json` covers the official OSN-K silabus (every silabus line maps to at least one topic) plus OSN-P
    stretch topics; the exam format is recorded with its official source.
11. Every atom has its minimum material (6.2); 3+ practice exams per subject.
12. Every item and card has an `ok` fact-check verdict; no open `fix`.
13. `tools/validate_osn.py` reports 0 problems; `tools/validate_content.py` still passes.

**Docs and delivery**
14. `README.md` describes the OSN classes; `CONTENT_FORMAT.md` documents the OSN files.
15. Everything committed and pushed to `main`; testers get it with `gtutor update`.

## 8. Left to the builder
- Module layout inside `app/osn/`, function names, how the menu code is shared between the two classes.
- Exact placement algorithm (short, adaptive, per topic).
- The safe evaluator's grammar (arithmetic, powers, log/ln/exp/sqrt, constants).
- How agents are batched (topics per run, parallelism), within the model tiers of 6.3.
- Picture use on cards (optional, where a diagram helps).
