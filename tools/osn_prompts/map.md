# OSN syllabus map — {{subject}} (biologi | kimia)

You build `content/osn/{{subject}}/syllabus.json` for the OSN {{Subject}} class of GTutor, a drill app for
Indonesian students preparing for OSN-K (and later OSN-P). Read the official silabus and Panduan OSN given below.

## Output
Reply with ONE JSON object only (no prose, no code fence), exactly this shape (CONTENT_FORMAT.md, "OSN classes"):

```
{"title": "OSN {{Subject}}", "released": false,
 "exam_format": {"questions": N, "minutes": N, "kinds": ["bs", "mc"], "source": "<document, year, page>",
                 "scoring": {"bs": {"4": .., "3": .., "2": .., "1": .., "0": ..},
                             "mc": {"right": .., "wrong": .., "blank": ..}}},
 "topics": [{"id": "<short_id>", "title": "<Indonesian title>",
             "atoms": [{"id": "<bio|kim>.<topic id>.<name>", "title": "<Indonesian>", "prereqs": ["<atom id>"],
                        "level": "K", "weight": 1, "kind": "fact"}]}]}
```

## Rules
- Every line of the official OSN-K silabus maps to at least one topic. Add OSN-P stretch atoms on top.
- **List K atoms first**: inside every topic, all `"level": "K"` atoms come before any `"level": "P"` atom.
  Mark every atom's level: `K` = tested in OSN-K, `P` = OSN-P stretch. A K atom never has a P atom as prerequisite.
- An atom is one exam-testable idea (fact, concept or skill), not one sentence and not a whole chapter.
  Aim for about 1.000–1.200 K atoms for the subject.
- `kind`: `fact`, `concept` or `skill` (a skill is a calculation or procedure; Kimia skills get calc templates).
- `weight` 1–3: how often OSN-K tests this atom's topic (3 = nearly every year).
- `prereqs`: atom ids that must be known first; existing ids only; no cycles. Keep chains short.
- Ids: lowercase ASCII, underscores, stable (`kim.stoikiometri.konsep_mol`); topic ids short (`stoikiometri`).
- Titles in Indonesian, one line, stating the idea itself ("Jumlah mol dari massa: n = m / Mr").
- `exam_format`: the official OSN-K format and scoring, with `source` naming the document and page. If the
  silabus gives no official rule, say so in `source` and use the format of the latest OSN-K paper.
- Topics and atoms in teaching order (ties in lesson order are broken by syllabus order).
- `released` stays `false`.

## Sources
{{sources}}
