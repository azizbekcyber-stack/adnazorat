"""Text normalization for Uzbek (Latin and Cyrillic), Russian and mixed ads.

Two different transliterations are used on purpose:

* ``to_latin()`` produces human-readable Uzbek Latin text (UzTransliterator, MIT). It knows Uzbek
  exception words ("сентябрь" -> "sentabr") but mangles Russian, so Russian text is left as is.
* ``fold()`` produces a *matching key*: lower-case, no apostrophes, every Cyrillic letter mapped to
  Latin with a simple character table, look-alike Cyrillic letters inside Latin words ("1хbet")
  mapped to their Latin twins. Every character of the key remembers which character of the
  original text produced it, so a match in the key can be highlighted in the original text.
  Rule lexicons (knowledge/rules.yaml) are folded with the same function, so "даволайди" in the
  ad matches "davolaydi" in the lexicon, and "казино" matches "kazino".
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

# --------------------------------------------------------------------------------------------
# Apostrophes
# --------------------------------------------------------------------------------------------

# ' ` ´ ‘ ’ ʻ ʼ ʹ ʽ ′ ‛ ˈ  (o'/g' and the "tutuq belgisi" are typed with all of these)
APOSTROPHES = "'`´‘’ʻʼʹʽ′‛ˈ"
CANON_APOSTROPHE = "'"
_APOS_TABLE = str.maketrans({c: CANON_APOSTROPHE for c in APOSTROPHES})
_APOS_SET = frozenset(APOSTROPHES)

# Invisible characters that are sometimes used to break keyword filters ("ка​зино").
_INVISIBLE = frozenset("​‌‍⁠﻿­")


def unify_apostrophes(text: str, target: str = CANON_APOSTROPHE) -> str:
    """Replace every apostrophe variant (oʻ, o', o`, o‘, o’ ...) with one form."""
    out = text.translate(_APOS_TABLE)
    if target != CANON_APOSTROPHE:
        out = out.replace(CANON_APOSTROPHE, target)
    return out


# New Uzbek Latin alphabet (2026 reform, used by Anorbank, Kun.uz, PDP...): ş ç ö ğ.
NEW_LATIN = {"ş": "sh", "ç": "ch", "ö": "o'", "ğ": "g'", "Ş": "Sh", "Ç": "Ch", "Ö": "O'", "Ğ": "G'"}
_NEW_LATIN_RE = re.compile("[" + "".join(NEW_LATIN) + "]")
_NEW_LATIN_KEY = {"ş": "sh", "ç": "ch", "ö": "o", "ğ": "g"}  # in the key apostrophes are dropped


def new_to_old_latin(text: str) -> str:
    """"Maşina, uçun, böyiça, ğolib" -> "Mashina, uchun, bo'yicha, g'olib"."""
    def repl(m: re.Match) -> str:
        s = NEW_LATIN[m.group()]
        # all-caps word: "ŞAHAR" -> "SHAHAR"
        nxt = text[m.end(): m.end() + 1]
        return s.upper() if m.group().isupper() and nxt.isupper() else s

    return _NEW_LATIN_RE.sub(repl, text)


# --------------------------------------------------------------------------------------------
# Script helpers
# --------------------------------------------------------------------------------------------

def is_cyrillic(ch: str) -> bool:
    return "Ѐ" <= ch <= "ԯ"


def is_latin(ch: str) -> bool:
    if "a" <= ch <= "z" or "A" <= ch <= "Z":
        return True
    if ord(ch) < 0xC0 or not ch.isalpha():
        return False
    return unicodedata.name(ch, "").startswith("LATIN")


# --------------------------------------------------------------------------------------------
# Human-readable Cyrillic -> Latin (UzTransliterator)
# --------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _uz_transliterator():
    from UzTransliterator import UzTransliterator  # MIT, imported lazily (startup time)

    return UzTransliterator()


_LONE_V = re.compile(r"(?<!\w)([вВ])(?!\w)")
_DIGRAPH_CAPS = re.compile(r"(?<=[A-Z])(Ch|Sh|Yo|Yu|Ya|Ye|Ts)|(Ch|Sh|Yo|Yu|Ya|Ye|Ts)(?=[A-Z])")


def to_latin(text: str, lang: str | None = None) -> str:
    """Uzbek Cyrillic and new (2026) Latin -> standard Uzbek Latin for display.

    Russian text is returned unchanged. Apostrophes in the result are unified to ``'``.
    """
    text = new_to_old_latin(text)
    if not any(is_cyrillic(c) for c in text):
        return unify_apostrophes(text)
    lang = lang or detect_language(text)
    if lang == "ru":
        return unify_apostrophes(text)
    # UzTransliterator drops the lone Russian preposition "в"; keep it.
    protected = _LONE_V.sub(lambda m: "V" if m.group(1) == "В" else "v", text)
    out = _uz_transliterator().transliterate(protected, from_="cyr", to="lat")
    out = _DIGRAPH_CAPS.sub(lambda m: (m.group(1) or m.group(2)).upper(), out)  # "ChEGIRMA" -> "CHEGIRMA"
    return unify_apostrophes(out)


# --------------------------------------------------------------------------------------------
# Matching key ("fold")
# --------------------------------------------------------------------------------------------

# Uzbek + Russian Cyrillic -> Latin, in the spirit of the official Uzbek Latin orthography.
# Apostrophes are dropped from the key, so ў -> "o" and ғ -> "g" (the same as o'/g' after folding).
_CYR2LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ё": "yo", "ж": "j", "з": "z", "и": "i",
    "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s",
    "т": "t", "у": "u", "ф": "f", "х": "x", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i",
    "ь": "", "э": "e", "ю": "yu", "я": "ya", "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
    # neighbours (Kazakh, Ukrainian, ...) so that nothing stays Cyrillic in the key
    "і": "i", "ї": "yi", "є": "ye", "ґ": "g", "ң": "ng", "ө": "o", "ү": "u", "ұ": "u",
    "ә": "a", "һ": "h", "җ": "j",
}
_CYR_VOWELS = frozenset("аеёиоуўэюяыіє")

# Cyrillic letters that look like Latin ones. Used only inside words that mix both scripts
# ("1хbet", "mеlbet"), where the writer most likely tried to hide a Latin word.
_HOMOGLYPH = {
    "А": "a", "В": "b", "Е": "e", "К": "k", "М": "m", "Н": "h", "О": "o", "Р": "p", "С": "c",
    "Т": "t", "Х": "x", "У": "y", "І": "i", "Ј": "j", "Ѕ": "s",
    "а": "a", "е": "e", "ё": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "к": "k",
    "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "м": "m", "т": "t",
}


# characters dropped by fold() inside words (soft/hard signs, invisible chars)
_SILENT_TAIL = frozenset("ьЬъЪ") | _INVISIBLE


@dataclass(frozen=True)
class Folded:
    """Matching key + map back to the original text."""

    original: str
    key: str
    offsets: tuple[int, ...]  # offsets[i] = index in `original` of the char that produced key[i]
    mixed_words: tuple[tuple[int, int], ...]  # original spans of words mixing Latin and Cyrillic

    def to_original(self, start: int, end: int) -> tuple[int, int]:
        """Map a key span [start, end) to a span of the original text."""
        if end <= start:
            pos = self.offsets[start] if start < len(self.offsets) else len(self.original)
            return pos, pos
        a, b = self.offsets[start], self.offsets[end - 1] + 1
        # include characters that produced no key output at the end of the word ("день": ь, "yo'q": ')
        if end == len(self.offsets) or self.offsets[end] > b:
            while b < len(self.original) and self.original[b] in _SILENT_TAIL:
                b += 1
        return a, b


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch in _APOS_SET or ch in _INVISIBLE or unicodedata.category(ch).startswith("M")


def _fold_char(ch: str) -> str:
    """NFKC + casefold for one non-Cyrillic character ("№" -> "no", "Ｂ" -> "b", "ş" -> "sh")."""
    if ch.isascii():
        return ch.lower()
    out = unicodedata.normalize("NFKC", ch).casefold()
    return "".join(_NEW_LATIN_KEY.get(c, c) for c in out)


def fold(text: str) -> Folded:
    """Build the matching key of `text` (see module docstring)."""
    key: list[str] = []
    offs: list[int] = []
    mixed: list[tuple[int, int]] = []

    def emit(s: str, idx: int) -> None:
        for c in s:
            key.append(c)
            offs.append(idx)

    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch.isspace():
            j = i
            while j < n and text[j].isspace():
                j += 1
            if key and key[-1] != " ":
                emit(" ", i)
            i = j
            continue
        if not _is_word_char(ch):
            emit(_fold_char(ch), i)
            i += 1
            continue

        # a word: run of letters, digits, apostrophes, invisible chars and combining marks
        j = i
        while j < n and _is_word_char(text[j]):
            j += 1
        word = text[i:j]
        has_cyr = any(is_cyrillic(c) for c in word)
        has_lat = any(is_latin(c) for c in word)
        if has_cyr and has_lat:
            mixed.append((i, j))
        prev: str | None = None  # previous Cyrillic letter (lower case) inside the word
        for k, c in enumerate(word, start=i):
            if c in _APOS_SET or c in _INVISIBLE:
                continue
            if is_cyrillic(c):
                lc = c.lower()
                if has_lat:
                    out = _HOMOGLYPH.get(c) or _HOMOGLYPH.get(lc) or _CYR2LAT.get(lc, lc)
                elif lc == "е":
                    out = "ye" if prev is None or prev in _CYR_VOWELS or prev in "ъь" else "e"
                elif lc == "ц":
                    out = "ts" if prev is not None and prev in _CYR_VOWELS else "s"
                else:
                    out = _CYR2LAT.get(lc, lc)
                prev = lc
                emit(out, k)
            else:
                prev = None if c.isalpha() else prev
                emit(_fold_char(c), k)
        i = j

    while key and key[-1] == " ":
        key.pop()
        offs.pop()
    return Folded(text, "".join(key), tuple(offs), tuple(mixed))


@lru_cache(maxsize=8192)
def fold_key(text: str) -> str:
    """Only the key of `fold()` (used for lexicon entries)."""
    return fold(text).key


# --------------------------------------------------------------------------------------------
# Language detection (uz_latn, uz_cyrl, ru, en, aralash, nomalum)
# --------------------------------------------------------------------------------------------

_UZ_CYR_LETTERS = frozenset("ўқғҳ")
_RU_LETTERS = frozenset("ыщ")

_UZ_CYR_WORDS = frozenset(
    "ва учун билан бу шу ҳам эмас бор йўқ энг ҳар бир сиз биз сизга бизда барча янги нарх нархи "
    "арзон чегирма сотилади мурожаат манзил буюртма етказиб бепул фақат бугун ҳозир келинг олинг "
    "керак мумкин та сўм минг уй хонали сотувда жуда яхши катта кичик".split()
)
_RU_WORDS = frozenset(
    "и в на с со по для не это что от до за при у к из или все мы вы вас вам наш наши ваш ваша "
    "только как так есть без бесплатно скидка скидки цена цены доставка звоните пишите акция "
    "лучший самый очень уже еще ещё также если когда чтобы сегодня теперь можно нужно продается "
    "продаётся новый новая новые продам срочно".split()
)
_UZ_LAT_WORDS = frozenset(
    "va uchun bilan bu shu ham emas bor yo'q eng har bir siz biz sizga bizda barcha yangi narx "
    "narxi arzon chegirma sotiladi murojaat manzil buyurtma yetkazib bepul faqat bugun hozir "
    "keling oling kerak mumkin ta so'm ming uy xonali sotuvda juda yaxshi katta kichik".split()
)
_EN_WORDS = frozenset(
    "the and for with you your our new sale free best shop now only today off get buy order "
    "delivery price more all is are of to in on at by this that".split()
)
_UZ_SUFFIXES = ("lar", "larni", "larga", "larda", "lardan", "ning", "dan", "ga", "da", "ni", "miz",
                "imiz", "siz", "ingiz", "gan", "moqda", "yapti", "adi", "ydi", "lik", "chi")
_UZ_CYR_SUFFIXES = ("лар", "ларни", "ларга", "ларда", "лардан", "нинг", "дан", "га", "да", "ни",
                    "миз", "имиз", "сиз", "ингиз", "ган", "моқда", "япти", "ади", "йди", "лик", "чи")
_RU_SUFFIXES = ("ый", "ая", "ое", "ые", "ого", "ому", "ыми", "ться", "тся", "ешь", "ете", "ите",
                "ция", "ции", "ость", "ами", "ями", "ах", "ях", "ов", "ей")
_WORD_RE = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)*")
# Uzbek uses ъ as the glottal stop after a vowel ("эълон", "маъно"); Russian only before е/ё/ю/я.
_UZ_HARD_SIGN = re.compile(r"[аеёиоуўэюя]ъ(?![еёюя])")

LANGS = ("uz_latn", "uz_latn_2026", "uz_cyrl", "ru", "en", "aralash", "nomalum")


def language_scores(text: str) -> dict[str, float]:
    """Evidence counts per language (used by detect_language and by EDA scripts)."""
    scores = {"uz_latn": 0.0, "uz_cyrl": 0.0, "ru": 0.0, "en": 0.0}
    for w in _WORD_RE.findall(unify_apostrophes(new_to_old_latin(text)).lower()):
        if any(is_cyrillic(c) for c in w):
            if any(c in _UZ_CYR_LETTERS for c in w) or _UZ_HARD_SIGN.search(w):
                scores["uz_cyrl"] += 2
            elif w in _UZ_CYR_WORDS:
                scores["uz_cyrl"] += 1
            elif w in _RU_WORDS or any(c in _RU_LETTERS for c in w):
                scores["ru"] += 1
            elif len(w) >= 4 and w.endswith(_UZ_CYR_SUFFIXES):
                scores["uz_cyrl"] += 0.5
            elif len(w) >= 4 and w.endswith(_RU_SUFFIXES):
                scores["ru"] += 0.5
        elif any(is_latin(c) for c in w):
            if ("o'" in w or "g'" in w) or w in _UZ_LAT_WORDS:
                scores["uz_latn"] += 1
            elif w in _EN_WORDS:
                scores["en"] += 1
            elif len(w) >= 4 and w.endswith(_UZ_SUFFIXES):
                scores["uz_latn"] += 0.5
    return scores


def detect_language(text: str) -> str:
    """Return one of LANGS. "aralash" = two languages/scripts with real weight.

    "uz_latn_2026" = Uzbek Latin written with the new letters ş ç ö ğ.
    """
    scores = language_scores(text)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (top, s1), (_, s2) = ranked[0], ranked[1]
    if s1 == 0:
        cyr = sum(1 for c in text if is_cyrillic(c))
        lat = sum(1 for c in text if is_latin(c))
        if cyr == 0 and lat == 0:
            return "nomalum"
        if cyr > lat:
            return "uz_cyrl" if any(c.lower() in _UZ_CYR_LETTERS for c in text) else "ru"
        top = "uz_latn"
    elif s2 >= max(2.0, 0.3 * s1):
        return "aralash"
    if top == "uz_latn" and len(_NEW_LATIN_RE.findall(text)) >= 2:
        return "uz_latn_2026"
    return top


def mixed_script_words(text: str) -> list[str]:
    """Words that mix Latin and Cyrillic letters ("1хbet") - a typical filter-evasion trick."""
    f = fold(text)
    return [text[a:b] for a, b in f.mixed_words]
