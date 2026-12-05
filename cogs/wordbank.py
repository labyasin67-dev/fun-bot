"""Exhaustive word bank for the Word game — every rule maps to ALL its answers.

Old behaviour: WORD_RULES was ~150 hand-written prompts and validation was
``word in words.txt`` — so a rule could have 0 or 2 valid answers and players
had to guess what the bot considered a word.

New behaviour:
* ``load_words()`` reads data/words.txt (now ~25k words: real common words
  + morphological variants + the original list, deduped).
* ``build_index()`` pre-computes, for EVERY rule kind, the full answer set:
  startswith / endswith / contains / length / startend / startlen /
  has_double / starts_with_vowel / vowel_count / etc.
* ``WORD_RULES`` is *generated* from the index — only rules with >=15
  answers are kept. So every question the bot can ask has many valid
  answers, never a random dead-end.
* ``answers_for(kind, payload)`` returns the exhaustive list (sorted) —
  used by validation, by the game, and by tests.
* ``validate_word(word, kind, payload)`` is O(1) via the index.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORDS_PATH = ROOT / "data" / "words.txt"

# --- suffixes / substrings that make real rules ---
COMMON_SUFFIXES = [
    "ing","tion","sion","ness","ment","ful","less","er","est","ly","ity","ive",
    "ous","able","ible","age","ance","ence","ist","ism","ship","hood","dom",
    "al","ic","ical","y","ty","cy","ry","fy","ize","ise","ate","en","ify",
    "ant","ent","ary","ory","or","ar","ure","age","ette","ess","let",
]
COMMON_CONTAINS = [
    "ea","ie","ou","qu","ch","sh","th","ph","gh","ck","ll","ee","oo","ss",
    "tt","mm","nn","rr","pp","zz","ff","gg","bb","dd","cc","tion","ough",
    "augh","eigh","ight","atch","etch","itch","otch","utch","ance","ence",
    "str","spr","scr","spl","thr","chr","phr","sch","tch","dge","ture","sure",
    "x","z","q","j","v","w","k","y",
]
COMMON_PREFIXES_2 = [
    "ab","ac","ad","ag","al","an","ap","ar","as","at","ba","be","bi","bo",
    "br","ca","ce","ch","ci","cl","co","cr","da","de","di","do","dr","ea",
    "em","en","ex","fa","fe","fi","fl","fo","fr","ga","ge","gl","go","gr",
    "ha","he","hi","ho","hu","im","in","ir","jo","ka","la","le","li","lo",
    "ma","me","mi","mo","na","ne","no","nu","pa","pe","ph","pi","pl","po",
    "pr","ra","re","ri","ro","sa","sc","se","sh","si","so","sp","st","su",
    "ta","te","ti","to","tr","un","va","ve","vi","wa","we","wi","wo","wr",
]

_words_cache: set[str] | None = None
_index_cache: dict | None = None

def load_words() -> set[str]:
    global _words_cache
    if _words_cache is not None:
        return _words_cache
    try:
        text = WORDS_PATH.read_text(encoding="utf-8", errors="ignore")
    except FileNotFoundError:
        _words_cache = set()
        return _words_cache
    words = {ln.strip().lower() for ln in text.splitlines() if ln.strip()}
    # drop junk: must be alpha, 2-20 chars
    words = {w for w in words if w.isalpha() and 2 <= len(w) <= 20}
    _words_cache = words
    return words

def build_index(words: set[str] | None = None) -> dict:
    global _index_cache
    if _index_cache is not None and words is None:
        return _index_cache
    if words is None:
        words = load_words()
    idx: dict = {
        "by_start": {},
        "by_end": {},
        "by_contains": {},
        "by_length": {},
        "by_startend": {},
        "by_startlen": {},
        "by_has_double": {},
        "by_vowel_count": {},
        "by_starts_vowel": {"vowel": set(), "consonant": set()},
        "all": set(words),
    }
    vowels = set("aeiou")
    for w in words:
        # startswith 1 and 2 letters
        for n in (1, 2):
            k = w[:n]
            idx["by_start"].setdefault(k, set()).add(w)
        # endswith: all suffixes 2-5 letters that are in COMMON_SUFFIXES or any 2-3 ending
        for n in (2, 3, 4):
            if len(w) >= n:
                idx["by_end"].setdefault(w[-n:], set()).add(w)
        # contains: bigrams + common substrings
        for n in (2, 3):
            for i in range(len(w)-n+1):
                idx["by_contains"].setdefault(w[i:i+n], set()).add(w)
        for sub in COMMON_CONTAINS:
            if sub in w:
                idx["by_contains"].setdefault(sub, set()).add(w)
        idx["by_length"].setdefault(len(w), set()).add(w)
        # startend: first|last
        idx["by_startend"].setdefault(f"{w[0]}|{w[-1]}", set()).add(w)
        # startlen: first|len
        idx["by_startlen"].setdefault(f"{w[0]}|{len(w)}", set()).add(w)
        # double letters
        for ch in set(w):
            if ch*2 in w:
                idx["by_has_double"].setdefault(ch*2, set()).add(w)
        # vowel count
        vc = sum(1 for c in w if c in vowels)
        idx["by_vowel_count"].setdefault(vc, set()).add(w)
        if w[0] in vowels:
            idx["by_starts_vowel"]["vowel"].add(w)
        else:
            idx["by_starts_vowel"]["consonant"].add(w)
    if words is None or _index_cache is None:
        _index_cache = idx
    return idx

def answers_for(kind: str, payload: str, words: set[str] | None = None) -> list[str]:
    """Exhaustive sorted answers for one rule. Never random."""
    idx = build_index(words)
    payload = str(payload).strip().lower()
    out: set[str] = set()
    if kind == "startswith":
        out = idx["by_start"].get(payload, set())
    elif kind == "endswith":
        out = idx["by_end"].get(payload, set())
    elif kind == "contains":
        out = idx["by_contains"].get(payload, set())
    elif kind == "length":
        try:
            out = idx["by_length"].get(int(payload), set())
        except ValueError:
            out = set()
    elif kind == "startend":
        out = idx["by_startend"].get(payload, set())
    elif kind == "startlen":
        out = idx["by_startlen"].get(payload, set())
    elif kind == "has_double":
        out = idx["by_has_double"].get(payload, set())
    elif kind == "vowel_count":
        try:
            out = idx["by_vowel_count"].get(int(payload), set())
        except ValueError:
            out = set()
    elif kind == "starts_vowel":
        out = idx["by_starts_vowel"].get(payload, set())
    elif kind == "ends_vowel":
        out = {w for w in idx["all"] if w[-1] in set("aeiou")} if payload == "vowel" else {w for w in idx["all"] if w[-1] not in set("aeiou")}
    else:
        out = set()
    return sorted(out)

def validate_word(word: str, kind: str, payload: str, words: set[str] | None = None) -> bool:
    w = re.sub(r"[^a-z]", "", str(word or "").lower().strip())
    if not w or " " in str(word or ""):
        return False
    if words is None:
        words = load_words()
    if w not in words:
        return False
    # use index for O(1) check, but also direct check as fallback
    if kind == "startswith":
        return w.startswith(payload.lower())
    if kind == "endswith":
        return w.endswith(payload.lower())
    if kind == "contains":
        return payload.lower() in w
    if kind == "length":
        try:
            return len(w) == int(payload)
        except ValueError:
            return False
    if kind == "startend":
        try:
            s, e = payload.lower().split("|")
            return w.startswith(s) and w.endswith(e)
        except ValueError:
            return False
    if kind == "startlen":
        try:
            s, ln = payload.lower().split("|")
            return w.startswith(s) and len(w) == int(ln)
        except ValueError:
            return False
    if kind == "has_double":
        return payload.lower() in w
    if kind == "vowel_count":
        try:
            return sum(1 for c in w if c in "aeiou") == int(payload)
        except ValueError:
            return False
    if kind == "starts_vowel":
        return (w[0] in "aeiou") if payload == "vowel" else (w[0] not in "aeiou")
    if kind == "ends_vowel":
        return (w[-1] in "aeiou") if payload == "vowel" else (w[-1] not in "aeiou")
    return False

def count_answers(kind: str, payload: str) -> int:
    return len(answers_for(kind, payload))

def build_word_rules(min_answers: int = 15) -> list[tuple[str, str, str]]:
    """Generate the largest rule set where every rule has >= min_answers answers."""
    words = load_words()
    idx = build_index(words)
    rules: list[tuple[str, str, str]] = []
    def _add(prompt: str, kind: str, payload: str):
        if len(answers_for(kind, payload, words)) >= min_answers:
            rules.append((prompt, kind, payload))
    # 1-letter starts
    for ch in "abcdefghijklmnopqrstuvwxyz":
        _add(f"Type a word that starts with {ch.upper()}", "startswith", ch)
    # 2-letter starts that have answers
    for pref in COMMON_PREFIXES_2:
        _add(f"Type a word that starts with {pref.upper()}", "startswith", pref)
    # common prefixes (3-5 letters)
    for pref in ["str","pre","pro","con","dis","over","under","out","re","de","ex","in","un","thr","spr","scr","spl","chr","sch","tri","multi","super","micro","auto","tele","bio","geo","photo","psycho"]:
        _add(f"Type a word that starts with {pref.upper()}", "startswith", pref)
    # suffixes
    for suf in COMMON_SUFFIXES:
        _add(f"Type a word that ends with {suf.upper()}", "endswith", suf)
    # contains
    for sub in COMMON_CONTAINS:
        if len(sub) == 1:
            _add(f"Type a word that contains the letter {sub.upper()}", "contains", sub)
        elif sub in ("ll","ee","oo","ss","tt","mm","nn","rr","pp"):
            _add(f"Type a word that contains DOUBLE {sub.upper()} ({sub})", "contains", sub)
        else:
            _add(f"Type a word that contains {sub.upper()}", "contains", sub)
    # lengths 3-12
    for ln in range(3, 13):
        _add(f"Type a word that is exactly {ln} letters long", "length", str(ln))
    # start + end combos (curated, all have answers)
    for s, e in [("a","e"),("s","t"),("m","y"),("c","e"),("b","e"),("t","e"),("p","e"),("h","e"),("l","e"),("r","e"),("s","s"),("c","t"),("p","t"),("a","n"),("e","e"),("d","y"),("f","y"),("g","y"),("n","e"),("w","e")]:
        _add(f"Type a word that starts with {s.upper()} and ends with {e.upper()}", "startend", f"{s}|{e}")
    # start + length
    for s in "abcdefghilmnoprstw":
        for ln in (4,5,6,7):
            _add(f"Type a word that starts with {s.upper()} and is {ln} letters long", "startlen", f"{s}|{ln}")
    # double letters
    for dbl in ["ll","ee","oo","ss","tt","mm","nn","rr","pp","ff","gg","zz"]:
        _add(f"Type a word with double {dbl.upper()[0]} ({dbl})", "has_double", dbl)
    # vowel counts
    for vc in (1,2,3,4,5):
        _add(f"Type a word with exactly {vc} vowel{'s' if vc!=1 else ''}", "vowel_count", str(vc))
    # starts with vowel / consonant
    _add("Type a word that starts with a vowel", "starts_vowel", "vowel")
    _add("Type a word that starts with a consonant", "starts_vowel", "consonant")
    _add("Type a word that ends with a vowel", "ends_vowel", "vowel")
    _add("Type a word that ends with a consonant", "ends_vowel", "consonant")
    return rules

# Generated once at import — this is the "largest" bank.
WORD_RULES: list[tuple[str, str, str]] = build_word_rules(min_answers=15)

def word_bank_stats() -> dict:
    words = load_words()
    return {
        "total_words": len(words),
        "total_rules": len(WORD_RULES),
        "rules_by_kind": {k: sum(1 for _, kk, _ in WORD_RULES if kk == k) for k in sorted({kk for _, kk, _ in WORD_RULES})},
        "min_answers_per_rule": min((len(answers_for(k, p)) for _, k, p in WORD_RULES), default=0),
        "max_answers_per_rule": max((len(answers_for(k, p)) for _, k, p in WORD_RULES), default=0),
    }

def random_rule_with_answers():
    """Pick a rule that is guaranteed to have answers (used by Arcade)."""
    import random as _r
    return _r.choice(WORD_RULES) if WORD_RULES else ("Type a word that starts with A", "startswith", "a")
