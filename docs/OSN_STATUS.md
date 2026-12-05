# OSN classes: where we stopped

Written 2026-12-05, when the owner decided there was enough material and asked to stop.
Everything listed under "Done" is live in the app. Nothing is half-merged in the repo.

## In short

| | Topics in the plan | Done and live | Not written |
|---|---|---|---|
| Biologi | 44 | 11 | 33 |
| Kimia | 41 | 14 | 27 |

A topic is "live" when it has study cards, practice questions, and a review file saying a second AI
fact-checked every card and question (every verdict `ok`). Topics without a review file stay hidden
from students (progressive release, owner decision 2026-12-03). Students need `gtutor update` to see
newly released topics.

## Done (live, in release order)

**Biologi (11):** biomolekul, struktur_sel, membran, enzim, respirasi_sel, siklus_sel, dna_protein,
regulasi_gen, sinyal_sel, bioteknologi, mikroba_virus.

**Kimia (14):** dasar, atom, kuantum, konfigurasi, periodik, ikatan, lewis, vsepr, orbital_molekul,
antarmolekul, stoikiometri, larutan, gas, termokimia.

Each topic contains OSN-K atoms and the OSN-P (provincial) atoms that belong to it, all checked.
Release commits are in `git log` (search "OSN content:"). Counts per release are in
`.superpowers/sdd/2026-12-03-osn-classes/progress.md` (git-ignored, so only on the owner's machine).

## Not done

**Kimia, in the order we would do them (27):** kinetika (writers were started and then stopped; nothing
saved in the repo), kesetimbangan, termodinamika, asam_basa, buffer_hidrolisis, titrasi, kelarutan,
redoks, elektrokimia, kompleks, analisis, hidrogen_blok_s, blok_p, transisi, organik_dasar, isomer,
reaktivitas_organik, hidrokarbon, aromatik, substitusi_eliminasi, alkohol_eter, karbonil,
asam_karboksilat, sintesis, polimer, biomolekul, spektroskopi.

**Biologi, in the order we would do them (33):** jaringan_tumbuhan, fotosintesis, transpor_tumbuhan,
reproduksi_tumbuhan, hormon_tumbuhan, jaringan_hewan, pencernaan, respirasi_hewan, sirkulasi, imunitas,
ekskresi, saraf, indra, hormon_hewan, gerak, reproduksi_hewan, perkembangan_hewan, mendel,
interaksi_gen, pautan, genetika_manusia, genetika_populasi, evolusi_mekanisme, sejarah_kehidupan,
ekologi_populasi, ekologi_komunitas, ekosistem, biosfer, etologi, sistematika, protista_jamur,
keanekaragaman_tumbuhan, keanekaragaman_hewan.

The live list of what is left is always `python tools/osn_pipeline.py todo kimia` (or `biologi`).

Other open items:
- Sweep the released kimia atom topic for "1312" written without the thousands dot (Indonesian style is "1.312").
- The released periodik topic uses +798 kJ/mol for the second electron affinity of oxygen, termokimia uses
  +744. Both are literature values; make them agree if a student could compare them.
- OSN-K is first priority, OSN-P is the stretch goal; both are in every topic's chunking already.
- Next time we look at the tester logs (only when the owner asks): set the microphone `QUIET_PEAK`
  from the levels of turns that were heard, and tell testers to run `gtutor update`.

## German class: the next idea the owner chose

Only one practice exam exists per level (A2 has 13 parts, B1 has 15), so after about two weeks the same
questions come back in the daily "exam practice" step. The owner picked: write a second and third
practice exam for A2 and B1 (reading, listening, writing, speaking), each fact-checked by a second AI
like the OSN content. Not started. Content lives in `content/exams/a2_01.json` and `b1_01.json`,
code in `app/exams.py` and `app/exam_practice.py`. Two lesser ideas were offered and not chosen:
a smarter daily pick of the exam part, and better feedback after a part.

## How to restart the OSN loop

The helper files were in a temporary folder that will be gone. Copies are in `tools/osn_workflow/`:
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
