"""Checking typed vocabulary answers. The rules, with test vectors, are in docs/TEXT_SCORER_SPEC.md.

Forgiving about case, punctuation, "to"/"the" prefixes and umlaut spelling
(ae/oe/ue/ss are accepted for ä/ö/ü/ß), strict about German noun genders.
A spelling slip that is really another word (die Butter for die Mutter) is wrong, not almost.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass

CORRECT, ALMOST, WRONG = "correct", "almost", "wrong"

ARTICLES = {"der", "die", "das"}
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_CASED_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "ẞ": "ss", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"})
_EN_PREFIXES = ("to ", "a ", "an ", "the ")


_PLAIN = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "s"})
_TYPE_AS = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}


@dataclass
class Check:
    outcome: str
    message: str = ""
    overridable: bool = True  # may the kid say "my answer was right too"?


def normalize(text: str, keep_case: bool = False) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text if keep_case else text.lower()
    text = re.sub(r"\([^)]*\)", " ", text)  # drop "(something)" hints
    text = text.translate(_CASED_UMLAUTS if keep_case else _UMLAUTS)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    text = re.sub(r"['’`\-]", "", text)  # E-Mail == Email, geht's == gehts
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def english_forms(text: str) -> set[str]:
    """All accepted spellings of one English answer, e.g. 'to go' -> {'to go', 'go'}."""
    forms = set()
    # "in the end, at the end" lists two meanings: each one alone is right, and so is the whole entry
    for alt in [text, *re.split(r"[/;,]", text)]:
        n = normalize(alt)
        if not n:
            continue
        forms.add(n)
        for prefix in _EN_PREFIXES:
            if n.startswith(prefix):
                forms.add(n[len(prefix):])
    return forms


def _distance(a: str, b: str) -> int:
    """Edits between two strings; two neighbouring letters swapped (ei/ie: ziegen for zeigen) count as one."""
    rows = [list(range(len(b) + 1))]
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            best = min(rows[-1][j] + 1, cur[j - 1] + 1, rows[-1][j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                best = min(best, rows[-2][j - 2] + 1)
            cur.append(best)
        rows.append(cur)
        rows = rows[-2:]
    return rows[-1][-1]


def _is_typo(given: str, expected: str) -> bool:
    if len(expected) < 5 or abs(len(given) - len(expected)) > 2:
        return False
    allowed = 2 if len(expected) >= 10 else 1
    return 0 < _distance(given, expected) <= allowed


def _split_article(text: str) -> tuple[str | None, str]:
    first, _, rest = text.partition(" ")
    if rest and first in ARTICLES:
        return first, rest
    return None, text


def _without_prefix(text: str) -> str:
    for prefix in _EN_PREFIXES:
        if text.startswith(prefix):
            return text[len(prefix):]
    return text


OTHER_WORD = "That's a different word, not a spelling mistake."


def real_german(words) -> frozenset[str]:
    """Every German entry of the bank, normalised, with and without its article: a 'typo' that lands on
    one of these is a different word."""
    forms = set()
    for w in words:
        for de in (w.de, *w.de_alt):
            norm = normalize(de)
            forms.add(norm)
            forms.add(_split_article(norm)[1])
    return frozenset(forms)


def real_english(words) -> frozenset[str]:
    """Every English meaning in the bank, normalised, without "to"/"the"."""
    return frozenset(_without_prefix(f) for w in words for e in w.en for f in english_forms(e))


# British and American spelling are both right; contractions are the same words.
_US = {"colour": "color", "colours": "colors", "favour": "favor", "favourite": "favorite", "flavour": "flavor",
       "neighbour": "neighbor", "neighbours": "neighbors", "honour": "honor", "humour": "humor", "labour": "labor",
       "behaviour": "behavior", "harbour": "harbor", "rumour": "rumor", "centre": "center", "theatre": "theater",
       "metre": "meter", "litre": "liter", "fibre": "fiber", "grey": "gray", "programme": "program", "tyre": "tire",
       "mum": "mom", "maths": "math", "aluminium": "aluminum", "cheque": "check", "catalogue": "catalog",
       "dialogue": "dialog", "defence": "defense", "licence": "license", "offence": "offense", "pyjamas": "pajamas",
       "travelling": "traveling", "travelled": "traveled", "cancelled": "canceled", "jewellery": "jewelry",
       "plough": "plow", "moustache": "mustache", "sceptical": "skeptical", "cosy": "cozy", "draught": "draft",
       "enrol": "enroll", "fulfil": "fulfill", "skilful": "skillful", "storey": "story", "kerb": "curb"}
_NOT_ISE = {"rise", "wise", "raise", "praise", "promise", "exercise", "surprise", "advise", "otherwise", "noise",
            "cruise", "precise", "concise", "expertise", "franchise", "merchandise", "compromise", "disguise",
            "revise", "supervise", "televise", "improvise", "despise", "chastise", "paradise", "premise", "treatise"}
_CONTRACTIONS = {"dont": "do not", "doesnt": "does not", "didnt": "did not", "cant": "can not", "cannot": "can not",
                 "wont": "will not", "isnt": "is not", "arent": "are not", "wasnt": "was not", "werent": "were not",
                 "havent": "have not", "hasnt": "has not", "hadnt": "had not", "shouldnt": "should not",
                 "wouldnt": "would not", "couldnt": "could not", "mustnt": "must not", "im": "i am", "ive": "i have",
                 "youre": "you are", "theyre": "they are", "were": "were", "its": "it is", "thats": "that is",
                 "whats": "what is", "lets": "let us", "theres": "there is", "id": "i would", "youve": "you have"}
_NEGATIONS = {"not", "no", "never", "dont", "doesnt", "didnt", "cant", "cannot", "wont", "nothing", "nobody"}


def _canon(text: str) -> str:
    """English with one spelling: American words, -ize, contractions spelt out (normalised text in, out)."""
    out = []
    for t in text.split():
        t = _US.get(t, t)
        if t not in _NOT_ISE and len(t) > 5:
            for uk, us in (("isation", "ization"), ("ising", "izing"), ("ised", "ized"), ("ises", "izes"), ("ise", "ize")):
                if t.endswith(uk):
                    t = t[: -len(uk)] + us
                    break
        out.append(_CONTRACTIONS.get(t, t) if t != "its" else t)
    return " ".join(out)


def _singular(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "sses", "xes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def _near_miss(given: str, expected: set[str]) -> str:
    """Why a wrong-looking English answer is really almost right ('' if it isn't): the other number, a few
    extra words, or another word order. Never when the answer adds a negation or lists alternatives."""
    words = given.split()
    if set(words) & _NEGATIONS - {w for e in expected for w in e.split()} or {"or", "and"} & set(words):
        return ""
    for e in expected:
        want = e.split()
        if not want:
            continue
        if len(words) == len(want) and [_singular(w) for w in words] == [_singular(w) for w in want]:
            return f"Right word, other number: {e}."
        if len(want) >= 1 and len(words) - len(want) in (1, 2) and all(w in words for w in want) and len(want[0]) > 2:
            return f"A few words more than needed: {e}."
        if len(want) >= 2 and sorted(words) == sorted(want):
            return f"Right words, other order: {e}."
    return ""


def _exact(given: str, expected: set[str], canon: set[str]) -> bool:
    """A normalised answer that is one of the meanings (with or without "to"/"the", in either spelling)."""
    return bool({given, _without_prefix(given)} & expected
                or {_canon(given), _canon(_without_prefix(given))} & canon)  # British/American, contractions


_LIST_SEPARATORS = re.compile(r"[/,;]| or | and ")


def check_english(answer: str, word, real: frozenset[str] = frozenset()) -> Check:
    given = normalize(answer)
    if not given:
        return Check(WRONG, overridable=False)
    expected = set().union(*(english_forms(e) for e in word.en))
    canon = {_canon(e) for e in expected}
    if _exact(given, expected, canon):
        return Check(CORRECT)
    # Several meanings typed ("to go / to walk", "go, walk", "to go or to walk"): right only if every one is.
    parts = [normalize(p) for p in _LIST_SEPARATORS.split(unicodedata.normalize("NFC", answer).lower())]
    parts = [p for p in parts if p]
    if len(parts) >= 2 and all(_exact(p, expected, canon) for p in parts):
        return Check(CORRECT)
    # Typos are judged without "to"/"the", so "to do" isn't a misspelling of "to go".
    if any(_is_typo(_without_prefix(given), _without_prefix(e)) for e in expected):
        if _without_prefix(given) in real:
            return Check(WRONG, OTHER_WORD)
        return Check(ALMOST, "Small spelling mistake.")
    why = _near_miss(_canon(_without_prefix(given)), {_canon(_without_prefix(e)) for e in expected})
    if why:
        return Check(ALMOST, why)
    return Check(WRONG)


def _bare(text: str) -> str:
    """Normalised with umlauts reduced to plain letters (Tür -> tur), to spot a forgotten umlaut."""
    return normalize(unicodedata.normalize("NFC", text or "").lower().translate(_PLAIN))


def _umlaut_message(cand: str) -> str:
    marks = sorted({c for c in cand.lower() if c in _TYPE_AS})
    return (f"it's {cand} with {' and '.join(marks)} "
            f"(no key for it? type {' and '.join(_TYPE_AS[c] for c in marks)})")


def _lowercase_noun(answer: str, expected: str) -> bool:
    """A word the expected answer writes with a capital (a noun, formal Sie) typed in lower case. The first
    word doesn't count: it may only be capital because it starts the phrase ("Wie geht's?")."""
    typed = {normalize(t): t for t in re.findall(r"[\w'’-]+", answer)}
    for token in re.findall(r"[\w'’-]+", expected)[1:]:
        mine = typed.get(normalize(token))
        if token[:1].isupper() and mine and mine[:1].islower():
            return True
    return False


def _all_caps(text: str) -> bool:
    """At least one capital and no lower-case letter (DARES DP2b; OLR's letters: lower case a-z ä ö ü é,
    capitals A-Z Ä Ö Ü ẞ É; ß and everything else count as neither)."""
    upper = False
    for c in text:
        if "a" <= c <= "z" or c in "äöüé":
            return False
        upper |= "A" <= c <= "Z" or c in "ÄÖÜẞÉ"
    return upper


def capital_slip(answer: str, forms, first_lower: bool = True) -> bool:
    """An answer right but for capitals: its capitals match none of the forms, each also with a capital first
    letter (and, with first_lower, a small one). ALL CAPS is not a slip. The same rule as de-tutor's key."""
    variants = set()
    for f in forms:
        variants |= {f, f[:1].upper() + f[1:]}
        if first_lower:
            variants.add(f[:1].lower() + f[1:])
    exact = normalize(answer, keep_case=True) in {normalize(v, keep_case=True) for v in variants}
    return not exact and not _all_caps(unicodedata.normalize("NFC", answer or ""))


def capital_message(answer: str, cand: str) -> str:
    """Only nouns typed small: the noun rule. Other capitals wrong (DIE Brücke, CAFé): check the capitals."""
    if _lowercase_noun(answer, cand) and not any(c.isupper() for c in answer.strip()[1:]):
        return f"Nouns start with a capital letter in German: {cand}."
    return f"Check the capitals: {cand}."


def check_german(answer: str, word, real: frozenset[str] = frozenset()) -> Check:
    given = normalize(answer)
    if not given:
        return Check(WRONG, overridable=False)
    candidates = [word.de, *word.de_alt]
    if given in {normalize(c) for c in candidates}:
        cand = next(c for c in candidates if normalize(c) == given)
        if capital_slip(answer, candidates):
            return Check(ALMOST, capital_message(answer, cand))
        return Check(CORRECT)

    given_article, given_rest = _split_article(given)
    _, bare_given_rest = _split_article(_bare(answer))
    for cand in candidates:
        norm = normalize(cand)
        article, rest = _split_article(norm)
        _, bare_rest = _split_article(_bare(cand))
        has_umlaut = any(c in cand.lower() for c in _TYPE_AS)
        if word.pos == "noun" and article:
            same_word = given_rest == rest
            umlaut = not same_word and has_umlaut and bare_given_rest == bare_rest
            typo = _is_typo(given_rest, rest)
            if typo and given_rest in real:
                return Check(WRONG, OTHER_WORD)
            if (same_word or umlaut or typo) and given_article is None:
                extra = f" Also, {_umlaut_message(cand)}." if umlaut else ""
                return Check(ALMOST, f"Don't forget the article: {cand}.{extra}")
            if (same_word or umlaut) and given_article != article:
                return Check(WRONG, f"Right word, wrong article: it's {cand}.", overridable=False)
            if umlaut:
                return Check(ALMOST, f"It{_umlaut_message(cand)[2:]}.")
            if typo and given_article == article:
                return Check(ALMOST, "Small spelling mistake.")
        else:
            if has_umlaut and _bare(answer) == _bare(cand):
                return Check(ALMOST, f"It{_umlaut_message(cand)[2:]}.")
            if norm.startswith("sich ") and given == norm[5:]:
                return Check(ALMOST, f"It's reflexive: {cand}.")
            if _is_typo(given, norm):
                if given in real:
                    return Check(WRONG, OTHER_WORD)
                return Check(ALMOST, "Small spelling mistake.")
    return Check(WRONG)


# Not a real try: random keys, a word or two for a whole text, or the given text copied back.
# Kept loose on purpose: an honest weak translation still shares plenty of words with the reference.
COPIED_SOURCE = 0.85    # this similar to the text they were given = copied, not translated
FITS_SIMILAR = 0.7      # a typed word this similar to a word of the text fits it (kuche/kueche, hort/hoert)


def _fits(word: str, words: set[str]) -> bool:
    """The word, a misspelling of it, or part of it (kuechentisch/kuechen); words of 4+ letters only."""
    return word in words or len(word) >= 4 and any(
        len(w) >= 4 and (word in w or w in word or difflib.SequenceMatcher(a=word, b=w).ratio() >= FITS_SIMILAR)
        for w in words)


KEYBOARD_ROWS = ("qwertzuiop", "qwertyuiop", "asdfghjkl", "yxcvbnm", "zxcvbnm", "1234567890")
GUESS_SIMILAR = 0.5  # an answer at least this close to the right one is an honest try, never a guess


def looks_random(answer: str, expected: str, cue: str = "", real: frozenset[str] = frozenset()) -> bool:
    """A wrong answer that shows no effort: the cue typed back, one letter for a longer word, or keyboard
    mashing (5+ letters without a vowel, a letter four times in a row, a run of keys like "asdf"). Honest
    mistakes are never guesses: a real attempt, a word from the word list (`real`, normalised), a number."""
    a, e = normalize(answer), normalize(expected)
    if not a or a in real:
        return False
    if cue and a == normalize(cue) and a != e:
        return True
    if len(a.replace(" ", "")) == 1 and len(e.replace(" ", "")) > 3:
        return True
    if difflib.SequenceMatcher(a=a, b=e, autojunk=False).ratio() >= GUESS_SIMILAR:
        return False
    for t in a.split():
        if any(c.isdigit() for c in t) or t in real:
            continue
        if len(t) >= 5 and not any(c in "aeiouy" for c in t):
            return True
        if re.search(r"(.)\1\1\1", t):
            return True
        if len(t) >= 4 and any(t in row or t[::-1] in row for row in KEYBOARD_ROWS):
            return True
    return False


def real_try(answer: str, reference: str, source: str = "") -> str:
    """'' if `answer` looks like a real try at `reference`, else what's wrong with it.
    `source` is the text the kid was given (typing it back isn't translating)."""
    given, ref = normalize(answer).split(), normalize(reference).split()
    if not given or not ref:
        return ""
    if source and len(given) >= 3 and difflib.SequenceMatcher(
            a=normalize(answer), b=normalize(source), autojunk=False).ratio() >= COPIED_SOURCE:
        return "that's the text you were given, not a translation."
    # Only clear junk is caught (idk, sss, asdf, an unrelated sentence): a weak, short or misspelt try is
    # still a try (testers' "sie hort auf dem kuche" was caught before, and sent them back to round 1).
    # A word fits if it's close to a word of the answer or of the given text ("Es war still" → "it was still").
    words = set(ref) | set(normalize(source).split())
    # Longer words only, when there are some: "the", "and", "is" fit any text.
    content = [w for w in given if len(w) >= 4] or given
    if not any(_fits(w, words) for w in content):
        return "that doesn't match the text at all."
    return ""
