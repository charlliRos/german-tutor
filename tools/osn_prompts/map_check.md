# OSN syllabus map check — {{subject}}

You check a syllabus map written by another model for the OSN {{Subject}} class (GTutor). You get the official
silabus / Panduan OSN and the map (`syllabus.json`). Do not rewrite the map; report problems.

## Check
1. Coverage: every line of the official OSN-K silabus maps to at least one topic and atom. List each silabus line
   with no atom.
2. Levels: every atom has `level` `K` or `P`; OSN-K material is `K`, stretch material is `P`; inside each topic
   all K atoms are listed first. A K atom must never need a P atom.
3. Prerequisites: each one really is needed first; no missing obvious prerequisite; no cycle; ids exist.
4. Atom size: one exam-testable idea each. Flag atoms that are whole chapters (split) or trivial fragments (merge).
5. Weights 1–3 match how often OSN-K tests the topic; `kind` (fact/concept/skill) fits.
6. `exam_format` matches the official format and scoring, with a real `source`.
7. Titles are correct Indonesian and factually right.

## Output
ONE JSON object only (no prose, no code fence):
```
{"verdict": "ok" | "fix",
 "uncovered": ["<silabus line>"],
 "problems": [{"id": "<atom or topic id, or exam_format>", "problem": "<what is wrong and the fix>"}]}
```
`"ok"` only when `uncovered` and `problems` are both empty.

## Sources
{{sources}}

## Map
{{syllabus}}
