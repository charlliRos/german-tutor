# Chinese class content

`audio/` and `audio.json` are built by `python tools/build_zh_audio.py <audio-cmn folder>`: real recordings from
[audio-cmn](https://github.com/hugolpz/audio-cmn) (CC BY-SA 4.0): words read by Yue Tan (recording: Nicolas Vion),
syllables read by Chen Wang, prepared by Hugo Lopez. Words are joined from syllables where there is no recording of
their own.

`words.json` is built by `python tools/build_zh.py <folder with hsk30.csv and cedict.txt>`; don't edit it by hand.
Put better meanings in `overrides.json`. `starter.json` is the order of the first words.

- Levels: HSK 1 to 6 of the 2021 standard (levels 1 to 3 first, 4 to 6 added later) (GF0025-2021), from [ivankra/hsk30](https://github.com/ivankra/hsk30) (MIT).
  The 2025 exam syllabus has fewer words per level.
- Meanings, pinyin and measure words: [CC-CEDICT](https://cc-cedict.org), published by MDBG,
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); shortened and partly reworded here, under the
  same licence.
- Only the HSK 1 meanings have been read through; the rest is the dictionary's wording. Entries where the dictionary's cross-references left dangling brackets ("abbr. for )", "CL:", "Taiwan pr.") were rewritten in `overrides.json`; a test fails if new ones appear.

## Grammar, stories and practice exams

`grammar.json`, `stories.json` and `exams.json` were written for this app with AI help. The HSK 1 samples were read by
a native speaker; the rest has not been yet. `python tools/validate_zh.py` checks that each splits into listed words up to its
level (plus a few names and everyday words noted in the item; a compound of listed words also passes), that the pinyin matches the word list and that each question has one answer among its options. It cannot tell
whether a sentence sounds natural or whether a second option would also fit.

`examples/hsk<level>.tsv` holds one example sentence for each word (word id, sentence, pinyin, English), written with
AI help; no native speaker has read them. A sentence may use words one level above its own. Add or replace one with
`python tools/zh_examples.py <level> <draft>` (draft lines: `word|sentence|English`).

`stories.json` also holds one serial reader per level (8 chapters each, ids `r<level>-<n>`), read in order; like the
example sentences, a chapter may use words one level above its own.

Levels 4 to 6 were added on 2026-12-16: words, dictionary meanings, recordings and example sentences. Their grammar
points, stories, serial readers and practice exams followed on 2026-12-17. All of it was written with AI help and is
unread by a person. Add more with `python tools/zh_content.py <level> <draft> <cedict.txt>` (the draft format is
described at the top of the tool).
