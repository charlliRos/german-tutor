# Deutsch mit Fritz & Pip

An offline German tutor for the terminal (Windows, Linux and macOS), made for teenagers.
Fritz the Dackel and Pip the robin say hello when it starts.

**Every day:**
1. **Warm-up (scored).** About 10,000 words and phrases: the most common German of everyday conversation (including slang, with rude words marked as such), everyday things, STEM and "official German" (offices, forms, taxes, permits): English→German or German→English, with the German read out loud. For words you've met before, some questions use the word's example sentence instead: **fill the gap** with the right form, or **listen and type** the sentence. Sometimes you say the word into the microphone and hear your recording next to the correct pronunciation; an offline **speech check** shows what it heard, and a word it didn't hear is typed instead. The warm-up **starts with 45 questions and grows about half a question per practice day, to 200 after about 10 months**. It mixes new words, words that are due (spaced repetition) and extra practice on weaker words. Words that are due always come first; new words (5 on the first day, one more every 3 practice days, at most 10 a day) only fill the room left, so old words never pile up unreviewed. Missed words come back at the end, again and again, until you get them right. Then come **irregular verbs from the books** (ging, ist gegangen): once a verb turns up in a paragraph you've read, it's practised with the gap in its book sentence, on the same repetition schedule as the words. Then **der, die or das?** for the nouns you've started (with the ending rule when there is one: -ung is always die), and a few **grammar** questions made from real sentences: the missing article (mit d___ Bus → dem, with the case rule), the missing adjective ending (einen neu___ Laptop → en), and putting the words in order. Misses come back until they're right. Run it again any time for extra practice.
2. **Reading (not scored), built on repetition.** The next 2 paragraphs of a German classic (`units_per_day` in `config.json`), read aloud, in 3 rounds: translate it to English, see what it means (explained in English, with key words), read it into the mic, then translate it back to German. Your answer is shown next to the reference so you can grade yourself. After the new paragraph comes a **look back**: every paragraph returns in each of the next 2 sessions (session 3 repeats sessions 1 and 2) and again 1, 3, 7, 16 and 35 days after you learned it, each time with a different exercise: read it out loud, translate 3 of its sentences in a row either way, listen to one of its sentences and type what you hear, or shadow it (hear a sentence, say it straight after, and hear yourself next to the voice, a few sentences in a row) (each word is marked right, small slip or wrong). "Needs work" means it comes back next session. The paragraph's key words also come back in the next warm-up, new ones and ones you already know, and their word cards show the sentence from the book they came from. Long books go from key scene to key scene, with short English "Meanwhile in the story…" recaps, all the way to the ending. To start a book again, use "Choose a book".

3. **Exam practice (the third part of the daily lesson, and menu 9).** Like the real exam, each reading and listening part starts with a solved example, and conversations have different voices (made from the one German voice, higher or lower: nothing extra to download). **Speaking** has the real tasks too: task cards, the computer plays the partner, the kid answers into the microphone, and the speech check shows what it heard, whether it was enough and had the key words, then plays a good answer. **Writing** gets an examiner-style check (an estimate): length, the task's points, greeting and closing, linking words, capital letters, possible spelling mistakes. Where the real exam uses pictures, so does the app: drawn right in the terminal, in real pixels in Windows Terminal and other modern terminals, as coloured blocks elsewhere (`"pictures"` in `config.json`; menu 7 checks that pictures show). Each day's lesson ends with one exam part at the kid's goal level: one that's due again first, then ones not tried yet, then the weakest. Practice exams in the format of the **Goethe-Zertifikat A2 and B1** (B1 is what most jobs in Germany ask for; A2 is the step before). Reading and listening are marked by the app, with an explanation for every mistake and the transcript of each recording; writing is checked against a model answer and the task's points. Every text was written for this app (and checked by a second AI); each exam links the official free practice papers for the real thing. The parent report shows the best score per module against the 60% pass mark.

**How long, and which words.** A day takes about **40 minutes**: the warm-up holds as many questions as fit at the kid's own pace, due words first, and whatever doesn't fit waits for tomorrow (change `session_minutes` in `config.json`, or `"session_minutes"` in a kid's profile). Each kid picks a **goal** (A2 everyday German, B1 for work, C1 for university) and up to four favourite topics; the goal decides the level and mix of new words (A2: almost only everyday words), and favourite topics come first among equally common words. Change both in **My progress** (menu 5 → g). Words that are really known come back after 75 and then 150 days, so the daily reviews stay short. The number of new words adapts: fewer while reviews go badly or many words keep slipping, a couple more while it goes very well, none while catching up after skipped days.

**Made to stick.** The plan behind all this is in [docs/LEARNING_DESIGN.md](docs/LEARNING_DESIGN.md); what's recommended but not built yet is in [docs/RECOMMENDATIONS.md](docs/RECOMMENDATIONS.md). In short:
- **Placement:** a kid who already knows some German finds their level in about ten minutes (offered at the start, and in My progress → p). Words from the bands they clearly know are checked once over two weeks instead of taught from scratch.
- **Words that keep slipping** (missed 4 times) switch to their example sentence as the cue, and the kid writes their own memory hook, shown on every later miss. Sometimes such a word is paired with the word it gets mixed up with ("which one means *to borrow*?"). After 8 misses a word takes a 30-day break. Short words with several meanings (*mal*, *doch*, *nur*) are always asked inside their example sentence.
- **Phrases from your own writing:** after a writing task in exam practice, three sentences of the model answer come back as fill-the-gap cards the next day and three days later.
- **Speaking turns are from memory:** the English is shown, the kid says the German, then sees and hears it.
- **Capital letters count:** "der hund" is almost right; German nouns take a capital.
- **Books open when they're readable:** reading only helps when about 95% of the words are known, so each book shows how many of its words the kid knows. New kids start with graded readers written for the app (A1, A2 and B1, two of them short modern stories set in Köln and Leipzig). The classics open as the vocabulary grows (Borchert at about 2,500 words), and before a paragraph with too many new words, the app shows the words you'll need first. A book can still be opened on purpose.
- **Prove it:** after a confident self-grade, sometimes one sentence of the text must be typed back in German, and the app checks it.
- **Skill graph:** 46 grammar points (A1 to B2) with prerequisites, word sets by level and topic, and the exam tasks. My progress and the parent report show "Ready for A2/B1" and the grammar to work on next, and the report explains any skill that's stuck (for example "adjective endings at 52% because the dative articles aren't solid yet"). Grammar questions lean towards what's being learned; exam mistakes send their words back into the daily practice.

No AI at runtime. After setup it needs no internet. Speech is generated offline with [Piper](https://github.com/OHF-Voice/piper1-gpl); the speech check uses the offline [Vosk](https://alphacephei.com/vosk/) small German model (~45 MB, downloaded by setup and `gtutor update`). A look back that is read aloud or shadowed only counts when the speech check heard it; the parent report shows how many speaking turns were heard.

## Chinese class

Choose **2** on the first screen. Simplified characters, HSK words of levels 1 to 6 (an example sentence for every word; grammar, stories and exams for every level): a daily lesson (the first 200 words
count as known from the start, `zh_known_words` in `config.json`; then 8 new words a day plus
reviews: meaning, character, pinyin typed with tone numbers like `ni3 hao3`, listening, measure words), tone
practice, grammar, stories, exam practice, word cards, progress, writing and speaking practice. There are 91 grammar points; each of the six levels
also has 5 short stories, one serial reader of 8 chapters and three practice exams of 30 questions. The exams are in the HSK style but are
not official papers: no pictures, no handwriting. The daily lesson is made for about 40 minutes: after its 90 words (`zh_lesson_words`) it reviews grammar already studied,
teaches one grammar point, brings a story and exam questions, and practises the day's words again in other ways (at
most `zh_lesson_max_rounds` times through, and no longer once `session_minutes` are used, so it doesn't grow with the
words known). Only the first answer of the day moves a word's review date. A kid who stops or closes the
window carries on where they were when they open the lesson again the same day. A kid who finishes the day's lesson and wants more can start another one the same day: it brings a new
batch of words and other known words, and nothing asked earlier that day comes back (the days in a row and the review schedule don't change). Each word has an example sentence, used on its card and in fill-the-gap and listening questions.
Once a kid knows 40 words the daily lesson also brings a story, which comes back after 1, 3, 7, 16 and 35 days (read
again or heard), and from 150 words five practice-exam questions. Words are played from real recordings; sentences are read by the computer voice. **Speaking practice** (menu 9) uses the words already learned
and their sentences: the kid hears one, says it, and hears their recording next to the real one. The computer checks
the words, **not the tones** (told what to listen for, it accepts wrong tones about half the time or more), so it is
practice only: it doesn't move the review schedule or count into accuracy. `gtutor update` downloads the Chinese
speech checker (about 44 MB). Most of the content has not been read by a native speaker: **w** ("this looks wrong") on a new-word
card, after a wrong answer, in stories, grammar and exams (in word cards: `w 3`) marks it, with an optional note; the
marks are listed in the parent report until that content changes. Sources and limits: [content/zh/README.md](content/zh/README.md).

**Writing in characters** (menu 8): the kid types Chinese with the computer's own Chinese keyboard. To add it on
Windows: Settings → Time & language → Language & region → Add a language → Chinese (Simplified); Windows key + Space
switches keyboards. Menu 8 first asks the kid to type 中文, and only then are writing questions asked: write a word
(heard, with its English) or a sentence you hear, in the menu and in the daily lesson. Answers must be characters;
punctuation doesn't count, and a different character with the same sound counts as almost. Pasting is blocked, also
for typed pinyin: on Windows the clipboard is locked while an answer is being typed.

## OSN Biologi and OSN Kimia (in Indonesian)

Choose **3** (Biologi) or **4** (Kimia) on the first screen. Preparation for the Olimpiade Sains Nasional (OSN-K, with the
provincial OSN-P topics as a stretch): everything the student sees is in Bahasa Indonesia, and Fritz and Pip talk Indonesian
here too. Biologi has 44 topics and Kimia 41, each with study cards (kartu belajar) and practice questions: multiple choice,
true/false statements (B/S) and the other formats of the OSN-K exam. A day (about 40 minutes) has four parts: reviews of
topics studied before, new topics (cards first, then a few short questions), questions in the OSN-K format, and the day's misses
again. A kid who finishes can start a second lesson the same day: other atoms and other questions, nothing repeated. The menu
also has practice exams (full OSN-K format, timed), a card browser, a progress screen with the misconceptions the kid keeps
falling for, and a placement test that skips topics the kid already knows. The review schedule is the same spaced repetition as
German, kept apart: OSN answers never touch the German word boxes.

A topic only appears once every card and question has been fact-checked by a second AI (a topic without a review file stays
hidden): the live list and how it was made are in [docs/OSN_STATUS.md](docs/OSN_STATUS.md), the file format is in
[CONTENT_FORMAT.md](CONTENT_FORMAT.md), and `python tools/validate_osn.py biologi` (or `kimia`) checks it. Nothing was read
by a subject teacher yet. `gtutor update` brings new topics. `gtutor --osn-preview` opens the classes for teachers without saving anything.

## Analytics (internal use)

For the developers only: the app can send each kid's answer log and session times to a server, to see how the kids
are doing. It is **on by default**: `analytics_default.json` (shipped with the app) holds the server address and an
upload-only key, so `gtutor update` is all a tester needs. That key can only send data, never read the dashboard (the
admin key stays on the server and with the developers). A computer can use other settings in `analytics.json` (next
to `config.json`, never committed) or the environment variables `GTUTOR_ANALYTICS_URL` / `GTUTOR_ANALYTICS_KEY`;
`{"enabled": false}` in `analytics.json` (or `GTUTOR_ANALYTICS=off`) turns it off. Uploads run in the background,
resume where they stopped after being offline, and never slow the app down. The server (`server/analytics_server.py`, standard library only) stores every event once in
SQLite and shows a dashboard at `/?key=<secret>`. Set it up with `GTUTOR_ANALYTICS_KEY=<admin secret> [GTUTOR_ANALYTICS_UPLOAD_KEY=<upload secret>] python3
server/analytics_server.py --host <address> --port 8765`.

Chinese answers count in all its tables, and also get a table of their own (Chinese class). The dashboard counts days since practice in the server's local date: start it with the kids' time zone
(for example `TZ=Asia/Jakarta`).

## Install

Needs internet once (setup downloads the libraries, the German voice and the speech checker, ~110 MB).

### Windows

1. **Install Python and Git** (skip what you already have). In PowerShell:
   ```
   winget install Python.Python.3.12
   winget install Git.Git
   ```
   Or download Python from [python.org](https://www.python.org/downloads/) (tick **"Add python.exe to PATH"**) and Git from [git-scm.com](https://git-scm.com/downloads).
2. **Get the app.** Open a **new** PowerShell window and run:
   ```
   git clone https://github.com/charlliRos/german-tutor.git
   ```
   This creates a `german-tutor` folder. (Without Git you can click **Code → Download ZIP** on GitHub and unzip it, but then `gtutor update` won't work.)
3. **Run setup.** Double-click **`setup.bat`** in the app folder. It takes a few minutes and also adds the `gtutor` command.
4. **Start.** Open a **new** terminal and type:
   ```
   gtutor
   ```
   Or double-click `run.bat`. Type your name: a short welcome explains how it works and offers to test your speakers and microphone (also in the menu as **7**).

### Linux (Debian/Ubuntu)

```
sudo apt install python3-venv libportaudio2 git
git clone https://github.com/charlliRos/german-tutor.git
cd german-tutor
./setup.sh
gtutor            # in a new terminal; or ./run.sh
```

### macOS

Not tested on a Mac yet. Every library it needs has a Mac version (Apple Silicon and Intel).

```
xcode-select --install          # installs git (skip if you have it)
git clone https://github.com/charlliRos/german-tutor.git
cd german-tutor
./setup.sh
gtutor            # in a new Terminal window; or ./run.sh
```

It needs Python 3.10 or newer (`python3 --version`; if it's missing, get it from [python.org](https://www.python.org/downloads/)). The first time the microphone is used, macOS asks whether Terminal may use it: click OK.

**Any computer:** needs 64-bit Python 3.10 or newer. On Windows on ARM, install the x64 Python. On a Raspberry Pi, use the 64-bit Raspberry Pi OS.

### Options

```
gtutor --profile Anna    # skip the name chooser
gtutor --no-audio        # no speech or microphone
gtutor update            # get the latest words, books and fixes
gtutor --latest           # update, then start (without internet it just starts)
gtutor --osn-preview     # teachers: open the OSN classes before release, saves nothing
gtutor report            # every kid's progress on one screen (for parents)
gtutor host              # duel: wait for the other player (same Wi-Fi)
gtutor join 192.168.1.23 # duel: join the host at that address
```

## Progress

Each kid has a profile. Progress is saved automatically after every word and every paragraph, so quitting is safe: type `q` (or press Ctrl+C) to leave an activity, and `q` on the menu to close the app:
- `data/profiles/<name>.json`: word boxes, reading position, daily history
- `data/profiles/<name>_journal.jsonl`: every translation they typed, with their self-grade
- `data/profiles/<name>_attempts.jsonl`: every answer (typed, said or self-graded), only ever added to. If the progress file is ever damaged, the word boxes can be rebuilt from it.

### Checking progress (for the parent)

```
gtutor report                 # all kids
gtutor report --profile Anna  # one kid
```

It starts with a one-line overview per kid. Then, for each kid: when they last practised, practice days and time in the last 7 and 30 days, a 4-week calendar, words learned, reading position, how often cheating was caught (last 30 days), the 10 words they still miss most, and their last 5 translations next to the reference (with the grade they gave themselves). Practice time counts the time between answers; one long pause counts as at most 5 minutes. The report only reads the profiles. A kid who has started the Chinese class also gets a **Chinese** section (words started and learned per HSK level, lessons and days in a row in the last 7 days, stories and grammar done, best exam scores, anything marked "this looks wrong"), and a kid in OSN Biologi or Kimia gets a section per class (OSN-K atoms learned, the last 3 practice exams against the 70% target, minutes a day for 7 days).

### Duel (two computers, same Wi-Fi)

Two kids side by side race through the same 10 words: 100 points for a right answer plus up to 50 for speed, 50 for "almost". Each screen shows both scores and progress bars, updated live while you type.

- **Challenge someone:** when both apps are open on the same Wi-Fi they find each other by themselves. The menu shows who's online ("Online: Ben (doing a warm-up)"); in menu **8**, pick the other kid to challenge them. They see "Anna challenges you to a duel!" at the top of their next screen and accept in menu **8** (**a**), and the duel starts.
- **Challenge someone to play later** (no need to be at the computers together): menu **8** → **c**, pick a kid the app has met on this Wi-Fi before. You play 10 words right away; they get "Anna challenges you: 10 words, Anna scored 1240. Beat it!" and play the same words whenever they like within 7 days (menu **8** → **p**); then both see who won. The challenge and the answers are kept in both profiles and travel whenever **both apps are open at the same time** on the same Wi-Fi (not necessarily while anyone is playing): if Anna closes the app before Ben's is open, Ben gets it the next time both are open. Both apps score both kids' answers the same way, so they always agree.
- **By address** (if the Wi-Fi doesn't let the computers find each other): on one computer menu **8** → **h** (host), or `gtutor host`; it shows its address, e.g. `192.168.1.23`. On the other: menu **8** → **j** and type that address, or `gtutor join 192.168.1.23`.

**Seeing each other's results:** while both apps are open, each one hears when the other finishes something: "📣 Ben just finished a warm-up: 38 of 40 words right · 14 min · 6 days in a row. Your turn!" appears at the top of the next screen (never in the middle of a question), and the finish screen shows the other kid's day next to yours. It's built to be reliable rather than instant: every few seconds each app sends its whole last week of results again (so a lost message never matters), directly to computers it has met before as well as to the whole Wi-Fi, and each app keeps what it has heard in the kid's profile. Nothing is lost when the other app isn't open: the next time both are open at the same time, the news catches up ("Ben has practised today already…", "While you were away, Ben practised on Sat 19 Sep: …"). Both computers need the same app version (`gtutor update` on both). **It's off until each kid says yes.** The first time a kid opens the app, it asks once, because sharing sends their name and results to every computer on the Wi-Fi (fine at home, not on school or public Wi-Fi). They can switch it on or off later in menu **8** → **w**. A parent can decide for everyone in `config.json`: `"share_on_wifi": true` (always on, no question) or `false` (always off: nothing is sent or received; duels by address still work). By default names from other computers are not verified: anyone on the same Wi-Fi could pretend to be one of the kids, which is another reason to use it only at home. To lock it, set the same `"wifi_code": "some words"` in `config.json` on every family computer: every message is then signed with it and unsigned or wrongly signed ones are ignored (a recorded message could still be replayed, so it's for home networks). Chinese practice is shared too (finished lessons and the days in a row in Chinese, apart from German), also while a kid is in the Chinese class.

The host picks the words (words both kids have already started, then common everyday words), starts the round, and works out the final scores; both screens show the same result and the winner. No internet, account or server: the computers talk directly (duels on TCP port 50505, finding each other with small UDP broadcasts on port 50506), and only computers on the local network are listened to. The first time a computer hosts, Windows asks whether Python may use the network: allow it on **private** networks. If one player leaves or the Wi-Fi drops, the other is told and goes back to the menu. Duels don't change the word schedule.

#### Connecting two computers (check once)

Connecting is automatic: with both apps open on the same Wi-Fi, they find each other within about 10 seconds. Nothing to type. For that to work, check once on **each** computer (and each kid must have said yes to finding the others: menu **8** → **w**):

1. **Allow Python through the firewall.** The first time the app starts, Windows asks whether Python may use the network: click **Allow**. If someone clicked Cancel: Windows Security → Firewall & network protection → *Allow an app through firewall* → tick **Python** (Private).
2. **Set the Wi-Fi to Private.** Windows often marks a new Wi-Fi as *Public*, and then the firewall blocks the app even after Allow: Settings → Network & internet → Wi-Fi → click your network → **Network profile type: Private**.
3. **Same Wi-Fi, not a guest network.** Guest networks and routers with "AP isolation" (or "client isolation") stop computers from seeing each other. Normal home Wi-Fi is fine.
4. **Same app version.** Run `gtutor update` on both computers.
5. **Meet once.** For a challenge to play later, both apps must have been open at the same time at least once, so each knows the other kid.

**Still not found?** Use the backup: on one computer menu **8** → **h** (it shows an address like `192.168.1.23`), on the other menu **8** → **j** and type that address. If even that fails, it's the firewall (steps 1–2) or the router (step 3).

### Answers the app marked wrong but were right

The checker is forgiving (typos, umlauts, British/American spelling, "don't" = "do not", singular or plural, a word or two extra), but it can't know every correct answer. After a wrong answer the kid can press **o** (*my answer was right too*): it counts, and the word comes back once more to be sure. Every such claim is kept, and `gtutor report` lists them. Review them with `python tools/review_claims.py` (y = accept, n = reject): an accepted answer goes into the word bank and counts for every kid from then on. To let someone else (e.g. Astra) decide: `--export claims.json`, fill in each `"decision"`, then `--apply claims.json`.

### No cheating

- **Pasting doesn't work.** A terminal can't switch paste off, but pasted text arrives all at once and typing doesn't, so the app throws it away (with a buzz). On Windows the clipboard is also locked while an answer is being typed, so nothing on the computer can copy or paste until Enter is pressed. In the classic Windows console, mouse select and right-click paste are also switched off while the app runs.
- **Every typed answer is a serious try.** However wrong, a typed answer is never called random or a guess: it's marked, and the right answer is shown. Typing `?` (don't know) is always fine.
- **A gentle word, not a penalty.** An answer with swear words (English, German or Indonesian) or obvious keyboard mashing gets a calm page from Fritz and Pip: it's OK to get things wrong, type `?` if you don't know, take a breath. The answer is then marked as usual; nothing goes in the report. In the OSN classes the page is in Bahasa Indonesia.
- **Pasted = redo + extra repetition.** A new paragraph is done again from the start (all 3 rounds), a look back is done again at once, and the paragraph comes back in 2 extra sessions. A pasted word or verb counts as wrong and comes back in the "again until it sticks" rounds. "My answer was right too" still counts, but the word comes back once more.
- **The repeat rounds end.** Missed words, verbs, genders and grammar come back in rounds, at most 3 rounds each and about 10 minutes of repeating in one run of the app. From round 2 the answer is shown first, and a small slip counts as right. When a limit is reached, what is still missed is listed once with its answers and comes back in a later session (the schedule was saved when it was first answered). The rest of the session has no time limit.

`data/` is not uploaded to GitHub. To move a kid to another computer, copy `data/profiles/` across.

## If something doesn't work

The app never stops because a part is missing: it says what's wrong at the top of the menu and carries on without it.

- **Smart App Control (or a school's app policy) is fine: keep it on.** It blocks a few rare, unsigned files the app uses; the app works around each one. The voice speaks from prepared pronunciations (the voice itself runs on Microsoft's signed engine), pictures come from ready-made PNGs, and the speech check uses Windows' own German speech recognition when the German speech pack is installed. If the voice still can't start, the app uses the computer's own German voice instead. If there's none yet: *Settings → Time & language → Speech → Add voices → Deutsch*, then restart the app. (On a Mac: *System Settings → Accessibility → Spoken Content*; on Linux: `sudo apt install espeak-ng`.) The same policy may block the speech checker; speaking turns then just aren't checked. To get everything back on your own computer, Smart App Control can be switched off in *Windows Security → App & browser control* (note: Windows can't switch it on again without a reset); on a school computer, ask IT to allow the app's folder.
- **Technical details of sound problems** (a voice that can't start, a stopped microphone) are in `data/problems.log`; the screen only says it in plain words.
- **No sound or microphone:** menu 7 tests speakers, microphone and pictures; `config.json` has `output_device` / `input_device`.
- **Pictures look like strange letters:** menu 7 switches that computer to simpler pictures.
- **"Oops, something went wrong":** progress is saved. The details are in `data/crash.log`; send that file to whoever set up the app.

## Updating

To get the latest app, words and books, type:
```
gtutor update
```
It downloads the changes from GitHub, installs new libraries (the exact, hash-checked versions in `requirements.lock`) and downloads the voice and speech checker if they are missing. It never touches progress, and your own `config.json` edits are kept. (If the menu says the speech checker isn't downloaded yet, run `gtutor update` once more.)

Or update and start in one go (handy for the kids' shortcut; without internet it just starts the version you have):
```
gtutor --latest
```

If you installed from a ZIP (no git), download the new ZIP instead, unzip it over the old folder, and keep your `data/` folder.

## Settings

Edit `config.json`: warm-up size (`warmup_start`, `warmup_max`, `warmup_growth`, `new_word_share`), the mix of everyday / STEM / official words (`bank_shares`), paragraphs per day, look backs per session (`paragraph_reviews_per_session`), key words from reading per day (`reading_words_per_day`), der/die/das cards per day (`genders_per_day`), grammar questions per day (`grammar_per_day`), how often a question uses the example sentence (`sentence_tasks`), the speech check on/off (`speech_check`), finding the other kids on the Wi-Fi (`share_on_wifi`: `"ask"`, `true` or `false`; `wifi_code` to sign the messages with a family code), `show_content_problems` (say at start how many content problems there are, for the teacher), how often to speak, speech speed, sound effects on/off (`sound_effects`), how many seconds before the next question starts by itself after a right / wrong answer (`auto_next`), microphone/speaker device. To list audio devices: `.venv\Scripts\python -m sounddevice`.

## Adding content (for the parent)

- The format is described in [CONTENT_FORMAT.md](CONTENT_FORMAT.md). Vocabulary goes in `content/vocab/*.json`, books in `content/books/*.json`.
- New book: `python tools/split_text.py text.txt content/books/11_author_title.json --title ... --author ...` creates the units. Then fill in `en`, `explain_en` and `words`.
- More everyday words: `python tools/frequency_words.py` lists the most common German words (top 15,000 from film and TV subtitles) that the warm-up doesn't have yet, most common first. It needs `.venv\Scripts\pip install simplemma` (only for this tool).
- Words taken out in the word-bank audit (duplicates, words spelled like English, old-fashioned or film-only words) are listed with the reason in [REMOVED_WORDS.md](REMOVED_WORDS.md).
- Then record what changed: `python tools/item_versions.py --update` (it notes whether the answer, the wording or only an example changed, so old results stay honest). Never change or reuse an id, and never renumber a book's paragraphs: add new ones at the end.
- After adding or changing German text or pictures, also run `python tools/phoneme_cache.py` (prepared pronunciations) and `python tools/render_pictures.py` (ready-made pictures); the tests remind you.
- Always run `python tools/validate_content.py` afterwards.
- For the family learning platform: `python tools/export_olr.py` writes everything in its format ([docs/OLR_INTEGRATION.md](docs/OLR_INTEGRATION.md)). The typed-answer checker is specified in [docs/TEXT_SCORER_SPEC.md](docs/TEXT_SCORER_SPEC.md).
- How the code is laid out: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- Libraries: `requirements.txt` has the allowed ranges; `requirements.lock` has the exact versions with hashes (setup and `gtutor update` use it first). Remake it after changing the ranges: `uvx uv pip compile requirements.txt --generate-hashes --universal --python-version 3.10 -o requirements.lock`.
- Tests: `python -m unittest discover -s tests -t .` (also run on every push by GitHub Actions, `.github/workflows/tests.yml`, on Python 3.10 and 3.12; 3.10 is the oldest the app supports).

Texts are public domain (the author died more than 70 years ago). Spelling is modernised, wording unchanged. Translations were written for this app.

The classics include the Grimm fairy tales (1857 edition) and Hebel's calendar stories, taken from de.wikisource.org. The graded readers (60 paragraphs each at A1, A2 and B1, 24 each in the two short ones) and the newest word entries (about 1,550 words) were written with AI help and have not been checked by a native speaker.

Word frequencies (which everyday words come first): [FrequencyWords](https://github.com/hermitdave/FrequencyWords) by Hermit Dave, from OpenSubtitles 2018, licensed [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); the top 15,000 are in `tools/data/`. The word entries themselves (meanings, examples, notes) were written for this app. The everyday word list includes slang, rude and offensive words so the kids understand real-world German; each is marked with how strong it is.
