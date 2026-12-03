"""The account owner = the person shown: R-SHAXS-ROZILIK (a person's name or image used without consent, 16-m.)
does not apply when the person is the account owner (a blogger on her own page: "men Asal Shodiyeva").

The owner is matched by the account's names (username, display name) with a phonetic key that survives
transliteration: Cyrillic -> Latin (app/normalize.fold_key), apostrophes dropped, "iy"/"yi" -> "i", "ye" -> "e",
"kh" -> "x", doubled letters collapsed, digits and ".uz"/"_official" tails removed. So "asalshodieva" ~
"Asal Shodiyeva" ~ "Асал Шодиева". A key shorter than 5 letters never matches (too generic: "asal").
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

PERSON_RULE = "R-SHAXS-ROZILIK"
OWNER_NOTE = "N-AKKAUNT-EGASI"
MIN_KEY = 5
MIN_PART = 7  # a surname alone ("Shodiyeva") matches the owner key's start or end only when this long
RATIO = 0.88  # one letter off in a 12-letter name

_TAIL = re.compile(r"(?:official|rasmiy|blog|blogger|uz|ru|tv)+$")
_SUBS = (("kh", "x"), ("iy", "i"), ("yi", "i"), ("ye", "e"), ("yo", "o"), ("yu", "u"), ("ts", "s"), ("w", "v"),
         ("q", "k"), ("x", "h"), ("dj", "j"))


def phon_key(text: str | None, strip_tail: bool = False) -> str:
    from .normalize import fold_key

    t = fold_key((text or "").lstrip("@"))
    t = re.sub(r"[^a-z]+", "", t)  # spaces, digits, "_", "." and apostrophes
    if strip_tail:
        t = _TAIL.sub("", t) or t
    for a, b in _SUBS:
        t = t.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", t)


def _owner_keys(owner: list[str]) -> set[str]:
    keys = set()
    for name in owner:
        for k in (phon_key(name), phon_key(name, True)):
            if len(k) >= MIN_KEY:
                keys.add(k)
    return keys


def _close(k: str, ok: str) -> bool:
    if k == ok:
        return True
    if len(k) >= MIN_PART and (ok.startswith(k) or ok.endswith(k)):
        return True
    return len(k) >= MIN_KEY and SequenceMatcher(None, k, ok).ratio() >= RATIO


def names_owner(text: str | None, owner: list[str]) -> str | None:
    """The owner's name found in the text (1-3 consecutive words, phonetic match) -> that name, else None."""
    keys = _owner_keys([x for x in owner if x])
    words = re.findall(r"[^\W\d_][\w'ʻʼ’`-]*", text or "")
    if not keys or not words:
        return None
    for n in (2, 3, 1):  # a first+last name first, so the hit is the name itself
        for i in range(len(words) - n + 1):
            k = phon_key(" ".join(words[i:i + n]))
            if len(k) >= MIN_KEY and any(_close(k, ok) for ok in keys):
                return " ".join(words[i:i + n])
    return None


def person_is_owner(quotes: list[str], explanation: str | None, owner: list[str]) -> str | None:
    """A R-SHAXS-ROZILIK finding is about the owner: its quotes name the owner (when there are quotes, they decide;
    a quote naming somebody else keeps the finding), else its explanation (an image finding has no quote)."""
    quotes = [q for q in quotes if q and q.strip()]
    if quotes:
        for q in quotes:
            hit = names_owner(q, owner)
            if hit:
                return hit
        return None
    return names_owner(explanation, owner)


def finding_is_owner(f: dict, owner: list[str]) -> str | None:
    """Report-level finding dict (app/api reports)."""
    if f.get("qoida_id") != PERSON_RULE:
        return None
    return person_is_owner([p.get("matn") or "" for p in f.get("parchalar") or []], f.get("izoh"), owner)


def drop_owner_person(engine, res, owner: list[str]) -> str | None:
    """Engine result: removes R-SHAXS-ROZILIK findings about the account owner, recomputes the level.
    -> a note for the report, or None."""
    from .rules import _rank

    hits = []
    kept = []
    for f in res.findings:
        hit = person_is_owner([s.text for s in f.spans], f.explanation, owner) if f.rule_id == PERSON_RULE else None
        (hits if hit else kept).append(hit or f)
    if not hits:
        return None
    res.findings = kept
    res.level = max((f.level for f in kept), key=_rank, default="YASHIL")
    res.sanction = engine._overall_sanction(kept, res.level)
    note = (f"{PERSON_RULE} qo'llanmadi: tasvirlangan shaxs («{hits[0]}») akkaunt egasining o'zi "
            "(o'z sahifasida o'z nomi va tasviri, rozilik talab qilinmaydi).")
    from .rules import Note

    res.notes.append(Note(id=OWNER_NOTE, title="Akkaunt egasi", text=note))
    return note
