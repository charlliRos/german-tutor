# Content format

All content lives in `content/` as UTF-8 JSON. The app never needs internet to use it.
Run `python tools/validate_content.py` after every edit.

This file describes the German class and the OSN classes (last section). The Chinese class has its own content and
tools: see [content/zh/README.md](content/zh/README.md) and run `python tools/validate_zh.py` after every edit.

## Vocabulary — `content/vocab/*.json`

Each file is a JSON object:

```json
{
  "bank": "daily",
  "title": "Everyday German — core verbs",
  "words": [
    {
      "id": "d-verb-0001",
      "de": "gehen",
      "de_alt": [],
      "en": ["to go", "to walk"],
      "pos": "verb",
      "topic": "movement",
      "level": "A1",
      "rank": 12,
      "note": "Perfekt: ist gegangen",
      "example_de": "Ich gehe heute ins Kino.",
      "example_en": "I'm going to the cinema today."
    }
  ]
}
```

| field | required | meaning |
|---|---|---|
| `id` | yes | unique across ALL vocab files. Prefix: `d-` daily, `s-` STEM |
| `de` | yes | German headword. **Nouns always with article**: `"die Brücke"`. Verbs in infinitive. |
| `de_alt` | no | other accepted German answers (synonyms, alternate spelling), nouns with article |
| `en` | yes | list of accepted English answers; first one is shown as "the" answer. Verbs start with `to ` |
| `pos` | yes | `noun`, `verb`, `adj`, `adv`, `prep`, `conj`, `pron`, `num`, `phrase`, `other` |
| `plural` | nouns | plural with article, e.g. `"die Brücken"`; `"—"` if none |
| `topic` | yes | short lowercase tag, e.g. `food`, `school`, `physics` |
| `level` | yes | `A1`, `A2`, `B1`, `B2` (STEM words may use `B1`/`B2`) |
| `rank` | yes | integer, lower = more common/useful. New words are introduced in rank order |
| `note` | no | one short hint (irregular forms, false friends, usage) |
| `example_de` / `example_en` | yes | one short natural modern sentence + translation |

`bank` is `"daily"` (everyday), `"stem"` or `"admin"` (official German: offices, forms, paperwork; ids `a-`).
File names start with the bank (`daily_…`, `stem_…`, `admin_…`). How many new words come from each bank is set by `bank_shares` in `config.json`.

## Books — `content/books/NN_slug.json`

```json
{
  "id": "kafka-verwandlung",
  "title": "Die Verwandlung",
  "short_title": "(optional) short name for screen headers",
  "author": "Franz Kafka",
  "author_died": 1924,
  "year": 1915,
  "level": "B1-B2",
  "source": "https://... (where the German text came from)",
  "orthography": "modernised to current German spelling (dass, muss, ...); wording unchanged",
  "intro_en": "2–4 sentences: who wrote it, what it's about, why it's worth reading.",
  "units": [
    {
      "n": 1,
      "de": "Als Gregor Samsa eines Morgens aus unruhigen Träumen erwachte, ...",
      "en": "When Gregor Samsa woke one morning from troubled dreams, ...",
      "explain_en": "Plain-English explanation of what is happening and anything tricky (grammar, tone, old-fashioned words and what people say today instead). 2–5 sentences.",
      "words": [
        {"de": "erwachen", "en": "to wake up", "note": "literary; today: aufwachen"},
        {"de": "der Traum, die Träume", "en": "dream"}
      ]
    }
  ]
}
```

`author_died`, `year` and `source` are required. They are the proof that the text is public domain: the
validator refuses a book whose author died less than 70 years ago. `n` is the paragraph's permanent number
(its id is `<book id>#<n>`): never renumber, only add at the end. After any edit, run
`python tools/item_versions.py --update`.

### Story summaries (skipping parts of a long book)

To tell the whole story without translating every paragraph, put a summary unit between German units:

```json
{"n": 31, "type": "summary", "covers": "Chapters 2–4", "en": "Meanwhile: Gregor's sister starts feeding him ..."}
```

- `en`: 40–150 words of plain English retelling what happens in the skipped part, so the next German unit makes sense. Keep it suitable for 16-year-olds; mature scenes are summarised briefly and neutrally.
- No `de`, `explain_en` or `words`. Summaries are shown as "Meanwhile in the story…" and are not exercises or counted as parts.
- `n` still counts every unit (summaries included) from 1 with no gaps.

Rules for units:
- A unit is one daily lesson chunk: one paragraph, or part of a long paragraph split at sentence boundaries. Aim for **40–110 German words**; dialogue lines may be merged into one unit.
- `de` is the original text with spelling modernised (daß→dass, muß→muss, Thür→Tür, etc.). Do not change the wording.
- `en` is a faithful, natural modern English translation of exactly that unit.
- `words`: 3–8 useful words from the unit, nouns with article (+ plural when useful).
- `n` counts from 1 with no gaps.
- `sentences` (optional, used for looking back): the unit sentence by sentence, `[{"de": "...", "en": "..."}]`.
  Don't write it by hand: `python tools/sentence_pairs.py export <book> todo.json`, fill in the English,
  then `python tools/sentence_pairs.py import todo.json <book>`. If you edit a unit's `de`, delete its
  `sentences` and redo them (the validator tells you).

## Irregular verbs — `content/verbs/*.json`

```json
{"verbs": [{"inf": "gehen", "en": "to go, to walk", "past": "ging", "perfect": "ist gegangen"}]}
```

`past` is the er/sie/es form (the app works out gingst, gingen, gingt); `perfect` includes the helper
verb (`hat` or `ist`). Only verbs that appear in a paragraph the kid has read are practised, with the
book sentence as the example.

## Exam practice — `content/exams/<level>_<nn>.json`

Practice exams in the format of the Goethe-Zertifikat (A2, B1). **Every text is written for this app**:
official practice papers are copyrighted and are only linked (`official_practice`), never copied. The task
*formats* (how many parts, what kind of question) follow the official exam descriptions.

```json
{
  "id": "a2-01",
  "level": "A2",
  "style": "Goethe-Zertifikat A2",
  "title": "Practice exam A2 · 1",
  "about_en": "One or two sentences: what this exam is and who needs it.",
  "official_practice": [{"title": "Goethe-Zertifikat A2: free practice papers", "url": "https://..."}],
  "parts": [
    {
      "id": "lesen-1",
      "skill": "reading",
      "title_de": "Lesen, Teil 1",
      "instructions_en": "Read the article. Choose a, b or c for each question.",
      "minutes": 10,
      "texts": [{"id": "t1", "title": "Neues Jugendzentrum", "de": "…"}],
      "items": [
        {"id": "1", "type": "mc", "text": "t1", "question": "Das Jugendzentrum …",
         "options": {"a": "…", "b": "…", "c": "…"}, "answer": "b", "explain_en": "Why b is right."}
      ]
    }
  ]
}
```

Parts:
- `id`: permanent (`lesen-1`, `hoeren-2`, `schreiben-1`). An item's permanent id is `<exam id>.<part id>.<item id>`.
- `skill`: `reading`, `listening` or `writing`.
- `texts`: for reading, shown on screen. For listening, read aloud by the voice and shown only after answering
  (a transcript). A listening text is either `"de": "…"` (one speaker) or `"lines": [{"who": "Frau", "de": "…"}]`
  (a conversation). `"plays": 1` or `2` on the part says how often it may be heard (default 2).
- For matching parts the texts are the choices: give them ids `a`, `b`, `c`, … and set `"none_allowed": true` if
  "no text fits" (answer `x`) is possible. A matching item that names a `text` (e.g. the conversation in a
  listening part) chooses among the *other* texts, and only the named text is read aloud.

Item types (`answer` is always one of the listed values):
- `mc`: `options` `{"a","b","c"}`; answer `a` / `b` / `c`.
- `tf`: a statement; answer `richtig` / `falsch`.
- `yesno`: answer `ja` / `nein`.
- `match`: answer is one of the part's text ids (or `x` when `none_allowed`).
- `text` (optional on every item): the id of the text the item is about.
- Pictures (optional), like the real exam's picture choices: an `mc` item can have `"pictures": {"a": "exams/a2-01/hoeren-3/11-a.svg", …}`
  and a matching choice text can have `"picture": "…"`. Paths are under `content/images/`; SVG only, viewBox
  about 160×120, flat colours, bold outlines, no words (they'd give the answer away). The written option stays:
  it's shown when a terminal can't draw pictures.

Writing parts have no `items`; instead:
`"task_de"`, `"task_en"`, `"points": ["…", "…", "…"]` (what the answer must cover), `"words": [min, target]`,
`"model_de"` (a model answer at the right level). The kid's text is self-graded against the points.

Rules: answers must follow clearly from the text (no trick questions, one right answer); distractors are
plausible but clearly wrong; `explain_en` for every item; topics and texts suitable for 13–17-year-olds;
current spelling; the level's vocabulary and grammar. After editing, run `python tools/item_versions.py --update`
and `python tools/validate_content.py`.

### Worked examples, writing checks and speaking (exam files)

**Worked example** (reading and listening parts, optional but recommended): one solved item shown before the
part starts, like the real exam's "Beispiel". It isn't scored.
```json
"example": {"type": "mc", "text": "t0", "question": "…", "options": {"a": "…", "b": "…", "c": "…"}, "answer": "b",
            "explain_en": "Why b."}
```
It uses the same item shape. A listening example needs its own short recording: add a text (e.g. `"t0"`) to
the part's `texts` that no scored item uses. A matching example must choose a text that is the answer of
no scored item (the real exam uses the example's choice up).

**Writing checks**: a writing part can have `"kind"`: `"sms"`, `"informal"` (email to a friend), `"formal"`
or `"forum"`, and `"point_keywords"`: one list per point of words that show the point was covered, e.g.
`[["leider", "kann nicht", "krank"], ["vorschlag", "wie wäre", "vielleicht"], …]`. Any one word of a point's
list counts (lower case; a word also matches longer forms, so "entschuldig" matches "Entschuldigung", and a
one-letter slip in a longer word still counts). A point that *is* the greeting and closing gets the list
`["#greeting_closing"]`: it's met when the text has both, fitting the `kind` (`informal` or `formal`).

**Speaking parts** (`"skill": "speaking"`): tasks instead of items.
```json
{"id": "sprechen-1", "skill": "speaking", "title_de": "Sprechen, Teil 1", "instructions_en": "…", "minutes": 4,
 "tasks": [
   {"id": "1", "card_title": "Freizeit", "card": ["Sport?"],
    "prompt_de": "Stell eine Frage mit dem Wort auf der Karte.", "prompt_en": "Ask a question using the card.",
    "partner_de": "Was machst du am Wochenende?",
    "seconds": 20, "min_words": 5,
    "keywords": [["sport"], ["machst", "spielst", "treibst"]],
    "model_de": "Welchen Sport machst du gern?"}
 ]}
```
- `card_title`, `card`: what's on the task card (short words, like the real exam's cards).
- `partner_de` (optional): the app says this first (the examiner's or partner's line), and the kid answers it.
- `seconds`: recording time; `min_words`: how many words a good answer has at least.
- `keywords`: groups of words the answer should contain; each group is met by any one of its words.
- `model_de`: a model answer at the level (played and shown after the kid's try).

## OSN classes — `content/osn/<subject>/`

OSN Biologi and OSN Kimia (`<subject>` = `biologi` or `kimia`). All student-facing text is Indonesian. A small
complete example lives in `tests/fixtures/osn/demo/`. The app loads a subject with `app/osn/content.py`
(broken files or items are left out and listed as problems, never crash a lesson); `tools/validate_osn.py`
checks the quality rules below.

```
syllabus.json          title, released, exam_format, topics with their atoms
cards/<topic>.json     one study card per atom of the topic
items/<topic>.json     the topic's questions (lesson and exam_only)
exams/k_NN.json        full practice exams in the OSN-K format
review/<topic>.json    the fact-check record for the topic's cards and items
```

**`syllabus.json`**
```json
{"title": "OSN Kimia", "released": false,
 "exam_format": {"questions": 40, "minutes": 120, "kinds": ["bs", "mc"], "source": "Panduan OSN 2026, hlm. 12",
                 "scoring": {"bs": {"4": 1.0, "3": 0.6, "2": 0.2, "1": 0, "0": 0},
                             "mc": {"right": 1, "wrong": 0, "blank": 0}}},
 "topics": [{"id": "stoikiometri", "title": "Stoikiometri",
             "atoms": [{"id": "kim.stoikiometri.konsep_mol", "title": "Jumlah mol dari massa: n = m / Mr",
                        "prereqs": ["kim.stoikiometri.massa_molar"], "level": "K", "weight": 3, "kind": "skill"}]}]}
```
- `released`: the class stays "coming soon" on the front page until this is `true`.
- `exam_format`: the official OSN-K format. `kinds` are the item kinds the exam uses; `source` says where the
  format comes from; `scoring` is the official rule: for `bs`, points by the number of statements answered right
  (keys `"0"`–`"4"`); for `mc`, points for a right, wrong or blank answer.
- Topics and atoms are in syllabus order (ties in the lesson order are broken by it). Topic ids are short
  (`stoikiometri`) and name the topic's files. Atom ids are stable: `<bio|kim>.<topic>.<name>`.
- Atom: `title`; `prereqs` (atom ids, no cycles; a `K` atom may not need a `P` atom: it would never open); `level` `K` (OSN-K) or `P` (OSN-P stretch); `weight` 1–3
  (how often OSN-K tests it); `kind` `fact`, `concept` or `skill`.

**`cards/<topic>.json`**: `{"cards": [{"atom": "<atom id>", "title": "…", "body": "…", "picture": null}]}` —
one screen; `picture` is an optional path under `content/images/`.

**`items/<topic>.json`**: `{"items": [ … ]}`. Every item has `id` (stable: `<atom id>.NN`), `kind`, `atoms`
(the atom ids it tests), `stem`, `explanation`, and `exam_only` (`true` = used only in practice exams, never in
lessons). The first atom in `atoms` is the item's primary atom, the one its id names
(`kim.stoikiometri.konsep_mol.02` lists `kim.stoikiometri.konsep_mol` first).
Every atom needs at least 3 lesson items (not `exam_only`), at least one of a kind in `exam_format.kinds`. An item
counts for an atom only if every atom it lists is at that atom's level or lower: an item that lists a `P` atom does
not count for a `K` atom. By kind:
- `bs` (B/S set): `statements`, 4 of them:
  `{"text", "truth": true|false, "atom", "why", "true_version", "misconception"}`. `atom` must be one of the item's
  `atoms`; `why` on every statement; a false statement also needs `true_version` and `misconception`.
  The answer (e.g. `BSSB`) comes from the `truth` values.
- `mc`: `options`, 5 of them, lettered A–E by position: `{"text", "misconception"}` (every wrong option has a
  `misconception`; the right one has none); `answer` is the right letter (`"C"`).
- `calc` (Kimia): `template`:
  `{"vars": {"m": [lo, hi, decimals]}, "answer": "m / 40", "steps": [{"text": "n = {m} / 40", "expr": "m / 40"}],
  "unit": "mol", "tolerance": 0.01}`. Each variable is drawn from `[lo, hi]` rounded to `decimals`.
  `answer` and `expr` are arithmetic on the variables (`+ - * / **`, brackets, numbers), evaluated by
  `app/osn/evaluate.py`, never as code. `{name}` in the stem and step texts is replaced by the drawn value (so
  stems use no other curly brackets). `tolerance` is relative (default 0.01 = 1%). No range end may divide by zero.

**`exams/k_NN.json`**: `{"id": "k_01", "title": "Latihan OSN-K 1", "items": ["<item id>", …]}` — exactly
`exam_format.questions` ids, all `exam_only` items, of the kinds in `exam_format.kinds`. Exams are optional for
release (the menu says none is ready yet); the aim is at least 3 per subject.

**`review/<topic>.json`**: `{"reviews": [{"id", "verdict": "ok"|"fix", "problem", "hash", "model", "date"}]}` —
one entry per item (its id) and per card (its atom id). `hash` is a short hash of the card or item as it was
judged (`app/osn/content.content_hash`; `tools/osn_pipeline.py review` writes it). Only an `ok` whose hash matches
the current content counts as finished: a card or item edited after its review is unreviewed again (held back from
students, an error in the validator). A released class needs at least one topic that is finished this way.

**Progressive release.** A class goes live (`"released": true`) as soon as its first topic is written and
fact-checked; later topics go live as each passes its check. A topic with no cards or items yet is allowed and
never offered (lessons, placement, progress, cards skip it); coverage still counts every K atom of the map. A
topic with material but without an `ok` review on every card and item is held back from students
(`app/osn/content.for_kids`); `gtutor --osn-preview` shows everything.

**Pipeline.** `tools/osn_prompts/` holds the prompts for the map, writer, fact-check and exam agents;
`tools/osn_pipeline.py` merges their JSON replies (`todo`, `merge`, `merge-exam`, `review`, `eval`, `status`) and
keeps `content/item_versions.json` up to date for OSN questions (kind `osn`).
