# Chinese class: up to the German class's depth

Asked for by the user on 2026-12-16 ("do it all"). Branch `chinese-depth`; merged only on the user's yes.

## Stages, in order
- [x] A1. An example sentence for every HSK 1-3 word (2,187): on the word card, and as two new questions
  (fill the gap; hear the sentence). `content/zh/examples/hsk{1,2,3}.tsv`, checked by `tools/validate_zh.py`.
- [x] A2. The daily lesson also has a story (or a look-back at one already read) and a part of a practice exam.
- [x] B. Longer graded readers, read over several days; three practice exams per level.
- [x] E. Parent report for Chinese; grammar from 31 to about 46 points.
- [x] C. HSK 4, then 5 and 6: words, meanings, recordings, sentences.
- [x] D1. Typed writing in characters (2026-12-17): off until the kid has typed 中文 on that computer.
- [x] D2. Speaking (2026-12-17, approved). Test on the word recordings: told the expected word, the small Chinese Vosk
  model accepts the right word 84-98% and another word 1-6%, but wrong tones 51-86%; listening freely it rejects wrong
  tones but accepts the right word only 30-82%. So: words and sentences are checked by their sounds, tones by the kid's
  ear, practice only (no schedule, no accuracy). Not tried: children's voices, real microphones.

## Rules
- Single words are played from recordings; the computer voice reads sentences only. No tone is graded by ear.
- Content is written with AI help and checked by `tools/validate_zh.py`. No native speaker has read it unless
  `content/zh/README.md` says so; show the user a sample of each level.
