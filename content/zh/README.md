# Chinese class content

`audio/` and `audio.json` are built by `python tools/build_zh_audio.py <audio-cmn folder>`: real recordings from
[audio-cmn](https://github.com/hugolpz/audio-cmn) (CC BY-SA 4.0): words read by Yue Tan (recording: Nicolas Vion),
syllables read by Chen Wang, prepared by Hugo Lopez. Words are joined from syllables where there is no recording of
their own.

`words.json` is built by `python tools/build_zh.py <folder with hsk30.csv and cedict.txt>`; don't edit it by hand.
Put better meanings in `overrides.json`. `starter.json` is the order of the first words.

- Levels: HSK 1 to 3 of the 2021 standard (GF0025-2021), from [ivankra/hsk30](https://github.com/ivankra/hsk30) (MIT).
  The 2025 exam syllabus has fewer words per level.
- Meanings, pinyin and measure words: [CC-CEDICT](https://cc-cedict.org), published by MDBG,
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); shortened and partly reworded here, under the
  same licence.
- Only the HSK 1 meanings have been read through; levels 2 and 3 are the dictionary's wording.
