"""Rule engine: knowledge/rules.yaml -> findings with verbatim law citations.

Pipeline for one text:
  1. fold() the text (lower case, no apostrophes, Cyrillic -> Latin, homoglyphs) with an offset map.
  2. One Aho-Corasick pass finds every lexicon entry (stems / words) of every signal group;
     regexes and fuzzy matching (rapidfuzz, leet-speak) add more hits.
  3. Group filters (requires_context, exclude_context, exclude_token, exclude_text) drop hits.
  4. Product categories are scored from category lexicons and from some rules (R-QIMOR -> qimor).
  5. Rules are evaluated: category gates, signal findings, missing mandatory warnings, language
     and source-type rules, suppression of overlapping weaker findings.
  6. Overall level (QIZIL > SARIQ > YASHIL) and an indicative sanction (47-m., BHM) are computed.

Citations come only from data/law/*.json (app/law.py). The engine never invents article text.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import ahocorasick
import regex
import yaml
from rapidfuzz import fuzz, process

from .dates import expired_promotions, parse_date
from .law import Citation, Law, load_law, ROOT
from .normalize import Folded, detect_language, fold, fold_key

DEFAULT_RULES_PATH = ROOT / "knowledge" / "rules.yaml"
LEVELS = ("YASHIL", "SARIQ", "QIZIL")
LEVEL_RANK = {lvl: i for i, lvl in enumerate(LEVELS)}
CONTEXT_WINDOW = 60
NEAR_WINDOW = 80
FUZZY_CUTOFF = 83.0
FUZZY_MIN_LEN = 5
LEET = str.maketrans({"@": "a", "4": "a", "0": "o", "3": "e", "1": "i", "$": "s", "5": "s", "7": "t", "6": "b"})
_TOKEN_RE = regex.compile(r"[a-z0-9@$]+")
_LEET_TOKEN_RE = regex.compile(r"[a-z0-9@$]*[a-z][a-z0-9@$]*")
_NOISE_RE = regex.compile(r"@[\w.]+|https?://\S+|\bt\.me/\S+|\bwww\.\S+|[\w.\-]+@[\w\-]+\.\w+")
_DECOR = r"[*_·•|~^.\-+]"
# separator between letters inside a word ("ka*zino", "ka-zi-no", "k.a.z.i.n.o")
_DECOR_IN_WORD = regex.compile(rf"(?<=[a-z]){_DECOR}(?=[a-z0-9])|(?<=[a-z0-9]){_DECOR}(?=[a-z])")
# spaced single characters ("к а з и н о" -> "k a z i n o", "1 x b e t")
_SPACED = regex.compile(rf"(?<![a-z0-9])(?:[a-z0-9](?: |{_DECOR})){{3,}}[a-z0-9](?![a-z0-9])")


def _leet_view(key: str) -> str:
    """Same length as `key`: digits/symbols inside words replaced by the letters they imitate."""
    chars = list(key)
    for m in _LEET_TOKEN_RE.finditer(key):
        tok = m.group()
        if sum(c.isalpha() for c in tok) >= 2:
            chars[m.start():m.end()] = tok.translate(LEET)
    return "".join(chars)


def _despaced_view(key: str) -> tuple[str, list[int]] | None:
    """Key without decorative separators between letters. Returns (view, view->key index map)."""
    drop = {m.start() for m in _DECOR_IN_WORD.finditer(key)}
    for m in _SPACED.finditer(key):
        drop.update(i for i in range(m.start(), m.end()) if not key[i].isalnum())
    if not drop:
        return None
    keep = [i for i in range(len(key)) if i not in drop]
    return "".join(key[i] for i in keep), keep


class RulesError(ValueError):
    pass


# --------------------------------------------------------------------------------------------
# Result types
# --------------------------------------------------------------------------------------------

@dataclass
class Span:
    start: int
    end: int
    text: str

    def to_dict(self) -> dict:
        return {"start": self.start, "end": self.end, "matn": self.text}


@dataclass
class Sanction:
    codes: list[str]
    bhm_min: int
    bhm_max: int
    som_min: int
    som_max: int
    citations: list[Citation]
    note: str | None = None  # e.g. "taqiqlangan mahsulot bandi bo'yicha 100 BHM talqini ham bor"

    def to_dict(self) -> dict:
        return {
            "kodlar": self.codes,
            "bhm": [self.bhm_min, self.bhm_max],
            "som": [self.som_min, self.som_max],
            "iqtiboslar": [c.to_dict() for c in self.citations],
            "izoh": self.note,
        }


@dataclass
class Finding:
    rule_id: str
    title: str
    articles: list[int]
    level: str
    citations: list[Citation]
    spans: list[Span]
    signal: str
    kind: str  # match | missing | language
    match_types: list[str]
    confidence: float
    explanation: str
    recommendation: str
    sanction: Sanction | None
    missing: list[str] = field(default_factory=list)
    evidence: list[Span] = field(default_factory=list)
    question: str | None = None  # what the inspector should ask / check (dalil so'rovi)
    precedents: list[dict] = field(default_factory=list)  # similar committee cases (docs/09)

    def to_dict(self) -> dict:
        return {
            "qoida_id": self.rule_id,
            "nomi": self.title,
            "moddalar": self.articles,
            "daraja": self.level,
            "iqtiboslar": [c.to_dict() for c in self.citations],
            "parchalar": [s.to_dict() for s in self.spans],
            "signal": self.signal,
            "tur": self.kind,
            "moslik": self.match_types,
            "ishonch": round(self.confidence, 3),
            "izoh": self.explanation,
            "tavsiya": self.recommendation,
            "savol": self.question,
            "sanksiya": self.sanction.to_dict() if self.sanction else None,
            "yetishmaydi": self.missing,
            "dalil": [s.to_dict() for s in self.evidence],
            "oxshash_qarorlar": self.precedents,
        }


@dataclass
class Note:
    id: str
    title: str
    text: str
    citations: list[Citation] = field(default_factory=list)
    spans: list[Span] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "nomi": self.title,
            "matn": self.text,
            "iqtiboslar": [c.to_dict() for c in self.citations],
            "parchalar": [s.to_dict() for s in self.spans],
        }


@dataclass
class AnalysisResult:
    text: str
    language: str
    category_scores: dict[str, float]
    categories: list[str]
    primary_category: str
    findings: list[Finding]
    level: str
    sanction: Sanction | None
    notes: list[Note]
    obfuscated_words: list[str]
    elapsed_ms: float
    ad_status: str = "noaniq"  # reklama | noaniq | reklama_emas
    ad_reasons: list[str] = field(default_factory=list)
    channel: str | None = None
    channel_type: str | None = None
    reference_date: str | None = None  # ISO date the ad was seen (EXIF, post date or check date)
    reference_source: str | None = None
    # LLM findings that did not pass the citation guard (leader): shown apart as "Tekshirilmagan taxminlar",
    # they never change the level, the sanction or the findings list
    unverified: list[dict] = field(default_factory=list)

    @property
    def rule_ids(self) -> list[str]:
        seen: list[str] = []
        for f in self.findings:
            if f.rule_id not in seen:
                seen.append(f.rule_id)
        return seen

    def to_dict(self) -> dict:
        return {
            "matn": self.text,
            "til": self.language,
            "kategoriya": self.primary_category,
            "kategoriyalar": self.categories,
            "kategoriya_ballari": {k: round(v, 2) for k, v in self.category_scores.items() if v > 0},
            "daraja": self.level,
            "reklama_ehtimoli": self.ad_status,
            "reklama_ehtimoli_sabab": self.ad_reasons,
            "topilmalar": [f.to_dict() for f in self.findings],
            "sanksiya": self.sanction.to_dict() if self.sanction else None,
            "eslatmalar": [n.to_dict() for n in self.notes],
            "aralash_alifbo_sozlar": self.obfuscated_words,
            "kanal": self.channel,
            "kanal_turi": self.channel_type,
            "sana": self.reference_date,
            "sana_manbasi": self.reference_source,
            "vaqt_ms": round(self.elapsed_ms, 2),
            "taxminlar": self.unverified,
        }


# --------------------------------------------------------------------------------------------
# Compiled knowledge
# --------------------------------------------------------------------------------------------

@dataclass
class _Entry:
    key: str
    whole_word: bool


@dataclass
class _Hit:
    start: int  # key offsets
    end: int
    kind: str  # keyword | regex | fuzzy | leet | despaced
    label: str
    score: float = 1.0
    near_ok: bool = True  # False: requires_near failed, kept at near_fallback_level


@dataclass
class _Group:
    gid: int
    owner: str
    name: str
    entries: list[_Entry]
    regexes: list[Any]
    fuzzy: list[str]
    level: str | None = None
    sanction: list[str] | None = None
    explanation: str | None = None
    citations: list[Citation] | None = None
    report: bool = True
    categories: frozenset[str] = frozenset()
    requires_context: list[Any] = field(default_factory=list)
    exclude_context: list[Any] = field(default_factory=list)
    exclude_token: list[Any] = field(default_factory=list)
    exclude_text: list[Any] = field(default_factory=list)
    weight: float = 1.0
    title: str | None = None
    requires_near: list[Any] = field(default_factory=list)
    near_categories: frozenset[str] = frozenset()
    near_fallback_level: str | None = None
    near_fallback_explanation: str | None = None
    near_fallback_question: str | None = None
    downgrade: dict | None = None
    question: str | None = None


@dataclass
class _Rule:
    id: str
    title: str
    articles: list[int]
    level: str
    sanction: list[str]
    citations: list[Citation]
    explanation: str
    recommendation: str
    detectors: list[str]
    groups: list[_Group]
    required: list[_Group]
    required_when: str | None
    missing_explanation: str | None
    categories: frozenset[str]
    fallback_level: str | None
    fallback_explanation: str | None
    language_in: frozenset[str]
    source_types: frozenset[str]
    suppresses: list[str]
    exclude_text: list[Any]
    citations_by_category: dict[str, list[Citation]]
    sanction_by_category: dict[str, list[str]]
    examples: dict
    raw: dict
    question: str | None = None
    fallback_question: str | None = None
    requires_context: list[Any] = field(default_factory=list)
    channel_types: frozenset[str] = frozenset()  # rule runs only in these channel types (knowledge/channels.yaml)
    skip_foreign_media: bool = False  # 6-m. exception: media published only in a foreign language
    sanction_note: str | None = None
    sanction_note_by_category: dict[str, str] = field(default_factory=dict)
    missing_levels: dict[str, dict] = field(default_factory=dict)  # trigger group -> level/explanation/question
    skip_if: dict | None = None  # {text, channel_types, unless_groups}: the rule does not apply
    date_check: str | None = None  # "promo_end": R-AKSIYA-MUDDAT
    requires_ad: bool = False  # only for material judged to be an ad (commercial cues, marker, outdoor, force)

    @property
    def deterministic(self) -> bool:
        return bool(self.groups or self.required or self.language_in or self.date_check)


@dataclass
class _Category:
    id: str
    title: str
    priority: int
    product: bool
    groups: list[_Group]
    from_rules: list[str]


@dataclass
class _ScopeNote:
    id: str
    title: str
    text: str
    citations: list[Citation]
    groups: list[_Group]
    source_types: frozenset[str]
    channel_types: frozenset[str] = frozenset()


def _rank(level: str) -> int:
    return LEVEL_RANK[level]


def _min_level(a: str, b: str) -> str:
    return a if _rank(a) <= _rank(b) else b


class RuleEngine:
    def __init__(self, rules_path: str | Path = DEFAULT_RULES_PATH, law: Law | None = None):
        self.rules_path = Path(rules_path)
        self.data = yaml.safe_load(self.rules_path.read_text(encoding="utf-8"))
        self.law = law or load_law(str((ROOT / self.data["meta"]["law_file"]).resolve()))
        self.bhm_som = int(self.data["meta"]["bhm_som"])
        self.disclaimer = self.data["meta"].get("disclaimer", "")
        self.macros = {k: str(v) for k, v in (self.data.get("macros") or {}).items()}
        self._groups: list[_Group] = []
        self.sanctions = self._load_sanctions(self.data["sanctions"])
        self.rules: list[_Rule] = [self._load_rule(r) for r in self.data["rules"]]
        self.rules_by_id = {r.id: r for r in self.rules}
        if len(self.rules_by_id) != len(self.rules):
            raise RulesError("qoida ID'lari takrorlangan")
        self.categories: list[_Category] = [self._load_category(c) for c in self.data["categories"]]
        self.categories_by_id = {c.id: c for c in self.categories}
        self.notes: list[_ScopeNote] = [self._load_note(n) for n in self.data.get("scope_notes", [])]
        self.precedents = self._load_precedents(self.rules_path.parent / "precedents.yaml")
        self.ad_detection = self._load_ad_detection(self.data.get("ad_detection") or {})
        self._load_channels(self.rules_path.parent / "channels.yaml")
        # frequent ordinary words never count as a fuzzy brand match (knowledge/common_words.txt,
        # one folded word per line; built from the Telegram corpus by scripts/build_common_words.py)
        cw = self.rules_path.parent / "common_words.txt"
        self.common_words = frozenset(
            w.strip() for w in cw.read_text(encoding="utf-8").splitlines() if w.strip() and not w.startswith("#")
        ) if cw.exists() else frozenset()
        self._validate_refs()
        self._build_matchers()

    def _load_ad_detection(self, spec: dict) -> dict:
        return {
            "markers": self._compile(spec.get("markers"), "ad_detection/markers"),
            "commercial": self._compile(spec.get("commercial"), "ad_detection/commercial"),
            "news": self._compile(spec.get("news"), "ad_detection/news"),
            "info": self._compile(spec.get("info"), "ad_detection/info"),
            "info_min_chars": int(spec.get("info_min_chars", 0) or 0),
        }

    def ad_status(self, key: str) -> tuple[str, list[str]]:
        """Is the (folded) post an ad? -> ("reklama" | "noaniq" | "reklama_emas", reasons).

        Rule-based first version of docs/10 "Model B": a post with a paid-post marker or commercial
        cues (price, phone, order, promo code) is an ad; a post with only news cues ("Batafsil —
        daryo.uz", "rasmiy kanali") is not; otherwise unknown and the rules still run.
        """
        ad = self.ad_detection
        found = [m.group() for rx in ad["markers"] for m in [rx.search(key)] if m]
        if found:
            return "reklama", [f"belgi: {found[0]}"]
        com = sorted({m.group() for rx in ad["commercial"] for m in rx.finditer(key)})
        news = [m.group() for rx in ad["news"] for m in [rx.search(key)] if m]
        # a news post with one stray commercial-looking phrase is still news; an unmarked ad needs 2+ cues
        if news and len(com) < 2:
            return "reklama_emas", [f"yangilik: {', '.join(news[:3])}"]
        if com:
            return "reklama", [f"tijoriy: {', '.join(com[:3])}"]
        info = [m.group() for rx in ad["info"] for m in [rx.search(key)] if m]
        if info:
            return "reklama_emas", [f"ma'lumot: {', '.join(info[:3])}"]
        if ad["info_min_chars"] and len(key) >= ad["info_min_chars"]:
            return "reklama_emas", [f"uzun matn ({len(key)} belgi), tijoriy belgisiz"]
        return "noaniq", []

    # ---------------------------------------------------------------- channels

    def _load_channels(self, path: Path) -> None:
        """knowledge/channels.yaml: channel name -> type (news, classifieds, shop...) and language."""
        data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
        data = data or {}
        self.channel_type_info: dict[str, dict] = dict(data.get("types") or {})
        self.source_type_map: dict[str, str] = dict(data.get("source_type_map") or {})
        self.channels: dict[str, dict] = {}
        for name, info in (data.get("channels") or {}).items():
            t = (info or {}).get("turi")
            if t not in self.channel_type_info:
                raise RulesError(f"channels.yaml {name}: noma'lum kanal turi {t}")
            self.channels[str(name).lower()] = dict(info)
        for st, t in self.source_type_map.items():
            if t not in self.channel_type_info:
                raise RulesError(f"channels.yaml source_type_map {st}: noma'lum tur {t}")

    @staticmethod
    def channel_name(channel: str | None) -> str | None:
        """"https://t.me/Daryo/139706", "t.me/s/daryo", "@Daryo", "Daryo" -> "daryo"."""
        if not channel:
            return None
        c = str(channel).strip()
        m = regex.search(r"(?:t\.me|telegram\.me)/(?:s/)?([A-Za-z0-9_]+)", c)
        if m:
            c = m.group(1)
        return c.lstrip("@").strip().lower() or None

    def resolve_channel(self, channel: str | None = None, channel_type: str | None = None,
                        source_type: str | None = None) -> tuple[str | None, str | None, dict]:
        """-> (channel name, channel type, channel info). Explicit type > channel list > source type."""
        name = self.channel_name(channel)
        info = self.channels.get(name or "", {})
        ctype = channel_type or info.get("turi") or self.source_type_map.get(source_type or "")
        return name, ctype, info

    def _load_precedents(self, path: Path) -> dict[str, list[dict]]:
        """knowledge/precedents.yaml: rule id -> similar committee cases ("o'xshash qo'mita qarorlari")."""
        if not path.exists():
            return {}
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        cases = {c["id"]: c for c in data.get("cases", [])}
        out: dict[str, list[dict]] = {}
        for c in cases.values():
            for rid in c.get("rules", []):
                if rid not in self.rules_by_id:
                    raise RulesError(f"precedents.yaml {c['id']}: noma'lum qoida {rid}")
                out.setdefault(rid, []).append(
                    {k: c[k] for k in ("id", "holat", "moddalar", "natija", "manba", "sana", "manba_turi") if k in c}
                )
        return out

    # ---------------------------------------------------------------- loading

    def _cite(self, spec: dict, where: str) -> Citation:
        try:
            return self.law.cite(int(spec["article"]), list(spec["parts"]))
        except Exception as e:  # noqa: BLE001 - re-raise with context
            raise RulesError(f"{where}: iqtibos xatosi: {e}") from e

    def _cites(self, specs: list[dict] | None, where: str) -> list[Citation]:
        return [self._cite(s, where) for s in (specs or [])]

    def _load_sanctions(self, raw: dict) -> dict[str, tuple[int, Citation]]:
        out = {}
        for code, spec in raw.items():
            out[code] = (int(spec["bhm"]), self._cite(spec["citation"], f"sanksiya {code}"))
        return out

    def _expand(self, pattern: str) -> str:
        for _ in range(5):  # macros may use other macros (SALE -> COMMERCIAL)
            before = pattern
            for name, value in self.macros.items():
                pattern = pattern.replace(f"<<{name}>>", value)
            if pattern == before:
                break
        if regex.search(r"<<[A-Z]+>>", pattern):
            raise RulesError(f"noma'lum makros: {pattern[:200]}")
        return pattern

    def _compile(self, patterns: list[str] | None, where: str) -> list[Any]:
        out = []
        for p in patterns or []:
            try:
                out.append(regex.compile(self._expand(str(p))))
            except regex.error as e:
                raise RulesError(f"{where}: regex xatosi {p!r}: {e}") from e
        return out

    def _load_group(self, spec: dict, owner: str, default_name: str) -> _Group:
        name = spec.get("name", default_name)
        where = f"{owner}/{name}"
        entries: list[_Entry] = []
        seen: set[tuple[str, bool]] = set()
        for raw, whole in [(s, False) for s in spec.get("stems", [])] + [(w, True) for w in spec.get("words", [])]:
            key = fold_key(str(raw)).strip()
            if not key:
                raise RulesError(f"{where}: bo'sh lug'at yozuvi {raw!r}")
            if (key, whole) not in seen:
                seen.add((key, whole))
                entries.append(_Entry(key, whole))
        for lvl in [spec.get("level")]:
            if lvl is not None and lvl not in LEVEL_RANK:
                raise RulesError(f"{where}: noto'g'ri daraja {lvl}")
        g = _Group(
            gid=len(self._groups),
            owner=owner,
            name=name,
            entries=entries,
            regexes=self._compile(spec.get("regex"), where),
            fuzzy=sorted({fold_key(str(t)) for t in spec.get("fuzzy", [])}),
            level=spec.get("level"),
            sanction=spec.get("sanction"),
            explanation=spec.get("explanation"),
            citations=self._cites(spec.get("citations"), where) if spec.get("citations") else None,
            report=bool(spec.get("report", True)),
            categories=frozenset(spec.get("categories", [])),
            requires_context=self._compile(spec.get("requires_context"), where),
            exclude_context=self._compile(spec.get("exclude_context"), where),
            exclude_token=self._compile(spec.get("exclude_token"), where),
            exclude_text=self._compile(spec.get("exclude_text"), where),
            weight=float(spec.get("weight", 1.0)),
            title=spec.get("title"),
            requires_near=self._compile(spec.get("requires_near"), where),
            near_categories=frozenset(spec.get("near_categories", [])),
            near_fallback_level=spec.get("near_fallback_level"),
            near_fallback_explanation=spec.get("near_fallback_explanation"),
            near_fallback_question=spec.get("near_fallback_question"),
            downgrade=self._load_downgrade(spec.get("downgrade"), where),
            question=spec.get("question"),
        )
        self._groups.append(g)
        return g

    def _load_downgrade(self, spec: dict | None, where: str) -> dict | None:
        """Lower the level when an exception may apply (e.g. 2-m. 5-band: private ad)."""
        if not spec:
            return None
        level = spec.get("level", "SARIQ")
        if level not in LEVEL_RANK:
            raise RulesError(f"{where}: downgrade darajasi noto'g'ri {level}")
        return {
            "level": level,
            "if_category": frozenset(spec.get("if_category", [])),
            "if_text": self._compile(spec.get("if_text"), where),
            "unless_text": self._compile(spec.get("unless_text"), where),
            "unless_channel_types": frozenset(spec.get("unless_channel_types", [])),
            "explanation": spec.get("explanation"),
            "question": spec.get("question"),
        }

    def _load_rule(self, r: dict) -> _Rule:
        rid = r["id"]
        level = r["level"]
        if level not in LEVEL_RANK:
            raise RulesError(f"{rid}: noto'g'ri daraja {level}")
        for code in r.get("sanction", []):
            if code not in self.sanctions:
                raise RulesError(f"{rid}: noma'lum sanksiya {code}")
        groups = [self._load_group(g, rid, f"signal{i}") for i, g in enumerate(r.get("signals", []))]
        required = [self._load_group(g, rid, f"talab{i}") for i, g in enumerate(r.get("required", []))]
        rw = r.get("required_when")
        if required and rw not in ("category", "signals", "both"):
            raise RulesError(f"{rid}: required_when 'category', 'signals' yoki 'both' bo'lishi kerak")
        if rw in ("category", "both") and not r.get("categories"):
            raise RulesError(f"{rid}: required_when={rw}, lekin categories yo'q")
        if rw in ("signals", "both") and not groups:
            raise RulesError(f"{rid}: required_when={rw}, lekin signals yo'q")
        group_names = {g.name for g in groups}
        missing_levels: dict[str, dict] = {}
        for gname, spec in (r.get("missing_level_by_group") or {}).items():
            spec = spec if isinstance(spec, dict) else {"level": spec}
            if gname not in group_names:
                raise RulesError(f"{rid}: missing_level_by_group noma'lum guruh {gname}")
            if spec.get("level") not in LEVEL_RANK:
                raise RulesError(f"{rid}: missing_level_by_group {gname} darajasi noto'g'ri")
            missing_levels[gname] = spec
        skip_if = None
        if r.get("skip_if"):
            s = r["skip_if"]
            skip_if = {
                "text": self._compile(s.get("text"), f"{rid}/skip_if"),
                "channel_types": frozenset(s.get("channel_types", [])),
                "unless_groups": frozenset(s.get("unless_groups", [])),
            }
            unknown = skip_if["unless_groups"] - group_names
            if unknown:
                raise RulesError(f"{rid}: skip_if.unless_groups noma'lum guruh {sorted(unknown)}")
        if r.get("date_check") not in (None, "promo_end"):
            raise RulesError(f"{rid}: date_check faqat 'promo_end' bo'lishi mumkin")
        return _Rule(
            id=rid,
            title=r["title"],
            articles=list(r["articles"]),
            level=level,
            sanction=list(r.get("sanction", [])),
            citations=self._cites(r.get("citations"), rid),
            explanation=r.get("explanation", ""),
            recommendation=r.get("recommendation", ""),
            detectors=list(r.get("detectors", [])),
            groups=groups,
            required=required,
            required_when=rw,
            missing_explanation=r.get("missing_explanation"),
            categories=frozenset(r.get("categories", [])),
            fallback_level=r.get("category_fallback_level"),
            fallback_explanation=r.get("fallback_explanation"),
            language_in=frozenset(r.get("language_in", [])),
            source_types=frozenset(r.get("source_types", [])),
            suppresses=list(r.get("suppresses", [])),
            exclude_text=self._compile(r.get("exclude_text"), rid),
            citations_by_category={
                k: self._cites(v, f"{rid}/{k}") for k, v in (r.get("citations_by_category") or {}).items()
            },
            sanction_by_category={k: list(v) for k, v in (r.get("sanction_by_category") or {}).items()},
            examples=r.get("examples") or {},
            raw=r,
            question=r.get("question"),
            fallback_question=r.get("fallback_question"),
            requires_context=self._compile(r.get("requires_context"), rid),
            channel_types=frozenset(r.get("channel_types", [])),
            skip_foreign_media=bool(r.get("skip_foreign_media", False)),
            sanction_note=r.get("sanction_note"),
            sanction_note_by_category=dict(r.get("sanction_note_by_category") or {}),
            missing_levels=missing_levels,
            skip_if=skip_if,
            date_check=r.get("date_check"),
            requires_ad=bool(r.get("requires_ad", False)),
        )

    def _load_category(self, c: dict) -> _Category:
        return _Category(
            id=c["id"],
            title=c.get("title", c["id"]),
            priority=int(c.get("priority", 50)),
            product=bool(c.get("product", True)),
            groups=[self._load_group(g, f"cat:{c['id']}", f"lugat{i}") for i, g in enumerate(c.get("signals", []))],
            from_rules=list(c.get("from_rules", [])),
        )

    def _load_note(self, n: dict) -> _ScopeNote:
        return _ScopeNote(
            id=n["id"],
            title=n["title"],
            text=n["text"],
            citations=self._cites(n.get("citations"), n["id"]),
            groups=[self._load_group(g, f"note:{n['id']}", f"signal{i}") for i, g in enumerate(n.get("signals", []))],
            source_types=frozenset(n.get("source_types", [])),
            channel_types=frozenset(n.get("channel_types", [])),
        )

    def _validate_refs(self) -> None:
        cats = set(self.categories_by_id)
        for r in self.rules:
            for c in r.categories | {c for g in r.groups for c in g.categories}:
                if c not in cats:
                    raise RulesError(f"{r.id}: noma'lum kategoriya {c}")
            for s in r.suppresses:
                if s not in self.rules_by_id:
                    raise RulesError(f"{r.id}: suppresses noma'lum qoida {s}")
            for k, codes in r.sanction_by_category.items():
                for code in codes:
                    if code not in self.sanctions:
                        raise RulesError(f"{r.id}/{k}: noma'lum sanksiya {code}")
        for c in self.categories:
            for rid in c.from_rules:
                rule = self.rules_by_id.get(rid)
                if rule is None:
                    raise RulesError(f"kategoriya {c.id}: noma'lum qoida {rid}")
                if rule.categories:
                    raise RulesError(f"kategoriya {c.id}: {rid} kategoriyaga bog'liq, from_rules uchun yaramaydi")
        known = set(self.channel_type_info)
        refs: list[tuple[str, frozenset[str]]] = []
        for r in self.rules:
            refs.append((r.id, r.channel_types))
            if r.skip_if:
                refs.append((f"{r.id}/skip_if", r.skip_if["channel_types"]))
            for g in r.groups:
                if g.downgrade:
                    refs.append((f"{r.id}/{g.name}/downgrade", g.downgrade["unless_channel_types"]))
        refs += [(n.id, n.channel_types) for n in self.notes]
        for where, types in refs:
            if known and types - known:
                raise RulesError(f"{where}: noma'lum kanal turi {sorted(types - known)}")

    def _build_matchers(self) -> None:
        self._ac = ahocorasick.Automaton()
        table: dict[str, list[tuple[int, bool]]] = {}
        for g in self._groups:
            for e in g.entries:
                table.setdefault(e.key, []).append((g.gid, e.whole_word))
        for key, vals in table.items():
            self._ac.add_word(key, (key, vals))
        if table:
            self._ac.make_automaton()
        self._has_ac = bool(table)
        # fuzzy targets: target -> groups
        self._fuzzy_targets: dict[str, set[int]] = {}
        for g in self._groups:
            for t in g.fuzzy:
                if len(t) >= FUZZY_MIN_LEN:
                    self._fuzzy_targets.setdefault(t, set()).add(g.gid)
        self._fuzzy_list = sorted(self._fuzzy_targets)

    # ---------------------------------------------------------------- matching

    @staticmethod
    def _is_alnum(key: str, i: int) -> bool:
        return 0 <= i < len(key) and key[i].isalnum()

    def _ac_hits(self, view: str, kind: str, score: float, index_map: list[int] | None,
                 hits: dict[int, list[_Hit]], seen: set[tuple[int, int, int]]) -> None:
        """Aho-Corasick pass over one view of the key; hits are mapped back to key offsets."""
        for end_idx, (kw, vals) in self._ac.iter(view):
            start = end_idx - len(kw) + 1
            end = end_idx + 1
            if kw[0].isalnum() and self._is_alnum(view, start - 1):
                continue
            ks, ke = (index_map[start], index_map[end - 1] + 1) if index_map else (start, end)
            for gid, whole in vals:
                if whole and kw[-1].isalnum() and self._is_alnum(view, end):
                    continue
                if (gid, ks, ke) in seen:
                    continue
                seen.add((gid, ks, ke))
                hits.setdefault(gid, []).append(_Hit(ks, ke, kind, kw, score))

    def _raw_hits(self, key: str) -> dict[int, list[_Hit]]:
        hits: dict[int, list[_Hit]] = {}
        if self._has_ac:
            seen: set[tuple[int, int, int]] = set()
            self._ac_hits(key, "keyword", 1.0, None, hits, seen)
            # anti-evasion views: "kaz1no", "IQ0S", "v@pe"; "k.a.z.i.n.o", "к а з и н о", "ka*zino"
            leet = _leet_view(key)
            if leet != key:
                self._ac_hits(leet, "leet", 0.9, None, hits, seen)
            desp = _despaced_view(key)
            if desp is not None:
                view, imap = desp
                self._ac_hits(view, "despaced", 0.9, imap, hits, seen)
                lview = _leet_view(view)
                if lview != view:
                    self._ac_hits(lview, "despaced", 0.85, imap, hits, seen)
        for g in self._groups:
            for rx in g.regexes:
                for m in rx.finditer(key):
                    s, e = m.span()
                    while s < e and key[s].isspace():
                        s += 1
                    while e > s and key[e - 1].isspace():
                        e -= 1
                    if e > s:
                        hits.setdefault(g.gid, []).append(_Hit(s, e, "regex", rx.pattern))
        if self._fuzzy_list:
            for m in _TOKEN_RE.finditer(key):
                tok = m.group()
                if not any(c.isalpha() for c in tok):
                    continue
                leet = tok.translate(LEET)
                if len(tok) >= FUZZY_MIN_LEN:
                    probe = leet if leet != tok else tok
                    for target, score, _ in process.extract(
                        probe, self._fuzzy_list, scorer=fuzz.ratio, score_cutoff=FUZZY_CUTOFF, limit=3
                    ):
                        if probe == target or probe.startswith(target):
                            continue  # exact (prefix) matches are found by the automaton
                        # A same-length substitution turns ordinary words into brands ("bajardi" ~
                        # "bacardi", found on real Daryo posts): allow it only for long targets.
                        if len(probe) == len(target) and len(target) < 9:
                            continue
                        if probe in self.common_words:
                            continue
                        for gid in self._fuzzy_targets[target]:
                            hits.setdefault(gid, []).append(
                                _Hit(m.start(), m.end(), "fuzzy", f"{target}~{tok}", score / 100.0)
                            )
        return hits

    @staticmethod
    def _token_bounds(key: str, s: int, e: int) -> tuple[int, int]:
        while s > 0 and key[s - 1].isalnum():
            s -= 1
        while e < len(key) and key[e].isalnum():
            e += 1
        return s, e

    def _filter(self, g: _Group, hits: list[_Hit], key: str, detected: set[str] | None = None) -> list[_Hit]:
        if not hits:
            return []
        if g.exclude_text and any(rx.search(key) for rx in g.exclude_text):
            return []
        if g.requires_context and not any(rx.search(key) for rx in g.requires_context):
            return []
        near_free = bool(detected and g.near_categories & detected)
        out = []
        for h in hits:
            if g.exclude_token:
                ts, te = self._token_bounds(key, h.start, h.end)
                tok = key[ts:te]
                if any(rx.match(tok) for rx in g.exclude_token):
                    continue
            if g.exclude_context:
                win = key[max(0, h.start - CONTEXT_WINDOW): h.end + CONTEXT_WINDOW]
                if any(rx.search(win) for rx in g.exclude_context):
                    continue
            if g.requires_near and not near_free:
                win = key[max(0, h.start - NEAR_WINDOW): h.end + NEAR_WINDOW]
                if not any(rx.search(win) for rx in g.requires_near):
                    if not g.near_fallback_level:
                        continue
                    h = _Hit(h.start, h.end, h.kind, h.label, h.score, near_ok=False)
            out.append(h)
        # drop hits contained in a longer hit of the same group
        out.sort(key=lambda h: (h.start, -(h.end - h.start)))
        merged: list[_Hit] = []
        for h in out:
            if merged and h.start >= merged[-1].start and h.end <= merged[-1].end:
                if h.kind == "keyword" and merged[-1].kind != "keyword" and (h.start, h.end) == (merged[-1].start, merged[-1].end):
                    merged[-1] = h
                continue
            merged.append(h)
        return merged

    # ---------------------------------------------------------------- analysis

    def _spans(self, folded: Folded, hits: list[_Hit]) -> list[Span]:
        out = []
        for h in hits:
            a, b = folded.to_original(h.start, h.end)
            out.append(Span(a, b, folded.original[a:b]))
        return out

    def _sanction(self, codes: list[str], note: str | None = None) -> Sanction | None:
        if not codes:
            return None
        vals = [self.sanctions[c][0] for c in codes]
        lo, hi = min(vals), max(vals)
        return Sanction(list(codes), lo, hi, lo * self.bhm_som, hi * self.bhm_som,
                        [self.sanctions[c][1] for c in codes], note)

    @staticmethod
    def _fmt(template: str, **kw: str) -> str:
        out = template or ""
        for k, v in kw.items():
            out = out.replace("{" + k + "}", v)
        return out

    @staticmethod
    def _quote(spans: list[Span], limit: int = 3) -> str:
        texts: list[str] = []
        for s in spans:
            t = " ".join(s.text.split())
            if t and t not in texts:
                texts.append(t)
        shown = "», «".join(texts[:limit])
        return shown + ("…" if len(texts) > limit else "")

    def categorize(self, folded: Folded, hits: dict[int, list[_Hit]], extra: dict[str, float] | None = None,
                   model_weight: float = 2.0) -> tuple[dict[str, float], list[str], str]:
        # words inside @handles, links and e-mails ("@DORIXONA_UZ") say nothing about the product
        noise = [m.span() for m in _NOISE_RE.finditer(folded.key)]

        def clean(hs: list[_Hit]) -> list[_Hit]:
            return [h for h in hs if not any(a <= h.start and h.end <= b for a, b in noise)] if noise else hs

        scores: dict[str, float] = {c.id: 0.0 for c in self.categories}
        for c in self.categories:
            for g in c.groups:
                good = clean(self._filter(g, hits.get(g.gid, []), folded.key))
                scores[c.id] += g.weight * len({h.label for h in good})
            for rid in c.from_rules:
                labels = set()
                for g in self.rules_by_id[rid].groups:
                    labels |= {h.label for h in clean(self._filter(g, hits.get(g.gid, []), folded.key))}
                scores[c.id] += 2.0 * len(labels)
        for cid, p in (extra or {}).items():
            if cid in scores:
                scores[cid] += model_weight * float(p)
        detected = sorted(
            (cid for cid, s in scores.items() if s >= 1.0 and cid != "boshqa"),
            key=lambda cid: (-scores[cid], self.categories_by_id[cid].priority),
        )
        primary = detected[0] if detected else "boshqa"
        return scores, detected, primary

    SMALL_PRINT_QUESTION = ("Ogohlantirish mayda yoki o'qilmadi: rasmda {yetishmaydi} bormi? Bor bo'lsa, "
                            "o'qiladigan o'lchamdami?")

    def analyze(self, text: str, *, source_type: str | None = None, extra_categories: dict[str, float] | None = None,
                input_type: str = "text", language: str | None = None, force: bool = False,
                channel: str | None = None, channel_type: str | None = None,
                reference_date: dt.date | str | None = None, reference_source: str | None = None,
                small_print: bool = False, small_print_note: str | None = None) -> AnalysisResult:
        """Check one ad.

        force=True: the inspector's own material is always checked; a "not an ad" estimate becomes a note
        (UI, leader). The channel scanner and the evaluation keep the filter (force=False).
        channel / channel_type: knowledge/channels.yaml (R-IDENT, private ads, 6-m. exception).
        reference_date: when the ad was seen (photo EXIF date, post date); default = today (check date).
        small_print: the image has small or unreadable text blocks, so a mandatory warning that OCR did not
        find may still be there -> such findings are SARIQ with a question, not QIZIL.
        """
        t0 = time.perf_counter()
        import unicodedata

        text = unicodedata.normalize("NFC", text or "")
        folded = fold(text)
        key = folded.key
        lang = language or detect_language(text)
        chan, ctype, chan_info = self.resolve_channel(channel, channel_type, source_type)
        type_info = self.channel_type_info.get(ctype or "", {})
        ref_date = parse_date(reference_date)
        ref_source = reference_source if ref_date else None
        if ref_date is None:
            ref_date, ref_source = dt.date.today(), "tekshiruv sanasi"
        ctx = dict(channel=chan, channel_type=ctype, reference_date=ref_date.isoformat(),
                   reference_source=ref_source)
        status, reasons = self.ad_status(key)
        if status == "noaniq" and extra_categories:
            # hybrid mode: the trained classifier also says whether the post is an ad ("Model B")
            p_not_ad = float(extra_categories.get("reklama_emas", 0.0))
            if p_not_ad >= 0.85:
                status, reasons = "reklama_emas", [f"model: reklama emas (p={p_not_ad:.2f})"]
        if type_info.get("reklama_vositasi") and status != "reklama":
            # an outdoor advertising structure carries ads by definition (banner, metro, bus stop)
            status, reasons = "reklama", [f"reklama vositasi: {type_info.get('nomi', ctype)}"]
        not_ad_note = None
        if status == "reklama_emas":
            if not force:
                note = Note("N-REKLAMA-EMAS", "Post reklama emas deb baholandi",
                            "Yangilik yoki ma'lumot belgilari bor, tijoriy belgi (narx, telefon, buyurtma) va "
                            "\"reklama\" belgisi yo'q: qoidalar ishlatilmadi. " + "; ".join(reasons))
                return AnalysisResult(text=text, language=lang, category_scores={}, categories=[],
                                      primary_category="reklama_emas", findings=[], level="YASHIL", sanction=None,
                                      notes=[note], obfuscated_words=[],
                                      elapsed_ms=(time.perf_counter() - t0) * 1000,
                                      ad_status=status, ad_reasons=reasons, **ctx)
            not_ad_note = Note("N-REKLAMA-EMAS-EHTIMOLI", "Material reklamaga o'xshamaydi",
                               "Yangilik yoki ma'lumot belgilari bor, tijoriy belgi yo'q. Qoidalar baribir "
                               "tekshirildi (inspektor kiritgan material). Topilmalarni shuni hisobga olib "
                               "baholang: reklama bo'lmasa, Qonun tatbiq etilmaydi. " + "; ".join(reasons))
        raw = self._raw_hits(key)
        scores, detected, primary = self.categorize(folded, raw, extra_categories)
        detected_set = set(detected)
        product_detected = any(self.categories_by_id[c].product for c in detected)
        foreign_media = bool(chan_info.get("til")) and bool(type_info.get("oav"))

        findings: list[Finding] = []
        extra_notes: list[Note] = []
        cache: dict[int, list[_Hit]] = {}

        def good_hits(g: _Group) -> list[_Hit]:
            if g.gid not in cache:
                cache[g.gid] = self._filter(g, raw.get(g.gid, []), key, detected_set)
            return cache[g.gid]

        def downgraded(g: _Group) -> dict | None:
            d = g.downgrade
            if not d:
                return None
            if d["unless_text"] and any(rx.search(key) for rx in d["unless_text"]):
                return None
            if ctype and ctype in d["unless_channel_types"]:
                return None  # the channel itself is a business (realtor, dealer, developer): leader, 4th answer
            if primary in d["if_category"] or any(rx.search(key) for rx in d["if_text"]):
                return d
            return None

        for rule in self.rules:
            if not rule.deterministic:
                continue
            if rule.source_types and source_type not in rule.source_types:
                continue
            if rule.channel_types and ctype not in rule.channel_types:
                continue
            if rule.exclude_text and any(rx.search(key) for rx in rule.exclude_text):
                continue
            if rule.requires_context and not any(rx.search(key) for rx in rule.requires_context):
                continue
            if rule.requires_ad and not (status == "reklama" or force):
                continue
            if rule.skip_if:
                s = rule.skip_if
                hit = (ctype in s["channel_types"]) or any(rx.search(key) for rx in s["text"])
                strong = any(good_hits(g) for g in rule.groups if g.name in s["unless_groups"])
                if hit and not strong:
                    continue
            gate = "ok"
            if rule.categories:
                if detected_set & rule.categories:
                    gate = "ok"
                elif rule.fallback_level and not product_detected:
                    gate = "fallback"
                else:
                    gate = "closed"
            rule_cats = [c for c in detected if c in rule.categories]
            cat_ctx = rule_cats[0] if rule_cats else None
            citations = rule.citations_by_category.get(cat_ctx, rule.citations) if cat_ctx else rule.citations
            sanction_codes = rule.sanction_by_category.get(cat_ctx, rule.sanction) if cat_ctx else rule.sanction
            cat_title = self.categories_by_id[cat_ctx].title if cat_ctx else ""

            def sanction(codes: list[str], _note=rule.sanction_note_by_category.get(cat_ctx or "", rule.sanction_note)
                         ) -> Sanction | None:
                return self._sanction(codes, _note)

            if rule.language_in and lang in rule.language_in:
                if rule.skip_foreign_media and foreign_media:
                    extra_notes.append(Note(
                        "N-TIL-ISTISNO", "6-m. istisnosi: kanal faqat chet tilida yuritiladi",
                        f"Matn davlat tilida emas ({lang}), lekin kanal ({chan}) faqat shu tilda yuritiladigan OAV. "
                        "6-moddaning 1- va 2-qismlari faqat chet tillarida e'lon qilinadigan nashr va saytlarga "
                        "tatbiq etilmaydi: R-TIL qo'llanmadi.",
                        self._cites([{"article": 6, "parts": ["faqat chet tillarda joylashtiradigan veb-saytlarning"]}],
                                    "N-TIL-ISTISNO")))
                else:
                    findings.append(Finding(
                        rule.id, rule.title, rule.articles, rule.level, citations, [], "til", "language",
                        ["language"], 0.8, self._fmt(rule.explanation, til=lang), rule.recommendation,
                        sanction(sanction_codes),
                        question=self._fmt(rule.question, til=lang) if rule.question else None,
                        precedents=self.precedents.get(rule.id, []),
                    ))

            if rule.date_check == "promo_end":
                for m in expired_promotions(key, ref_date):
                    spans = self._spans(folded, [_Hit(m.start, m.end, "regex", "sana")])
                    fmt = dict(matn=self._quote(spans), tugash=m.date.isoformat(), sana=ref_date.isoformat(),
                               manba=ref_source or "")
                    findings.append(Finding(
                        rule.id, rule.title, rule.articles, rule.level, citations, spans, f"sana:{m.kind}",
                        "match", ["date"], 0.8 if m.has_year else 0.65, self._fmt(rule.explanation, **fmt),
                        rule.recommendation, sanction(sanction_codes),
                        question=self._fmt(rule.question, **fmt) if rule.question else None,
                        precedents=self.precedents.get(rule.id, []),
                    ))

            if gate == "closed":
                continue

            trigger_spans: list[Span] = []
            any_signal = False
            fired_groups: set[str] = set()
            for g in rule.groups:
                if g.categories and not (detected_set & g.categories):
                    continue
                all_hits = good_hits(g)
                if not all_hits:
                    continue
                any_signal = True
                fired_groups.add(g.name)
                trigger_spans.extend(self._spans(folded, all_hits))
                if not g.report:
                    continue
                for near_ok in (True, False):
                    hits = [h for h in all_hits if h.near_ok == near_ok]
                    if not hits:
                        continue
                    spans = self._spans(folded, hits)
                    level = g.level or rule.level
                    explanation = g.explanation or rule.explanation
                    question = g.question or rule.question
                    if not near_ok:  # e.g. foreign currency amount without a price context
                        level = _min_level(level, g.near_fallback_level)
                        explanation = g.near_fallback_explanation or explanation
                        question = g.near_fallback_question or question
                    if gate == "fallback":
                        level = _min_level(level, rule.fallback_level)
                        explanation = rule.fallback_explanation or explanation
                        question = rule.fallback_question or question
                    d = downgraded(g)
                    if d is not None:
                        level = _min_level(level, d["level"])
                        explanation = d["explanation"] or explanation
                        question = d["question"] or question
                    conf = min(h.score for h in hits) * (0.8 if gate == "fallback" or not near_ok else 1.0)
                    fmt = dict(matn=self._quote(spans), kategoriya=cat_title, til=lang)
                    findings.append(Finding(
                        rule.id, rule.title, rule.articles, level, g.citations or citations, spans, g.name, "match",
                        sorted({h.kind for h in hits}), conf, self._fmt(explanation, **fmt),
                        rule.recommendation, sanction(g.sanction or sanction_codes),
                        question=self._fmt(question, **fmt) if question else None,
                        precedents=self.precedents.get(rule.id, []),
                    ))

            if rule.required:
                if rule.required_when == "category":
                    triggered = primary in rule.categories
                elif rule.required_when == "both":
                    triggered = primary in rule.categories and any_signal
                else:
                    triggered = any_signal
                if triggered:
                    missing = [r for r in rule.required if not good_hits(r)]
                    if missing:
                        names = [r.title or r.name for r in missing]
                        cites = [c for r in missing for c in (r.citations or [])] or citations
                        level, expl_t, q = rule.level, rule.missing_explanation or rule.explanation, rule.question
                        for gname, spec in rule.missing_levels.items():
                            if gname in fired_groups and _rank(spec["level"]) > _rank(level):
                                level = spec["level"]
                                expl_t = spec.get("explanation") or expl_t
                                q = spec.get("question", q)
                        fmt = dict(yetishmaydi=", ".join(names), tetik=self._quote(trigger_spans),
                                   matn=self._quote(trigger_spans), kategoriya=cat_title, til=lang)
                        expl = self._fmt(expl_t, **fmt)
                        if small_print and _rank(level) > _rank("SARIQ"):
                            # a warning the OCR did not read may be in the small print (leader)
                            level = "SARIQ"
                            expl += " " + (small_print_note or "Rasmda mayda yoki o'qilmagan matn bloklari bor: "
                                           "ogohlantirish o'sha yerda bo'lishi mumkin, shuning uchun QIZIL emas.")
                            q = self.SMALL_PRINT_QUESTION
                        elif input_type == "image":
                            expl += " (OCR mayda shriftni o'qimagan bo'lishi mumkin: rasmni tekshiring.)"
                        evidence = trigger_spans
                        if rule.required_when == "category" or not evidence:
                            evidence = [s for g in self.categories_by_id[primary].groups
                                        for s in self._spans(folded, good_hits(g))]
                        findings.append(Finding(
                            rule.id, rule.title, rule.articles, level, cites, [], "+".join(r.name for r in missing),
                            "missing", ["missing"], 0.85 if input_type == "text" else 0.6, expl, rule.recommendation,
                            sanction(sanction_codes), missing=names, evidence=evidence,
                            question=self._fmt(q, **fmt) if q else None,
                            precedents=self.precedents.get(rule.id, []),
                        ))

        findings = self._merge(self._suppress(findings))
        findings.sort(key=lambda f: (-_rank(f.level), f.rule_id))
        level = max((f.level for f in findings), key=_rank, default="YASHIL")
        sanction_all = self._overall_sanction(findings, level)
        notes = ([not_ad_note] if not_ad_note else []) + self._notes(folded, raw, source_type, ctype) + extra_notes
        if folded.mixed_words:
            words = [text[a:b] for a, b in folded.mixed_words]
            notes.append(Note("N-ARALASH-ALIFBO", "Lotin va kirill harflari aralash so'zlar",
                              "So'z ichida lotin va kirill harflari aralashgan (filtrni chetlab o'tish urinishi "
                              "bo'lishi mumkin): " + ", ".join(words[:5]),
                              spans=[Span(a, b, text[a:b]) for a, b in folded.mixed_words]))
        return AnalysisResult(
            text=text, language=lang, category_scores=scores, categories=detected, primary_category=primary,
            findings=findings, level=level, sanction=sanction_all, notes=notes,
            obfuscated_words=[text[a:b] for a, b in folded.mixed_words],
            elapsed_ms=(time.perf_counter() - t0) * 1000, ad_status=status, ad_reasons=reasons, **ctx,
        )

    def _suppress(self, findings: list[Finding]) -> list[Finding]:
        by_rule: dict[str, list[Finding]] = {}
        for f in findings:
            by_rule.setdefault(f.rule_id, []).append(f)
        out = []
        for f in findings:
            suppressors = [s for s in findings if f.rule_id in self.rules_by_id[s.rule_id].suppresses]
            if not suppressors:
                out.append(f)
                continue
            if not f.spans:
                continue  # a missing-type finding is replaced by the stronger rule
            strong = [sp for s in suppressors for sp in s.spans]
            kept = [sp for sp in f.spans if not any(sp.start < o.end and o.start < sp.end for o in strong)]
            if kept:
                f.spans = kept
                out.append(f)
        return out

    def make_finding(self, rule_id: str, *, spans: list[Span], signal: str, level: str | None = None,
                     explanation: str | None = None, match_type: str = "ocr", confidence: float = 0.7,
                     citations: list[dict] | None = None, question: str | None = None) -> Finding | None:
        """Finding produced outside the text matcher (e.g. small print measured by OCR).

        citations: [{article, parts}] anchors (verified against the law JSON like the YAML ones).
        """
        rule = self.rules_by_id.get(rule_id)
        if rule is None:
            return None
        cites = self._cites(citations, f"{rule_id}/{signal}") if citations else list(rule.citations)
        return Finding(rule.id, rule.title, rule.articles, level or rule.level, cites, spans, signal,
                       "match", [match_type], confidence, explanation or rule.explanation, rule.recommendation,
                       self._sanction(rule.sanction, rule.sanction_note), question=question or rule.question,
                       precedents=self.precedents.get(rule.id, []))

    def add_finding(self, res: AnalysisResult, finding: Finding) -> None:
        res.findings = self._merge(res.findings + [finding])
        res.findings.sort(key=lambda f: (-_rank(f.level), f.rule_id))
        res.level = max((f.level for f in res.findings), key=_rank, default="YASHIL")
        res.sanction = self._overall_sanction(res.findings, res.level)

    @staticmethod
    def _merge(findings: list[Finding]) -> list[Finding]:
        """One finding per (rule, level, kind=match): spans and explanations are combined."""
        out: list[Finding] = []
        index: dict[tuple[str, str], Finding] = {}
        for f in findings:
            k = (f.rule_id, f.level)
            first = index.get(k)
            if f.kind != "match" or first is None or first.kind != "match":
                out.append(f)
                if f.kind == "match" and first is None:
                    index[k] = f
                continue
            first.spans = sorted(first.spans + f.spans, key=lambda s: s.start)
            first.signal = f"{first.signal}+{f.signal}"
            first.match_types = sorted(set(first.match_types) | set(f.match_types))
            first.confidence = max(first.confidence, f.confidence)
            if f.explanation and f.explanation not in first.explanation:
                first.explanation = f"{first.explanation} {f.explanation}"
            first.question = first.question or f.question
            first.citations = list(first.citations)  # never mutate the rule's own list
            for c in f.citations:
                if c not in first.citations:
                    first.citations.append(c)
        return out

    def _overall_sanction(self, findings: list[Finding], level: str) -> Sanction | None:
        top = [f for f in findings if f.level == level and f.sanction]
        if not top or level == "YASHIL":
            return None
        best = max(top, key=lambda f: (f.sanction.bhm_max, f.sanction.bhm_min))
        return best.sanction

    def _notes(self, folded: Folded, raw: dict[int, list[_Hit]], source_type: str | None,
               channel_type: str | None = None) -> list[Note]:
        out = []
        for n in self.notes:
            spans: list[Span] = []
            for g in n.groups:
                spans += self._spans(folded, self._filter(g, raw.get(g.gid, []), folded.key))
            by_source = (n.source_types and source_type in n.source_types) or (
                n.channel_types and channel_type in n.channel_types)
            if spans or by_source:
                out.append(Note(n.id, n.title, n.text, n.citations, spans))
        return out


@lru_cache(maxsize=2)
def get_engine(rules_path: str | None = None) -> RuleEngine:
    return RuleEngine(rules_path or DEFAULT_RULES_PATH)


def analyze(text: str, **kw) -> AnalysisResult:
    return get_engine().analyze(text, **kw)


def format_result(res: AnalysisResult) -> str:
    """Human-readable report for the CLI."""
    lines = [
        f"DARAJA: {res.level}   til: {res.language}   kategoriya: {res.primary_category}"
        + (f" ({', '.join(res.categories)})" if res.categories else "")
        + f"   reklama: {res.ad_status}",
    ]
    if res.sanction:
        s = res.sanction
        lo, hi = s.som_min / 1e6, s.som_max / 1e6
        rng = f"{s.bhm_min}" if s.bhm_min == s.bhm_max else f"{s.bhm_min}–{s.bhm_max}"
        srng = f"{lo:g}" if lo == hi else f"{lo:g}–{hi:g}"
        lines.append(f"Taxminiy sanksiya (47-m.): {rng} BHM ≈ {srng} mln so'm (inspektor tasdiqlaydi)")
        if s.note:
            lines.append(f"  sanksiya izohi: {s.note}")
    if res.channel or res.channel_type:
        lines.append(f"Kanal: {res.channel or '-'} ({res.channel_type or 'turi nomalum'})")
    for f in res.findings:
        lines.append("")
        lines.append(f"[{f.level}] {f.rule_id}: {f.title}  ({', '.join(str(a) + '-m.' for a in f.articles)})")
        lines.append(f"  {f.explanation}")
        if f.spans:
            lines.append("  parcha: " + " | ".join(f"«{' '.join(s.text.split())}» [{s.start}:{s.end}]"
                                                   for s in f.spans[:5]))
        for c in f.citations[:2]:
            q = c.text if len(c.text) <= 300 else c.text[:297] + "..."
            lines.append(f"  qonun ({c.label}): {q}")
        if f.question:
            lines.append(f"  savol: {f.question}")
        if f.recommendation:
            lines.append(f"  tavsiya: {f.recommendation}")
        for p in f.precedents[:2]:
            lines.append(f"  o'xshash holat: {p.get('holat')} — {p.get('natija', '')} ({p.get('manba', '')})")
    for n in res.notes:
        lines.append("")
        lines.append(f"(i) {n.title}: {n.text}")
    lines.append("")
    lines.append(f"[{res.elapsed_ms:.1f} ms]")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Reklama matnini qoidalar dvigateli bilan tekshirish")
    ap.add_argument("text", nargs="?", help="reklama matni (bo'lmasa stdin'dan o'qiladi)")
    ap.add_argument("--source-type", help="tg_uchinchi_tomon | tg_oz_kanali | bloger | banner | sayt | instagram_skrinshot")
    ap.add_argument("--json", action="store_true", help="JSON chiqarish")
    ap.add_argument("--force", action="store_true", help="yangilikka o'xshasa ham qoidalarni ishlatish")
    ap.add_argument("--channel", help="kanal nomi yoki havolasi (knowledge/channels.yaml): R-IDENT, xususiy e'lon")
    ap.add_argument("--date", help="post yoki rasm sanasi (YYYY-MM-DD), R-AKSIYA-MUDDAT uchun; bo'lmasa bugun")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    text = args.text if args.text is not None else sys.stdin.read()
    res = analyze(text, source_type=args.source_type, force=args.force, channel=args.channel,
                  reference_date=args.date, reference_source="post sanasi" if args.date else None)
    print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2) if args.json else format_result(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
