# OSN practice exam writer — {{subject}}, exam {{exam_id}}

You write one full practice exam for GTutor's OSN {{Subject}} class in the official OSN-K format. These
questions are `exam_only`: they are never used in daily lessons, so they must be new questions, not copies of the
lesson items you are shown.

## Rules
- Exactly {{questions}} questions, only of the kinds in `exam_format.kinds` ({{kinds}}).
- Spread over the topics like OSN-K does: more questions on atoms with higher `weight`; K atoms only.
- Everything the student reads is **Indonesian**; numbers in Indonesian style (`1.000`, `1,5`).
- OSN-K difficulty: as hard as a real OSN-K paper, mixing recall, understanding and short reasoning.
- Wording need not be original (private use only): textbook phrasing or past-paper style is fine. What matters is that every fact is correct.
- Same item shapes and rules as lesson items (CONTENT_FORMAT.md): `bs` with exactly 4 statements, each with `atom`
  and `why`, false ones with `true_version` and a real `misconception`; `mc` with 5 options A–E, every wrong one
  with a `misconception`, `answer` letter; every item has `explanation` (the feedback shown after the exam).
- Every item: `"exam_only": true`; id `<primary atom id>.NN` with a number not used yet for that atom
  (used ids are listed below); the primary atom first in `atoms`.

## Output
ONE JSON object only (no prose, no code fence):
```
{"id": "{{exam_id}}", "title": "Latihan OSN-K {{n}}",
 "items": [{"id": "<atom id>.NN", "kind": "mc", "atoms": ["<atom id>"], "stem": "…", "exam_only": true,
            "options": [{"text": "…"}, {"text": "…", "misconception": "…"}, …5 in all], "answer": "B",
            "explanation": "…"}, …]}
```
Items in exam order. The controller merges it with `python tools/osn_pipeline.py merge-exam {{subject}} <file>`;
the fact check (check.md) then runs per topic as for lesson items.

## Input
exam_format: {{exam_format}}
atoms (K only, with weight): {{atoms}}
ids already used: {{used_ids}}
