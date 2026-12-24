# OSN classes: status

Started 2026-12-05 (when the owner paused the work) and finished 2026-12-22, when the last Biologi topic was released.
Everything listed under "Done" is live in the app. Nothing is half-merged in the repo.

## In short

| | Topics in the plan | Done and live | Not written |
|---|---|---|---|
| Biologi | 44 | 44 | 0 |
| Kimia | 41 | 41 | 0 |

A topic is "live" when it has study cards, practice questions, and a review file saying a second AI
fact-checked every card and question (every verdict `ok`). Topics without a review file stay hidden
from students (progressive release, owner decision 2026-12-03). Students need `gtutor update` to see
newly released topics.

## Done (live, in release order)

**Biologi (44):** biomolekul, struktur_sel, membran, enzim, respirasi_sel, siklus_sel, dna_protein,
regulasi_gen, sinyal_sel, bioteknologi, mikroba_virus, jaringan_tumbuhan, fotosintesis, transpor_tumbuhan,
reproduksi_tumbuhan, hormon_tumbuhan, jaringan_hewan, pencernaan,
respirasi_hewan, sirkulasi, imunitas, ekskresi, saraf, indra, hormon_hewan, gerak, reproduksi_hewan,
perkembangan_hewan, mendel, interaksi_gen, pautan, genetika_manusia, genetika_populasi, evolusi_mekanisme, sejarah_kehidupan, ekologi_populasi, ekologi_komunitas, ekosistem, biosfer, etologi, sistematika, protista_jamur, keanekaragaman_tumbuhan, keanekaragaman_hewan.

**Kimia (41):** dasar, atom, kuantum, konfigurasi, periodik, ikatan, lewis, vsepr, orbital_molekul,
antarmolekul, stoikiometri, larutan, gas, termokimia, kinetika, kesetimbangan, termodinamika, asam_basa, buffer_hidrolisis, titrasi, kelarutan, redoks, elektrokimia, kompleks, analisis, hidrogen_blok_s, blok_p, transisi, organik_dasar, isomer, reaktivitas_organik, hidrokarbon, aromatik, substitusi_eliminasi, alkohol_eter, karbonil, asam_karboksilat, sintesis, polimer, biomolekul, spektroskopi.

Each topic contains OSN-K atoms and the OSN-P (provincial) atoms that belong to it, all checked.
Release commits are in `git log` (search "OSN content:"). Counts per release are in
`.superpowers/sdd/2026-12-03-osn-classes/progress.md` (git-ignored, so only on the owner's machine).

## Not done

**Kimia:** all 41 topics are live.

**Biologi:** all 44 topics are live.

The live list of what is left is always `python tools/osn_pipeline.py todo kimia` (or `biologi`).

Changes after the release (2026-12-22 to 2026-12-24):
- New students now work through the syllabus in order (`schedule.open_atoms` no longer sorts by topic weight first; before, day one jumped across topics).
- The 45 Biologi biosfer items whose explanation gave the answers away were rewritten as full walk-throughs and checked again by independent sonnet checkers; their review records are in `content/osn/biologi/review/biosfer.json`.
- The welcome page mentions the second lesson on the same day.

Other open items:
- Done 2026-12-05: thousands dots added to quantities in released text (years left as they are); the oxygen second electron affinity is now noted as "+744 to +798 depending on the book" in both periodik and termokimia.
- OSN-K is first priority, OSN-P is the stretch goal; both are in every topic's chunking already.
- Next time we look at the tester logs (only when the owner asks): set the microphone `QUIET_PEAK`
  from the levels of turns that were heard, and tell testers to run `gtutor update`.

## German class: more practice exams (done 2026-12-05)

Each level has three practice exams: A2 (a2-01, a2-02, a2-03) and B1 (b1-01, b1-02, b1-03), in
`content/exams/`. Exams 02 and 03 were written by AI and checked blind by a second AI (it answered every
question from the text alone, then compared with the key; fixes applied). The A2 listening parts 2 and 3
have pictures (a2-02, a2-03; checked blind too); B1 listening answers are text. Prepared pronunciations
(`content/phonemes_de.json.gz`) were rebuilt with `tools/phoneme_cache.py` (needs the voice from
`tools/download_voice.py`). The exam step of "Today's lesson" picks from every exam of the learner's
level: a due part (lowest last score first), else an untried part (reading and listening before
writing and speaking, then the learner's weakest skill), else the weakest part.
Helper files for writing more exams or pictures are in `tools/exam_workflow/` (they still mention the old
scratch folder paths; `assemble.py` and `check_parts.py` need a scratch folder set up as in the briefs).
Tested in a real terminal via tmux (2026-12-05): menus, exam list, pictures render as colour blocks.
Still open if wanted: better feedback after a part; a screenshot-based check of B1 and writing parts.

## How to add or redo a topic

Every planned topic is live, so this is only for new topics or a redo. The full playbook, written for the
loop that finished the work, is `tools/osn_workflow/LOOP.md` (including how to resume agents that stop on a
usage limit). The helper files are in `tools/osn_workflow/`:
`WRITER_BRIEF.md`, `CHECKER_BRIEF.md`, `make_inputs.py`, `blind.py`. They still mention the old
temporary folder (`S=...scratchpad`, `P=...scratchpad/pilot`) and `/tmp/gtenv/bin/python`: make a new
scratch folder with `write/` and `pilot/` inside, point those paths at it, and recreate the Python
environment (a `uv` venv with numpy; see the memory note "Running tests").

One topic, start to end:
1. Inputs: `python tools/osn_workflow/make_inputs.py <subject> <topic>` (from the repo root). It splits the
   atoms into writer chunks of at most 8, and puts the provincial (P) atoms in their own chunk.
2. Writers: one agent per chunk (Sonnet or Haiku only, never Fable or Opus), told to follow
   `WRITER_BRIEF.md`. For the P chunk add "these atoms are OSN-P level". Add: a question must not reuse
   its own card's worked example. Run 4 to 8 agents at once at most.
3. Merge: `python tools/osn_pipeline.py merge <subject> <topic> <chunk.json>` for every chunk, then
   `python tools/osn_balance_bs.py <subject> <topic> <out.json>` and merge its output (varies which
   true/false patterns appear).
4. Split the merged topic into 3 to 5 parts by atom, make blind copies with `blind.py`, one checker agent
   per part following `CHECKER_BRIEF.md` (names the P atoms, asks for every calc item to be run at all
   corners of its ranges, and asks to flag repeats of already released questions).
5. Store each verdict file: `python tools/osn_pipeline.py review <subject> <topic> <verdicts.json>`.
6. Apply every fix the checkers gave (exact replacement text), merge the fixed items, then store a
   verdict file saying those items are `ok`.
7. `python tools/validate_osn.py kimia`, `... biologi` (both must end with OK),
   `python tools/validate_content.py` (0 errors, 3 known warnings) and the full test suite.
8. Commit "OSN content: <subject> <topic> written and checked (K and P atoms); released", push, and
   add a line to the ledger.

What the checkers kept finding, so writers can avoid it:
- Questions that repeat a released question (antibiotics, HIV, Griffith, cholera, cDNA, Taq, NaCl in hexane).
- A question that copies its own study card's worked example (the card then gives the answer away).
- Calculation ranges where one answer passes every random draw (tolerance too loose), or where a corner
  gives an unrealistic value (liquid chlorine, a sub-zero heat of solution, an alum with the wrong x).
- Wrong-option explanations that do not produce the wrong number they claim.
- Absolute claims ("no intermolecular forces in a gas"), and formulas written without subscripts.

## Rules to keep (from the owner)

- Everything students see is in Bahasa Indonesia; Indonesian number style ("1.000", "1,5").
- Wording need not be original; only correctness matters (private use).
- Models: Sonnet or lower only for every agent.
- Always push after a commit. Deploy to the server only when the owner asks. SSH, deleting and deploying
  each need the owner's explicit OK. Never copy the analytics database; read it only through the
  read-only query described in the memory notes. Check logs only when the owner commands it.

## German class: life-in-Germany content (added 2026-12-08)

- Warm-up vocabulary: `content/vocab/daily_life_01..03.json` (about 580 words: housing, offices, money, work,
  training, transport, shopping, health, culture and spoken phrases), fact-checked by a second AI.
- Two original modern readers (24 paragraphs each, checked by a second AI): `00_reader_a2_koeln.json`
  (A2, "Ein Jahr in Köln") and `00_reader_b1_probezeit.json` (B1, "Probezeit").
- Copyrighted contemporary novels are not copied; the stories are written for the app. Writer briefs:
  `tools/exam_workflow/` has the exam ones; the life briefs were in the scratch folder (same idea).
