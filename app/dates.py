"""Promotion end dates in ad text (R-AKSIYA-MUDDAT, docs/03; leader decision).

"Aksiya 30.11.2026 gacha", "30-noyabrgacha", "до 30 ноября", "1–30 noyabr", "с 1 по 30 ноября" -> the date
the promotion ends. The rule compares it with the date the ad was seen: photo date (EXIF DateTimeOriginal),
Telegram post date, otherwise the check date. If the promotion ended before that date, the ad is still being
distributed after its offer expired (5-m.: misleading as to the time of distribution) -> SARIQ + question.

Works on the folded key (app/normalize.fold: Cyrillic -> Latin, lower case), so Uzbek Latin, Uzbek Cyrillic
and Russian month names share one pattern. Offsets are key offsets; map them with Folded.to_original().
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import regex

_MONTHS = [
    ("yanvar", 1), ("fevral", 2), ("mart", 3), ("aprel", 4), ("may", 5), ("iyun", 6), ("iyul", 7),
    ("avgust", 8), ("sentyabr", 9), ("sentabr", 9), ("oktyabr", 10), ("oktabr", 10), ("noyabr", 11),
    ("dekabr", 12),
]
_MONTH_NUM = dict(_MONTHS)
# month name + Uzbek case suffix or Russian genitive: noyabrgacha, noyabrda, noyabrya, marta, maya
_MONTH_RE = r"(?P<mon>" + "|".join(sorted({m for m, _ in _MONTHS}, key=len, reverse=True)) + r")(?P<suf>[a-z]*)"
_YEAR_RE = r"(?:\s*(?P<year>20\d{2})(?:\s*-?\s*(?:yil|y|goda|god|g)\w*\.?)?)?"

# 30.11.2026 | 30/11/26 | 30-11-2026 | 15.01 (no year)
_NUMERIC = regex.compile(
    r"(?<![\d.,/])(?P<d>[0-3]?\d)(?P<sep>[./-])(?P<m>[01]?\d)(?:(?P=sep)(?P<y>(?:20)?\d{2}))?(?!\d|[.,]\d)"
)
# 30-noyabr | 30 noyabr 2026 yil | 30 noyabrgacha | 30 ноября 2026 г.
_TEXTUAL = regex.compile(r"(?<!\d)(?P<d>[0-3]?\d)(?:\s*-\s*|\s+)" + _MONTH_RE + r"\b" + _YEAR_RE)
# 1–30 noyabr | 1-30-noyabrgacha: the second day is the end
_DAY_RANGE = regex.compile(
    r"(?<!\d)(?P<d1>[0-3]?\d)\s*(?:-|–|—)\s*(?P<d>[0-3]?\d)(?:\s*-\s*|\s+)" + _MONTH_RE + r"\b" + _YEAR_RE
)

_GACHA_AFTER = regex.compile(r"^(?:\s*(?:yil|y)\w*)?\s*-?\s*(?:gacha|ga\s+qadar|qadar|kuni\s+(?:soat\s+[\d:]+\s*)?gacha)\b")
_END_BEFORE = regex.compile(r"(?:\b(?:do|po|by|until|till)|\bmuddati\s*:?|\bamal\s+qiladi\s*:?)\s*$")
_ENDS_AFTER = regex.compile(r"^(?:da|de)?\s*(?:tugaydi|tugaydi\w*|yakunlanadi|yakun\w*|zakanchivayet\w*|zavershayet\w*)")
_RANGE_SEP = regex.compile(r"^\s*(?:-|–|—|dan\s+|dan\s*-\s*)\s*$")

PROMO_RE = regex.compile(
    r"\b(?:aksiya\w*|aktsi\w*|chegirma\w*|skidk\w*|taklif\w*|predlozheni\w*|bonus\w*|sovga\w*|podar\w*|"
    r"konkurs\w*|rozigrish\w*|keshbek\w*|cashback|promokod\w*|rasprodaj\w*|sale|offer\w*|promo\w*|"
    r"yutib\s+ol\w*|bepul\w*|besplat\w*|maxsus\s+narx\w*|arzon\w*)"
)


@dataclass
class DateMention:
    start: int  # key offsets
    end: int
    date: dt.date
    kind: str  # gacha | do | range | tugaydi
    has_year: bool


def _year(y: str | None, d: int, m: int, ref: dt.date) -> tuple[int, bool]:
    if y:
        yy = int(y)
        return (2000 + yy if yy < 100 else yy), True
    # no year: the year that puts the date closest to the reference date ("31 yanvar" seen in December
    # is next January; "30 noyabr" seen on 1 December is this year)
    best = None
    for cand in (ref.year - 1, ref.year, ref.year + 1):
        try:
            delta = abs((dt.date(cand, m, d) - ref).days)
        except ValueError:
            continue
        if best is None or delta < best[1]:
            best = (cand, delta)
    return (best[0] if best else ref.year), False


def _make(d: str, m: int, y: str | None, ref: dt.date) -> tuple[dt.date, bool] | None:
    try:
        day = int(d)
        year, has_year = _year(y, day, m, ref)
        return dt.date(year, m, day), has_year
    except ValueError:
        return None


def _candidates(key: str, ref: dt.date):
    """All date expressions: (start, end, date, has_year, ends_with_gacha_suffix, range_start)."""
    out = []
    taken: list[tuple[int, int]] = []
    for m in _DAY_RANGE.finditer(key):
        made = _make(m["d"], _MONTH_NUM[m["mon"]], m["year"], ref)
        if made:
            out.append((m.start(), m.end(), made[0], made[1], m["suf"].startswith("gacha"), True))
            taken.append(m.span())
    for m in _TEXTUAL.finditer(key):
        if any(a <= m.start() < b for a, b in taken):
            continue
        made = _make(m["d"], _MONTH_NUM[m["mon"]], m["year"], ref)
        if made:
            out.append((m.start(), m.end(), made[0], made[1], m["suf"].startswith("gacha"), False))
    for m in _NUMERIC.finditer(key):
        mon = int(m["m"])
        if not 1 <= mon <= 12 or (m["y"] is None and m["sep"] == "-"):
            continue  # "30-11" without a year is more often a phone fragment or a range
        made = _make(m["d"], mon, m["y"], ref)
        if made:
            out.append((m.start(), m.end(), made[0], made[1], False, False))
    out.sort()
    return out


def promo_end_dates(key: str, ref: dt.date) -> list[DateMention]:
    """Dates that close a period: "... gacha", "до ...", "по ...", "... da tugaydi", the end of a range."""
    found: list[DateMention] = []
    cands = _candidates(key, ref)
    for i, (s, e, date, has_year, gacha_suffix, day_range) in enumerate(cands):
        after = key[e:e + 40]
        before = key[max(0, s - 25):s]
        kind = None
        if gacha_suffix or _GACHA_AFTER.match(after):
            kind = "gacha"
        elif _END_BEFORE.search(before):
            kind = "do"
        elif _ENDS_AFTER.match(after):
            kind = "tugaydi"
        elif day_range:
            kind = "range"
        elif i > 0:
            ps, pe = cands[i - 1][0], cands[i - 1][1]
            if _RANGE_SEP.match(key[pe:s]) and cands[i - 1][2] <= date:
                kind = "range"  # 01.11.2026 – 30.11.2026, 1-noyabrdan - 30-noyabr
        if kind is None:
            continue
        if abs((date - ref).days) > 2 * 366:
            continue  # misread (phone or price fragment)
        found.append(DateMention(s, e, date, kind, has_year))
    return found


def expired_promotions(key: str, ref: dt.date) -> list[DateMention]:
    """Promotion end dates strictly before the reference date (the ad was seen after the offer ended)."""
    if not PROMO_RE.search(key):
        return []
    return [m for m in promo_end_dates(key, ref) if m.date < ref]


def exif_date(image: Any) -> dt.date | None:
    """Photo date from EXIF (DateTimeOriginal, else DateTime). None for screenshots without EXIF."""
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow comes with the OCR stack
        return None
    try:
        if isinstance(image, (str, Path)):
            with Image.open(image) as im:
                exif = im.getexif()
        elif hasattr(image, "getexif"):
            exif = image.getexif()
        else:
            return None
        raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal, DateTime
        if not raw:
            return None
        return dt.datetime.strptime(str(raw).strip()[:10], "%Y:%m:%d").date()
    except Exception:  # noqa: BLE001 - missing or broken EXIF is normal
        return None


def parse_date(value: Any) -> dt.date | None:
    """ISO date or datetime string (Telegram `sana`, golden CSV `sana`) -> date."""
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None
