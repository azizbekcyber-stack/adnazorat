"""Consumer complaints: the gate ("darvoza", leader decision, docs/11).

A citizen cannot send anything straight to the committee. The system checks the material first. Only when it is sure
that this is an ad the staff should see does the complaint go to the staff, in the citizen's name and with the
citizen's consent. The staff confirms or rejects it. Goal: no junk complaints for the staff.

The gate, in order. The first failing step stops the submission: the citizen is told why, nothing reaches the staff.
  1. oqilmadi        the material gave no text (empty text; OCR or speech found nothing)
  2. reklama_emas    the "is it an ad?" filter says it is not an ad: news or info cues (STRONG_NOT_AD), or weak cues
                     (a long text without a price, the model) and no findings. The analysis runs with force=True (the
                     citizen sent it as an ad: a spoken giveaway has no price or phone), so a material with weak
                     cues and findings goes on, as SARIQ (evidence needed) even when a rule says QIZIL
  3. yashil          no sign of a violation
     sariq_dalilsiz  SARIQ passes only with the citizen's evidence (an old price or receipt screenshot, where the ad
                     was seen) or when MIN_CITIZENS different citizens sent the same material. QIZIL passes.
The citizen also learns what was found (finding names and law article titles from data/law via the report), the
risks of trusting such an ad (by category) and their rights: CITIZEN_RISKS, citizen_info().
  4. takror          the same material (file sha256, the same text or the same post link) already has a complaint: no
                     new complaint, its citizen counter grows
  5. cheklov         DAILY_LIMIT passed submissions per citizen per day (Tashkent time)
Then consent: "send the complaint to the committee staff in your name?" (yes / no). Stored: Telegram id, username,
time, material and its analysis (report id). No phone number. The data stays in the API data folder (not in git).

Words: a *draft* (qoralama) is one submission of one citizen; a *complaint* (shikoyat) is what the staff sees, one per
material, with every consenting citizen in it.

The bot is open to everybody (leader), so the citizen side is protected as well (checked before any analysis):
MATERIAL_PER_MINUTE and MATERIAL_PER_DAY materials per citizen; a citizen's video up to CITIZEN_VIDEO_MAX_S seconds,
one citizen video at a time (app/api.py); the LLM looks at citizens' material only in ambiguous cases and only
FUQARO_LLM_KUNLIK calls a day for all citizens together.

Storage: <data>/complaints/{qoralamalar,shikoyatlar,xabarlar,hisob}.json under one lock (demo-sized). The outbox
(xabarlar) holds messages for the Telegram bot (a new complaint -> inspectors, a decision -> its citizens), so the API
never needs the bot token. Limits are constants here; they are tuned on dev data only.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import threading
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable

MIN_CITIZENS = 3  # SARIQ without evidence passes when this many different citizens sent the same material
DAILY_LIMIT = 5  # passed submissions per citizen per day
MIN_CHARS = 8  # letters and digits: below this the material "was not read"
MIN_EVIDENCE_CHARS = 10  # a written answer ("where did you see it") needs this many letters and digits
MIN_TEXT_KEY = 20  # shorter texts are not used as a "same text" key (too many accidental matches)
MATERIAL_PER_MINUTE = 3  # materials (any outcome) per citizen per minute
MATERIAL_PER_DAY = 20  # ... and per day
CITIZEN_VIDEO_MAX_S = 60.0  # speech on the laptop CPU takes ~80 s per 30 s of video
CITIZEN_LLM_DAILY = 100  # LLM calls a day for all citizens together; .env FUQARO_LLM_KUNLIK overrides
TASHKENT = dt.timezone(dt.timedelta(hours=5))

REASONS = ("oqilmadi", "reklama_emas", "yashil", "sariq_dalilsiz", "takror", "cheklov")
PASSED = ("rozilik_kutilmoqda", "yuborildi", "rozilik_berilmadi")  # draft states after the gate
STATES = ("yangi", "tasdiqlangan", "rad_etilgan")  # complaint states (the staff queue)
VERDICTS = {"tasdiqlash": "tasdiqlangan", "tasdiqlangan": "tasdiqlangan", "confirm": "tasdiqlangan",
            "rad_etish": "rad_etilgan", "rad_etilgan": "rad_etilgan", "reject": "rad_etilgan"}
LEVEL_SIGNS = {"QIZIL": "🔴 QIZIL", "SARIQ": "🟡 SARIQ"}
STRONG_NOT_AD = ("yangilik:", "ma'lumot:")  # RuleEngine.ad_status reasons that really mean "not an ad"
MESSAGES = {
    "oqilmadi": "Materialdan matn o'qib bo'lmadi. Aniqroq rasm yuboring (reklama yozuvi ko'rinib tursin) yoki "
                "reklama matnini yozing.",
    "reklama_emas": "Bu reklama emas deb topildi, shuning uchun shikoyat qabul qilinmadi.",
    "yashil": "Qoidabuzarlik belgisi topilmadi. Shikoyat xodimga yuborilmadi.",
    "sariq_dalilsiz": "Qoidabuzarlik ehtimoli bor, lekin aniq emas. Shikoyat xodimga yuborilishi uchun qo'shimcha "
                      "dalil kerak: eski narx yoki chek skrinshoti, yoki reklamani qayerda ko'rganingizni yozing.",
    "takror": "Bu reklama haqida shikoyat allaqachon xodimga yuborilgan. Siz bilan birga {n} ta fuqaro shikoyat qildi.",
    "takror_ozi": "Siz bu reklama haqida allaqachon shikoyat qilgansiz.",
    "cheklov": "Bugun {limit} ta shikoyat yubordingiz, bu kunlik chegara. Ertaga yana yuborishingiz mumkin.",
    "rozilik": "Tizim reklamada {topildi} topdi (kategoriya: {kategoriya}). Shikoyatni sizning nomingizdan qo'mita "
               "xodimiga yuboraymi?",
    "yuborildi": "Shikoyatingiz qo'mita xodimiga yuborildi. Raqami: #{shikoyat}. Xodim qaror qilgach, sizga xabar "
                 "beramiz.",
    "rozilik_berilmadi": "Shikoyat yuborilmadi. Fikringiz o'zgarsa, materialni qayta yuboring.",
    "tasdiqlangan": "Shikoyatingiz (#{shikoyat}) ko'rib chiqildi: xodim qoidabuzarlikni tasdiqladi. Rahmat!",
    "rad_etilgan": "Shikoyatingiz (#{shikoyat}) ko'rib chiqildi: xodim qoidabuzarlik yo'q deb topdi. Rahmat!",
}
_ID_RE = re.compile(r"^[0-9a-f]{12}$")
_TG_POST = re.compile(r"(?:https?://)?(?:www\.)?t\.me/(?:s/)?([A-Za-z][A-Za-z0-9_]{3,})/(\d+)", re.IGNORECASE)
_APOSTROPHES = str.maketrans({"ʻ": "'", "ʼ": "'", "‘": "'", "’": "'", "`": "'", "´": "'"})


class ComplaintError(Exception):
    """A refused request; `status` is the HTTP code the API answers with (the message is shown to the user)."""
    status = 422


class NotFound(ComplaintError):
    status = 404


class Forbidden(ComplaintError):
    status = 403


class Conflict(ComplaintError):
    status = 409


class TooMany(ComplaintError):
    status = 429


def too_many_text(per: str, limit: int) -> str:
    """per "kun" (day) or "daqiqa" (minute); the API and the bot say the same."""
    if per == "kun":
        return f"Bugun {limit} ta material yubordingiz, bu kunlik chegara. Ertaga yana yuborishingiz mumkin."
    return f"Juda tez: daqiqasiga {limit} ta material qabul qilinadi. Bir daqiqadan keyin yuboring."


def citizen_llm_daily() -> int:
    try:
        return max(0, int(os.environ.get("FUQARO_LLM_KUNLIK") or CITIZEN_LLM_DAILY))
    except ValueError:
        return CITIZEN_LLM_DAILY


def _now(clock: Callable[[], dt.datetime]) -> str:
    return clock().astimezone(dt.timezone.utc).isoformat(timespec="milliseconds")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def alnum_count(text: str | None) -> int:
    return sum(1 for ch in text or "" if ch.isalnum())


def norm_text(text: str | None) -> str:
    """Case, apostrophe variants, punctuation and spacing do not make a different text."""
    t = (text or "").translate(_APOSTROPHES).casefold()
    return " ".join(re.sub(r"[^\w']+", " ", t).replace("_", " ").split())


def canonical_link(link: str | None) -> str | None:
    m = _TG_POST.search(link or "")
    return f"t.me/{m.group(1).lower()}/{m.group(2)}" if m else None


def material_text(report: dict) -> str:
    """The text the analysis read: post text, OCR (+ the ad's own caption) or speech and frames of a video."""
    return report.get("matn") or (report.get("ocr") or {}).get("matn") or ""


def material_keys(report: dict) -> list[str]:
    """Keys of "the same material": the file (or exact text) sha256, the normalised text, the Telegram post link."""
    keys = []
    d = report.get("dalil") or {}
    if d.get("sha256"):
        keys.append("sha256:" + d["sha256"])
    t = norm_text(material_text(report))
    if len(t) >= MIN_TEXT_KEY:
        keys.append("matn:" + hashlib.sha256(t.encode("utf-8")).hexdigest())
    link = canonical_link(d.get("havola"))
    if link:
        keys.append("havola:" + link)
    return keys


def _head(text: str, n: int = 160) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


class ComplaintDesk:
    """Drafts, complaints and the outbox; every change is saved at once (atomic file replace)."""

    FILES = ("qoralamalar", "shikoyatlar", "xabarlar", "hisob")

    def __init__(self, folder: str | Path, *, min_citizens: int = MIN_CITIZENS, daily_limit: int = DAILY_LIMIT,
                 per_minute: int = MATERIAL_PER_MINUTE, per_day: int = MATERIAL_PER_DAY,
                 llm_daily: int | None = None, clock: Callable[[], dt.datetime] | None = None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.min_citizens = min_citizens
        self.daily_limit = daily_limit
        self.per_minute, self.per_day = per_minute, per_day
        self.llm_daily = citizen_llm_daily() if llm_daily is None else llm_daily
        self.clock = clock or (lambda: dt.datetime.now(dt.timezone.utc))
        self.lock = threading.RLock()
        self.drafts: dict[str, dict] = self._read("qoralamalar")
        self.complaints: dict[str, dict] = self._read("shikoyatlar")
        self.outbox: dict[str, dict] = self._read("xabarlar")
        self.counters: dict[str, Any] = self._read("hisob")  # {"urinishlar": {id: [times]}, "llm": {"kun", "soni"}}

    # storage -----------------------------------------------------------------------------------
    def _read(self, name: str) -> dict[str, dict]:
        path = self.folder / f"{name}.json"
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
        # a broken file is kept aside (not overwritten), the desk starts that part empty
        stamp = self.clock().strftime("%Y%m%d%H%M%S")
        path.replace(path.with_name(f"{name}.buzilgan-{stamp}.json"))
        return {}

    def _save(self, *names: str) -> None:
        for name in names or self.FILES:
            data = {"qoralamalar": self.drafts, "shikoyatlar": self.complaints, "xabarlar": self.outbox,
                    "hisob": self.counters}[name]
            path = self.folder / f"{name}.json"
            tmp = path.with_name(f".{name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, path)

    def _today(self) -> str:
        return self.clock().astimezone(TASHKENT).date().isoformat()

    # protections of the open bot ---------------------------------------------------------------
    def admit(self, telegram_id: int) -> None:
        """Before any analysis: MATERIAL_PER_MINUTE and MATERIAL_PER_DAY per citizen (TooMany -> 429)."""
        now = self.clock().astimezone(dt.timezone.utc)
        today = self._today()
        with self.lock:
            seen = self.counters.setdefault("urinishlar", {})
            for k in list(seen):  # only today's attempts are kept
                seen[k] = [t for t in seen[k] if dt.datetime.fromisoformat(t).astimezone(TASHKENT).date().isoformat()
                           == today]
                if not seen[k]:
                    del seen[k]
            mine = seen.get(str(int(telegram_id)), [])
            if len(mine) >= self.per_day:
                raise TooMany(too_many_text("kun", self.per_day))
            recent = [t for t in mine if (now - dt.datetime.fromisoformat(t)).total_seconds() < 60]
            if len(recent) >= self.per_minute:
                raise TooMany(too_many_text("daqiqa", self.per_minute))
            seen[str(int(telegram_id))] = mine + [now.isoformat(timespec="milliseconds")]
            self._save("hisob")

    def llm_allowed(self) -> bool:
        """May the LLM look at the next citizen's material (ambiguous cases only)? FUQARO_LLM_KUNLIK a day, all
        citizens together."""
        with self.lock:
            c = self.counters.get("llm") or {}
            used = c.get("soni", 0) if c.get("kun") == self._today() else 0
            return used < self.llm_daily

    def count_llm(self, calls: int) -> None:
        if not calls:
            return
        with self.lock:
            c = self.counters.get("llm") or {}
            today = self._today()
            used = c.get("soni", 0) if c.get("kun") == today else 0
            self.counters["llm"] = {"kun": today, "soni": used + int(calls)}
            self._save("hisob")

    # gate --------------------------------------------------------------------------------------
    def submit(self, report: dict | None, citizen: dict, evidence: dict | None = None) -> dict:
        """report: the API's analysis of the citizen's material (force=True; None = it could not be read);
        citizen: {telegram_id, username?}; evidence: {matn?, rasm?} sent together with the material.
        -> the new draft with the gate result (holat, sabab)."""
        report = report or {}
        now = _now(self.clock)
        text = material_text(report)
        draft = {"id": _new_id(), "yaratilgan": now, "yangilangan": now, "kun": self._today(),
                 "fuqaro": {"telegram_id": int(citizen["telegram_id"]),
                            "username": (citizen.get("username") or None)},
                 "hisobot": report.get("id"), "kirish_turi": report.get("kirish_turi"),
                 "daraja": report.get("daraja"), "kategoriya": report.get("kategoriya"),
                 "reklama_ehtimoli": report.get("reklama_ehtimoli"),
                 "reklama_sabab": list(report.get("reklama_ehtimoli_sabab") or [])[:3], "matn_boshi": _head(text),
                 "kalitlar": material_keys(report) if report else [], "dalil": self._evidence(evidence, now),
                 "topilmalar": citizen_findings(report),
                 "holat": None, "sabab": None, "otish_sababi": None, "shikoyat": None}
        with self.lock:
            self.drafts[draft["id"]] = draft  # first: the citizen counts for "MIN_CITIZENS on the same material"
            self._gate(draft, text)
            self._save()
        return draft

    def _stop(self, draft: dict, reason: str) -> dict:
        draft["holat"], draft["sabab"] = "toxtadi", reason
        return draft

    def _gate(self, draft: dict, text: str) -> dict:
        if alnum_count(text) < MIN_CHARS:
            return self._stop(draft, "oqilmadi")
        not_ad = draft["reklama_ehtimoli"] == "reklama_emas"
        # news or an informative post ("Batafsil — daryo.uz") stays "not an ad" even with findings ("Melbet sayti
        # bloklandi"); weak cues (a long text without a price, the model) leave the decision to the rules
        strong = any(str(r).startswith(STRONG_NOT_AD) for r in draft.get("reklama_sabab") or [])
        if not_ad and (strong or draft["daraja"] not in ("QIZIL", "SARIQ")):
            return self._stop(draft, "reklama_emas")
        if draft["daraja"] == "QIZIL" and not not_ad:
            draft["otish_sababi"] = "qizil"
        elif draft["daraja"] in ("SARIQ", "QIZIL"):  # QIZIL that does not look like an ad needs evidence too
            if draft["dalil"]:
                draft["otish_sababi"] = "sariq_dalil"
            elif len(self._citizen_ids(draft["kalitlar"])) >= self.min_citizens:
                draft["otish_sababi"] = "sariq_fuqarolar"
            else:
                return self._stop(draft, "sariq_dalilsiz")
        else:
            return self._stop(draft, "yashil")
        return self._after_level(draft)

    def _after_level(self, draft: dict) -> dict:
        """Steps 4 (the same material) and 5 (daily limit), also after evidence arrives."""
        tid = draft["fuqaro"]["telegram_id"]
        c = self._complaint_for(draft["kalitlar"])
        if c is not None:
            draft["shikoyat"] = c["id"]
            draft["takror_ozi"] = tid in {f["telegram_id"] for f in c["fuqarolar"]} or any(
                d["id"] != draft["id"] and d["fuqaro"]["telegram_id"] == tid and d.get("shikoyat") == c["id"]
                for d in self.drafts.values())
            self._recount(c)
            return self._stop(draft, "takror")
        passed_today = sum(1 for d in self.drafts.values()
                           if d["id"] != draft["id"] and d["fuqaro"]["telegram_id"] == tid
                           and d.get("kun") == draft["kun"] and d.get("holat") in PASSED)
        if passed_today >= self.daily_limit:
            return self._stop(draft, "cheklov")
        draft["holat"], draft["sabab"] = "rozilik_kutilmoqda", None
        return draft

    def _evidence(self, evidence: dict | None, now: str) -> dict | None:
        if not evidence:
            return None
        text = (evidence.get("matn") or "").strip()
        image = evidence.get("rasm")
        if alnum_count(text) < MIN_EVIDENCE_CHARS:
            text = ""
        if not text and not image:
            return None
        return {"matn": text[:2000] or None, "rasm": image or None, "vaqt": now}

    def _citizen_ids(self, keys: list[str]) -> set[int]:
        """Different citizens who sent this material with signs of a violation (any outcome)."""
        ks = set(keys)
        return {d["fuqaro"]["telegram_id"] for d in self.drafts.values()
                if ks and d.get("daraja") in ("QIZIL", "SARIQ") and ks & set(d.get("kalitlar") or [])}

    def _complaint_for(self, keys: list[str]) -> dict | None:
        ks = set(keys)
        found = [c for c in self.complaints.values() if ks and ks & set(c.get("kalitlar") or [])]
        return min(found, key=lambda c: c["yaratilgan"]) if found else None

    def _recount(self, c: dict) -> None:
        c["fuqarolar_soni"] = len(self._citizen_ids(c["kalitlar"]) | {f["telegram_id"] for f in c["fuqarolar"]})
        c["yangilangan"] = _now(self.clock)

    def _draft(self, draft_id: str, telegram_id: int) -> dict:
        d = self.drafts.get(draft_id) if _ID_RE.match(draft_id or "") else None
        if d is None:
            raise NotFound("Murojaat topilmadi")
        if d["fuqaro"]["telegram_id"] != int(telegram_id):
            raise Forbidden("Bu murojaat sizniki emas")
        return d

    def owned(self, draft_id: str, telegram_id: int) -> dict:
        """The draft if it exists and is this citizen's (NotFound, Forbidden otherwise); a copy."""
        with self.lock:
            return json.loads(json.dumps(self._draft(draft_id, telegram_id)))

    def add_evidence(self, draft_id: str, telegram_id: int, evidence: dict) -> dict:
        """Evidence for a SARIQ draft stopped for the lack of it; then steps 4 and 5 run again."""
        with self.lock:
            d = self._draft(draft_id, telegram_id)
            if d["holat"] != "toxtadi" or d["sabab"] != "sariq_dalilsiz":
                raise Conflict("Bu murojaatga dalil qo'shib bo'lmaydi")
            now = _now(self.clock)
            ev = self._evidence(evidence, now)
            if ev is None:
                raise ComplaintError("Dalil juda qisqa: eski narx yoki chek skrinshotini yuboring, yoki reklamani "
                                     "qayerda ko'rganingizni batafsilroq yozing")
            d.update(dalil=ev, otish_sababi="sariq_dalil", holat=None, sabab=None, yangilangan=now)
            self._after_level(d)
            self._save()
            return d

    def consent(self, draft_id: str, telegram_id: int, agree: bool) -> tuple[dict, dict | None]:
        """The citizen's yes or no. Yes: a new complaint (inspectors get a message) or, if the same material got a
        complaint meanwhile, the citizen joins it."""
        with self.lock:
            d = self._draft(draft_id, telegram_id)
            if d["holat"] != "rozilik_kutilmoqda":
                raise Conflict("Bu so'rovga allaqachon javob berilgan")
            now = _now(self.clock)
            d["yangilangan"] = now
            if not agree:
                d["holat"] = "rozilik_berilmadi"
                self._save("qoralamalar")
                return d, None
            c = self._complaint_for(d["kalitlar"])
            new = c is None
            if new:
                c = {"id": _new_id(), "holat": "yangi", "yaratilgan": now, "yangilangan": now, "manba": "fuqaro",
                     "hisobot": d["hisobot"], "daraja": d["daraja"], "kategoriya": d["kategoriya"],
                     "kirish_turi": d["kirish_turi"], "matn_boshi": d["matn_boshi"],
                     "otish_sababi": d["otish_sababi"], "kalitlar": list(d["kalitlar"]), "fuqarolar": [],
                     "fuqarolar_soni": 0, "dalillar": [], "qaror": None, "qarorlar": []}
                self.complaints[c["id"]] = c
            if d["fuqaro"]["telegram_id"] not in {f["telegram_id"] for f in c["fuqarolar"]}:
                c["fuqarolar"].append({**d["fuqaro"], "vaqt": now, "qoralama": d["id"]})
            if d["dalil"]:
                c["dalillar"].append({**d["dalil"], "qoralama": d["id"]})
            c["kalitlar"] = sorted(set(c["kalitlar"]) | set(d["kalitlar"]))
            self._recount(c)
            d["holat"], d["shikoyat"] = "yuborildi", c["id"]
            if new:
                self._message("inspektor", None, self._new_complaint_text(c), c, "yangi_shikoyat")
            self._save()
            return d, c

    # staff ---------------------------------------------------------------------------------------
    def get(self, complaint_id: str) -> dict | None:
        with self.lock:
            c = self.complaints.get(complaint_id) if _ID_RE.match(complaint_id or "") else None
            return json.loads(json.dumps(c)) if c else None

    def decide(self, complaint_id: str, verdict: str, comment: str | None = None, who: str | None = None) -> dict:
        state = VERDICTS.get((verdict or "").strip().lower())
        if state is None:
            raise ComplaintError("qaror: tasdiqlash | rad_etish")
        with self.lock:
            c = self.complaints.get(complaint_id) if _ID_RE.match(complaint_id or "") else None
            if c is None:
                raise NotFound("Shikoyat topilmadi")
            now = _now(self.clock)
            item = {"qaror": state, "izoh": comment or None, "kim": who or None, "vaqt": now}
            c.update(holat=state, qaror=item, yangilangan=now)
            c.setdefault("qarorlar", []).append(item)
            for f in c["fuqarolar"]:  # only citizens who agreed to send it in their name hear back
                self._message("fuqaro", f["telegram_id"], MESSAGES[state].format(shikoyat=c["id"]), c, "qaror")
            self._save("shikoyatlar", "xabarlar")
            return json.loads(json.dumps(c))

    @staticmethod
    def _row(c: dict) -> dict:
        return {k: c.get(k) for k in ("id", "holat", "yaratilgan", "yangilangan", "daraja", "kategoriya",
                                      "kirish_turi", "matn_boshi", "fuqarolar_soni", "otish_sababi", "hisobot",
                                      "qaror")} | {"dalil_bor": bool(c.get("dalillar"))}

    def queue(self, *, holat: str | None = None, daraja: str | None = None, limit: int = 50,
              offset: int = 0) -> dict:
        """The staff queue: QIZIL first, then more citizens, then the newest."""
        with self.lock:
            rows = [self._row(c) for c in self.complaints.values()
                    if (holat is None or c["holat"] == holat) and (daraja is None or c["daraja"] == daraja)]
        rows.sort(key=lambda r: r["yaratilgan"] or "", reverse=True)
        rows.sort(key=lambda r: (r["daraja"] != "QIZIL", -(r["fuqarolar_soni"] or 0)))
        return {"jami": len(rows), "limit": limit, "offset": offset, "shikoyatlar": rows[offset:offset + limit]}

    def stats(self) -> dict:
        """For the pitch: how much junk the gate kept away from the staff."""
        with self.lock:
            drafts = list(self.drafts.values())
            states = Counter(c["holat"] for c in self.complaints.values())
            n_complaints = len(self.complaints)
            llm = self.counters.get("llm") or {}
            llm_today = llm.get("soni", 0) if llm.get("kun") == self._today() else 0
        stopped = [d for d in drafts if d["holat"] == "toxtadi"]
        reasons = Counter(d["sabab"] for d in stopped)
        decided = states["tasdiqlangan"] + states["rad_etilgan"]
        return {
            "kelgan": len(drafts),
            "darvozada_toxtagan": {"jami": len(stopped),
                                   "ulushi": round(len(stopped) / len(drafts), 3) if drafts else None,
                                   "sabablar": {r: reasons[r] for r in REASONS}},
            "darvozadan_otgan": sum(1 for d in drafts if d["holat"] in PASSED),
            "rozilik": {"kutilmoqda": sum(1 for d in drafts if d["holat"] == "rozilik_kutilmoqda"),
                        "berildi": sum(1 for d in drafts if d["holat"] == "yuborildi"),
                        "berilmadi": sum(1 for d in drafts if d["holat"] == "rozilik_berilmadi")},
            "xodimga_yetgan": n_complaints,
            "holat": {s: states[s] for s in STATES},
            "tasdiqlangan": states["tasdiqlangan"],
            "rad_etilgan": states["rad_etilgan"],
            "xodim_rad_etgan_ulushi": round(states["rad_etilgan"] / decided, 3) if decided else None,
            "fuqaro_llm": {"bugun": llm_today, "kunlik_chegara": self.llm_daily},
        }

    # outbox (read by the Telegram bot) ----------------------------------------------------------
    def _message(self, to: str, telegram_id: int | None, text: str, c: dict, kind: str) -> None:
        mid = _new_id()
        self.outbox[mid] = {"id": mid, "kimga": to, "telegram_id": telegram_id, "matn": text, "turi": kind,
                            "shikoyat": c["id"], "hisobot": c.get("hisobot"), "yaratilgan": _now(self.clock),
                            "yuborildi": None}

    @staticmethod
    def _new_complaint_text(c: dict) -> str:
        category = (c.get("kategoriya") or "boshqa").replace("_", " ")
        lines = [f"📨 Yangi fuqaro shikoyati #{c['id']}", f"{LEVEL_SIGNS.get(c['daraja'], c['daraja'])} · {category}"]
        if c.get("matn_boshi"):
            lines.append(f"«{c['matn_boshi']}»")
        lines.append(f"Shikoyat qilgan fuqarolar: {c['fuqarolar_soni']}")
        ev = next((e for e in c.get("dalillar") or [] if e.get("matn")), None)
        if ev:
            lines.append(f"Fuqaro dalili: «{_head(ev['matn'], 200)}»")
        elif c.get("dalillar"):
            lines.append("Fuqaro dalili: skrinshot")
        return "\n".join(lines)

    def pending(self, limit: int = 50) -> list[dict]:
        with self.lock:
            rows = [dict(m) for m in self.outbox.values() if not m.get("yuborildi")]
        return sorted(rows, key=lambda m: m["yaratilgan"])[:limit]

    def ack(self, message_id: str) -> bool:
        with self.lock:
            m = self.outbox.get(message_id) if _ID_RE.match(message_id or "") else None
            if m is None:
                return False
            m["yuborildi"] = m.get("yuborildi") or _now(self.clock)
            self._save("xabarlar")
            return True

    # the citizen's view (no report, articles or sanctions) ----------------------------------------
    def citizen_view(self, draft: dict, titles: dict[str, str] | None = None) -> dict:
        reason, state = draft.get("sabab"), draft.get("holat")
        cat = draft.get("kategoriya")
        cat_title = (titles or {}).get(cat or "") or (cat or "boshqa").replace("_", " ")
        with self.lock:
            c = self.complaints.get(draft.get("shikoyat") or "")
            count = c.get("fuqarolar_soni") if c else None
        if state == "toxtadi" and reason == "takror":
            text = MESSAGES["takror_ozi"] if draft.get("takror_ozi") else MESSAGES["takror"].format(n=count or 1)
        elif state == "toxtadi" and reason == "cheklov":
            text = MESSAGES["cheklov"].format(limit=self.daily_limit)
        elif state == "toxtadi":
            text = MESSAGES.get(reason or "", MESSAGES["yashil"])
        elif state == "rozilik_kutilmoqda":
            found = "qoidabuzarlik belgilarini" if draft.get("daraja") == "QIZIL" else "qoidabuzarlik ehtimolini"
            text = MESSAGES["rozilik"].format(topildi=found, kategoriya=cat_title)
        elif state == "yuborildi":
            text = MESSAGES["yuborildi"].format(shikoyat=draft.get("shikoyat"))
        else:
            text = MESSAGES["rozilik_berilmadi"]
        info = citizen_info(draft) if (state in ("rozilik_kutilmoqda", "yuborildi")
                                       or reason in ("sariq_dalilsiz", "takror")) else ""
        return {"qoralama": draft["id"], "holat": state, "sabab": reason, "xabar": text, "malumot": info,
                "daraja": draft.get("daraja"), "kategoriya": cat, "kategoriya_nomi": cat_title,
                "shikoyat": draft.get("shikoyat"), "fuqarolar_soni": count,
                "dalil_kerak": state == "toxtadi" and reason == "sariq_dalilsiz"}


# What may happen to a citizen who trusts such an ad (general consumer advice by category, not a legal citation).
CITIZEN_RISKS = {
    "qimor": "Onlayn kazino va bukmekerlarga kiritilgan pulni qaytarib olish deyarli imkonsiz. Karta ma'lumotlaringiz "
             "firibgarlar qo'liga tushishi va qimorga qaramlik paydo bo'lishi mumkin.",
    "investitsiya_kripto": "\"Kafolatlangan daromad\" va'dasi moliyaviy piramida yoki firibgarlik belgisi bo'lishi "
                           "mumkin. Pul o'tkazishdan oldin kompaniyaning litsenziyasini tekshiring.",
    "moliya_kredit": "Foiz stavkasi, to'liq qiymati va muddati ochiq aytilmagan kredit yoki muddatli to'lov "
                     "kutilganidan qimmatga tushishi mumkin. Imzolashdan oldin barcha shartlarni yozma so'rang.",
    "dori": "Davolashni va'da qiluvchi reklamaga ishonib dori ichish sog'lig'ingizga zarar berishi yoki haqiqiy "
            "davolanishni kechiktirishi mumkin. Shifokor bilan maslahatlashing.",
    "bfq": "Biologik faol qo'shimcha dori emas: kasallikni davolamaydi. Unga ishonib davolanishni kechiktirmang, "
           "shifokor bilan maslahatlashing.",
    "xalq_tabobati": "Xalq tabobati vositasi kasallikni davolashi isbotlanmagan bo'lishi mumkin. Davolanishni "
                     "kechiktirmang, shifokor bilan maslahatlashing.",
    "tamaki_vape": "Tamaki va vape mahsulotlari sog'liq uchun zararli, ularning reklamasi qonun bilan cheklangan.",
    "alkogol": "Alkogol sog'liq uchun zararli, uning reklamasi qonun bilan cheklangan.",
    "energetik": "Energetik ichimliklar yurak va asab tizimiga zarar berishi mumkin, ayniqsa bolalar uchun.",
    "aksiya_konkurs": "Shartlari, muddati va tashkilotchisi e'lon qilinmagan konkurs firibgarlik bo'lishi mumkin. "
                      "Shaxsiy ma'lumot, karta raqami yoki \"yetkazish to'lovi\" so'ralsa, bermang.",
    "kochmas_mulk_avto": "Oldindan to'lov qilishdan oldin hujjatlarni va sotuvchini tekshiring.",
}
DEFAULT_RISK = ("Reklamadagi va'dalarga darhol ishonmang: narx, shartlar va sotuvchini tekshiring, oldindan pul "
                "o'tkazmang.")
CITIZEN_RIGHTS = (
    "🛡 Huquqlaringiz:\n"
    "• Qoidabuzar reklama haqida shikoyat qilishingiz mumkin: shikoyat roziligingiz bilan qo'mita xodimiga "
    "yuboriladi, qaror haqida sizga xabar beriladi. Telefon raqamingiz so'ralmaydi.\n"
    "• Reklamaning aylanishi sohasidagi nizolar qonunchilikda belgilangan tartibda hal etiladi, qonunni buzganlikda "
    "aybdor shaxslar javobgar bo'ladi (\"Reklama to'g'risida\"gi Qonun, 48 va 49-moddalar).")


def citizen_findings(report: dict | None, limit: int = 3) -> list[dict[str, Any]]:
    """Up to 3 findings for the citizen: name, level and the law articles with their titles (from the report's
    citations, which come from data/law). No quotes, no sanctions."""
    out = []
    for f in sorted((report or {}).get("topilmalar") or [], key=lambda f: f.get("daraja") != "QIZIL")[:limit]:
        titles = {c.get("modda"): c.get("modda_nomi") for c in f.get("iqtiboslar") or [] if c.get("modda")}
        out.append({"nomi": f.get("nomi"), "daraja": f.get("daraja"),
                    "moddalar": [{"modda": m, "nomi": titles.get(m)} for m in f.get("moddalar") or []]})
    return out


def citizen_info(draft: dict) -> str:
    """What was found, the risk of trusting the ad and the citizen's rights (shown under the gate's answer)."""
    parts = []
    found = draft.get("topilmalar") or []
    if found:
        lines = ["🔎 Reklamada topilgan belgilar:"]
        for f in found:
            arts = "; ".join(f"{a['modda']}-modda" + (f" «{a['nomi']}»" if a.get("nomi") else "")
                             for a in f.get("moddalar") or [])
            lines.append(f"• {f.get('nomi')}" + (f" ({arts})" if arts else ""))
        parts.append("\n".join(lines))
    parts.append("⚠️ Ehtiyot bo'ling: " + CITIZEN_RISKS.get(draft.get("kategoriya") or "", DEFAULT_RISK))
    parts.append(CITIZEN_RIGHTS)
    parts.append("Bu yuridik xulosa emas: yakuniy qarorni qo'mita xodimi qabul qiladi.")
    return "\n\n".join(parts)


def summary_findings(report: dict | None) -> list[dict[str, Any]]:
    """The staff view of a complaint gets the names of its findings (the full report: /api/reports/{id})."""
    return [{"qoida_id": f.get("qoida_id"), "nomi": f.get("nomi"), "daraja": f.get("daraja")}
            for f in (report or {}).get("topilmalar") or []]
