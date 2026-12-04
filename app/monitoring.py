"""Channel monitor (Telegram and Instagram): new posts -> cheap filter -> existing analysis -> inspector queue.

Instagram: only the official Graph API, Business Discovery (IG_USER_ID, IG_ACCESS_TOKEN, IG_AKKAUNTLAR), or
DEMO_INSTAGRAM=<folder> with saved posts. A video with media_url goes to the video pipeline; without it (the API
omits it for some videos) the caption and thumbnail are checked and the alert says "video qo'lda yuklansin".
Media download: 3 attempts (2 s, 5 s waits), 120 s timeout; every failed attempt's reason goes to the post log, the
monitor status and the alert (yuklash_xatosi). Each registry source has a speech language (til: uz | ru | aralash)
for the video ASR.
No scraping libraries. The filter, the seen ids and the queue are shared with Telegram.

Telegram sources (in this order, the first that works):
  1. Telethon (TG_API_ID, TG_API_HASH and a logged-in session file; login once: scripts/tg_login.py);
  2. the public web preview t.me/s/<kanal> (app/telegram.py, no account);
  3. demo: DEMO_KANAL=<folder> with postlar.json; one post comes out per poll as a "new post"
     (for the demo when the internet or the account does not work). DEMO_KANAL replaces 1 and 2.

Every post id is remembered per channel (seen.json): a post is never analysed twice, also after a restart.
The filter (no LLM) keeps posts with commercial signals (uz/ru keywords, a link, a phone number, or media without
text). The reason is stored for every post, also for the ones it drops (postlar.jsonl).
Analysis uses the existing pipelines: Service.analyze_text / analyze_image / analyze_video (video <= 10 minutes).
QIZIL and SARIQ results become alerts for the inspector queue (GET /api/monitoring/alerts, QIZIL first).

Settings (.env): TG_KANALLAR (comma separated), KUZATUV_DAQIQA (poll interval, minutes, may be fractional),
KUZATUV_LIMIT (posts per channel per poll), TG_API_ID, TG_API_HASH, TG_SESSION, DEMO_KANAL, KUZATUV (0 = off).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from .law import ROOT

LEVEL_ORDER = {"QIZIL": 0, "SARIQ": 1, "YASHIL": 2}
NOT_COUNTED = ("rad_etilgan", "bekor_qilindi")  # app/stats.NOT_COUNTED: "Asossiz" / cancelled, in no count
STATES = ("yangi", "korilmoqda", "tasdiqlangan", "rad_etilgan")
VIDEO_MAX_S = 600.0


def post_classification(t: dict) -> dict:
    """The classification stored in a report's dalil: type, form, advertiser, reason, and the model's original
    answer when a rule (brand account) changed it."""
    return {k: t.get(k) for k in ("turi", "reklama_shakli", "reklama_beruvchi", "belgi_bor", "sabab", "manba",
                                  "llm_asl", "brend_qoidasi") if t.get(k) is not None}


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def channels_from_env() -> list[str]:
    from .telegram import CHANNEL_RE

    out = []
    for raw in re.split(r"[,\s]+", _env("TG_KANALLAR")):
        name = raw.strip().lstrip("@").removeprefix("https://t.me/").removeprefix("t.me/").strip("/")
        if name and CHANNEL_RE.match(name) and name not in out:
            out.append(name)
    return out


# --------------------------------------------------------------------------------------------
# Cheap filter (no LLM)
# --------------------------------------------------------------------------------------------

KEYWORDS = {
    "narx": ["narx", "narxi", "so'm", "som", "сўм", "сум", "цена", "стоимость", "руб", "$"],
    "chegirma": ["chegirma", "aksiya", "skidka", "скидк", "акция", "распродаж", "bonus", "бонус", "sovg'a", "подарок",
                 "bepul", "бесплатно", "-%", "%"],
    "promokod": ["promokod", "promo kod", "промокод", "kupon", "купон"],
    "buyurtma": ["buyurtma", "zakaz", "заказ", "sotib oling", "sotuvda", "sotiladi", "купить", "купите", "доставка",
                 "yetkazib", "dostavka", "oformit", "оформ", "kredit", "кредит", "muddatli", "рассрочк", "bo'lib to'lash"],
    "havola": ["havola", "ssilka", "ссылк", "link in bio", "linkda", "tavsifda", "описани", "bio"],
}
PHONE_RE = re.compile(r"(?:\+?998[\s\-()]*\d{2}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2})|(?:\b\d{2}[\s\-]\d{3}[\s\-]\d{2}[\s\-]\d{2}\b)")
LINK_RE = re.compile(r"(?:https?://|www\.|\bt\.me/|@[A-Za-z0-9_]{4,}bot\b)", re.I)


def _fold(text: str) -> str:
    from .normalize import unify_apostrophes

    return unify_apostrophes(text or "").lower()


def triage(text: str, has_image: bool = False, has_video: bool = False) -> tuple[bool, list[str]]:
    """-> (to full analysis?, reasons). Passes on any commercial signal, or on media without text (OCR/ASR decide)."""
    t = _fold(text)
    reasons = []
    for group, words in KEYWORDS.items():
        hit = next((w for w in words if w in t and (w not in ("%", "$", "som") or re.search(
            r"\d\s*%|\$\s*\d|\d\s*\$|\d\s*som\b", t))), None)
        if hit:
            reasons.append(f"kalit so'z ({group}): {hit}")
    if PHONE_RE.search(text or ""):
        reasons.append("telefon raqami")
    if LINK_RE.search(text or ""):
        reasons.append("havola")
    if (has_image or has_video) and len(t.strip()) < 40:
        reasons.append("matnsiz " + ("video" if has_video else "rasm") + ": OCR/ASR bilan tekshiriladi")
    return bool(reasons), reasons or ["tijoriy belgi yo'q (narx, chegirma, promokod, buyurtma, havola, telefon)"]


# --------------------------------------------------------------------------------------------
# Sources. A post: {kanal, id, sana, matn, havola, korishlar, rasm: bytes|None, rasm_ext, video: bytes|None,
#                    video_ext, video_s, video_url, kanal_nomi}
# --------------------------------------------------------------------------------------------

class SourceError(RuntimeError):
    pass


class IgRateLimited(SourceError):
    """Instagram Graph API rate limit (code 4 / 17 / 32 / 613, HTTP 429 or usage at 100%): nothing is wrong with the
    source, the shared limiter waits (exponential back-off) and the next poll tries again."""

    def __init__(self, message: str, until: float):
        super().__init__(message)
        self.until = until


# Meta's rate-limit codes: 4 app, 17 user, 32 page, 613 custom, 80001/80002 the Instagram business-use-case limits.
# Only these (or HTTP 429) start a backoff; any other error (token, missing account, 5xx) never does.
RATE_LIMIT_CODES = (4, 17, 32, 613, 80001, 80002)


class IgLimiter:
    """ONE limiter for every Instagram Graph API call of the process (monitor, profile, reach, bulk and link checks):
    - reads X-App-Usage / X-Business-Use-Case-Usage after each call (call_count, total_time, total_cputime, %);
    - spaces the calls by that usage (0 s under 50 %, 1 s under 75 %, 3 s under 90 %, 10 s above);
    - after a rate-limit error blocks every call for an exponentially growing time (or the time Meta gives in
      estimated_time_to_regain_access); while blocked no request is sent, so the quota is not burnt again;
    - slow_factor(): the monitor stretches its interval when the usage is above 80 %."""

    BACKOFF_S = (60, 120, 300, 600, 1200, 1800, 3600)
    CLEAR_BELOW = 80  # a successful answer with the usage under this lifts an active backoff at once
    LOG_SIZE = 20

    def __init__(self, clock=time.time, sleep=time.sleep):
        self.lock = threading.Lock()
        self.clock, self.sleep = clock, sleep
        self.usage: dict[str, Any] = {}
        self.blocked_until = 0.0
        self.strikes = 0
        self.last_call = 0.0
        self.last_error: str | None = None
        self.log: list[dict] = []  # the last LOG_SIZE requests: time, path, result
        self.path: Path | None = None  # monitoring/ig_cheklov.json (attach): the backoff survives a restart

    # -- persistence: a restart neither forgets an active backoff nor keeps an expired one --
    def attach(self, path: Path) -> dict:
        """Load the saved state; an expired backoff is dropped (strikes reset). -> what was found."""
        with self.lock:
            self.path = Path(path)
            found = {"fayl": str(self.path), "bor": self.path.exists(), "eskirgan_ochirildi": False}
            if self.path.exists():
                try:
                    d = json.loads(self.path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    d = {}
                until = float(d.get("blocked_until") or 0)
                if until > self.clock():
                    self.blocked_until, self.strikes = until, int(d.get("strikes") or 0)
                    self.last_error = d.get("last_error")
                else:
                    found["eskirgan_ochirildi"] = until > 0
                    self.blocked_until, self.strikes, self.last_error = 0.0, 0, None
                self.usage = d.get("usage") or {}
                self.log = list(d.get("log") or [])[-self.LOG_SIZE:]
            self._persist()
            return found

    def _persist(self) -> None:
        if self.path is None:
            return
        try:
            from .atomic import write_text

            if not self.path.parent.exists():  # a removed folder (a finished test) is not created again
                return
            write_text(self.path, json.dumps({"blocked_until": self.blocked_until, "strikes": self.strikes,
                                              "last_error": self.last_error, "usage": self.usage,
                                              "log": self.log[-self.LOG_SIZE:], "saqlandi": _now()},
                                             ensure_ascii=False))
        except OSError:
            pass

    def note(self, path: str, result: str, http: int | None = None, code: Any = None, ms: float | None = None) -> None:
        with self.lock:
            self.log = (self.log + [{"vaqt": _now(), "yol": path, "natija": result, "http": http, "kod": code,
                                     "ms": None if ms is None else round(ms)}])[-self.LOG_SIZE:]

    def reset(self) -> dict:
        """Admin: "Cheklovni tiklash". -> the state before (for the audit log)."""
        with self.lock:
            before = {"blocked_until": self.blocked_until, "strikes": self.strikes, "last_error": self.last_error}
            self.blocked_until, self.strikes, self.last_error = 0.0, 0, None
            self._persist()
            return before

    def percent(self) -> int:
        return self._percent()

    def _percent(self) -> int:
        vals = [v for k, v in (self.usage.get("app") or {}).items() if isinstance(v, (int, float))]
        for entries in (self.usage.get("buc") or {}).values():
            for e in entries if isinstance(entries, list) else [entries]:
                vals += [e.get(k) for k in ("call_count", "total_time", "total_cputime") if isinstance(e.get(k), (int, float))]
        return int(max(vals)) if vals else 0

    def spacing(self) -> float:
        pct = self.percent()
        return 0.0 if pct < 50 else 1.0 if pct < 75 else 3.0 if pct < 90 else 10.0

    def slow_factor(self) -> float:
        pct = self.percent()
        return 1.0 if pct <= 80 else 2.0 if pct < 95 else 4.0

    def before(self, wait: bool = True, force: bool = False) -> None:
        with self.lock:
            now = self.clock()
            if self.blocked_until > now and not force:
                self.log = (self.log + [{"vaqt": _now(), "yol": "-", "natija": "yuborilmadi: cheklov kutilmoqda",
                                         "http": None, "kod": None, "ms": None}])[-self.LOG_SIZE:]
                raise IgRateLimited(f"Instagram API chegarasi: {self.blocked_until - now:.0f} s dan keyin qayta urinadi",
                                    self.blocked_until)
            gap = self.spacing() - (now - self.last_call)
        if gap > 0 and wait:
            self.sleep(gap)
        with self.lock:
            self.last_call = self.clock()

    def after(self, headers: Any, limited: bool, message: str | None = None) -> None:
        regain_min = 0
        with self.lock:
            for key, name in (("app", "x-app-usage"), ("buc", "x-business-use-case-usage")):
                raw = None
                try:
                    raw = headers.get(name) if headers is not None else None
                except Exception:  # noqa: BLE001 - a mock without headers
                    raw = None
                if raw:
                    try:
                        self.usage[key] = json.loads(raw)
                    except (ValueError, TypeError):
                        pass
            for entries in (self.usage.get("buc") or {}).values():
                for e in entries if isinstance(entries, list) else [entries]:
                    regain_min = max(regain_min, int(e.get("estimated_time_to_regain_access") or 0))
            if limited:
                wait = max(self.BACKOFF_S[min(self.strikes, len(self.BACKOFF_S) - 1)], regain_min * 60)
                self.strikes += 1
                self.blocked_until = self.clock() + wait
                self.last_error = message
            else:
                self.strikes = 0
                self.last_error = None
                # a successful answer proves the API answers again: under CLEAR_BELOW % the backoff is lifted at once
                # (before: only an already expired one, so a live answer left the monitor "waiting" for up to an hour)
                if self.blocked_until < self.clock() or self._percent() < self.CLEAR_BELOW:
                    self.blocked_until = 0.0
            self._persist()

    def status(self) -> dict:
        now = self.clock()
        until = self.blocked_until if self.blocked_until > now else None
        return {"foiz": self.percent(), "cheklangan": until is not None,
                "keyingi_urinish": dt.datetime.fromtimestamp(until, dt.timezone.utc).isoformat(timespec="seconds")
                if until else None, "urinishlar": self.strikes, "sabab": self.last_error,
                "sekinlashuv": self.slow_factor(), "ilova_sarfi": self.usage.get("app"),
                "biznes_sarfi": self.usage.get("buc"),
                "saqlanadi": str(self.path) if self.path else "xotira (fayl biriktirilmagan)",
                "oxirgi_sorovlar": list(reversed(self.log))}


IG_LIMITER = IgLimiter()


def _ig_path(fields: str) -> str:
    """A short, token-free name of a Graph API call: "business_discovery(1x_uzbekistan){media...}"."""
    m = re.match(r"business_discovery\.username\(([^)]*)\)\{(\w+)", fields or "")
    return f"business_discovery({m.group(1)}).{m.group(2)}" if m else (fields or "")[:60]


def error_card(raw: str | None) -> dict | None:
    """The table's error: {"qisqa", "daraja": vaqtinchalik | admin, "tur", "vaqt" (UTC, shown local), "toliq",
    "holat"}. A rate-limited source is "kutilmoqda (API chegarasi)", not an error."""
    if not raw:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2}T\S+)\s+(.*)", raw, re.S)
    when, text = (m.group(1), m.group(2)) if m else (None, raw)
    c = classify_error(text) or {}
    return {**c, "vaqt": when, "toliq": text,
            "holat": "kutilmoqda (API chegarasi)" if c.get("tur") == "chegara" else "xato"}


def classify_error(text: str | None) -> dict | None:
    """A source's last error for the table: a short, plain reason; "vaqtinchalik" (yellow, retried by itself) or
    "admin" (red, someone has to act)."""
    if not text:
        return None
    t = text.lower()
    if any(x in t for x in ("igratelimited", "chegara", "request limit", "kod 4)", "kod 17)", "kod 32)", "kod 613)",
                            "429", "rate limit", "cheklovi")):
        return {"tur": "chegara", "qisqa": "Instagram so'rov chegarasi — avtomatik qayta urinadi", "daraja": "vaqtinchalik"}
    if any(x in t for x in ("kod 190)", "token", "oauthexception: error validating", "session has expired")):
        return {"tur": "token", "qisqa": "Token muddati tugagan — admin yangilashi kerak", "daraja": "admin"}
    if any(x in t for x in ("ignotbusiness", "kod 110)", "invalid user", "topilmadi", "does not exist",
                            "business yoki creator")):
        return {"tur": "topilmadi", "qisqa": "Akkaunt topilmadi", "daraja": "admin"}
    if any(x in t for x in ("ulanib bo'lmadi", "connect", "timeout", "network", "tarmoq", "yuklanmadi")):
        return {"tur": "tarmoq", "qisqa": "Tarmoq xatosi — avtomatik qayta urinadi", "daraja": "vaqtinchalik"}
    return {"tur": "boshqa", "qisqa": "Tekshirishda xato", "daraja": "vaqtinchalik"}


class IgNotBusiness(SourceError):
    pass


IG_NOT_BUSINESS = "Bu akkaunt Business/Creator emas, API orqali kuzatib bo'lmaydi"
TASNIF_KEYS = ("turi", "reklama_shakli", "reklama_beruvchi", "belgi_bor", "dalil", "sabab", "ishonch", "belgilar",
               "manba", "manba_turi", "muammolar", "tijoriy_dalil", "llm_turi", "llm_asl", "brend_qoidasi",
               "oldingi_turi", "arzon_tekshiruv")
NATIVE = "yashirin_reklama_ehtimoli"  # app/native_ad.CATEGORY: a likely hidden ad, the payment fact is not established


LIST_KEYS = ("dalil", "belgilar", "tijoriy_dalil")


def _tasnif_card(t: dict) -> dict:
    """The alert's classification: every key present, the list fields as lists (a classification made by a rule
    re-evaluation has only some of them; the card must not meet null where it expects a list)."""
    out = {k: t.get(k) for k in TASNIF_KEYS + ("inspektor_turi",)}
    for k in LIST_KEYS:
        out[k] = list(out.get(k) or [])
    return out


def _effective_report(alert: dict, rep: dict) -> dict:
    """An alert re-evaluated without the LLM (app/reevaluate): the findings that still stand, the level from them.
    The card and every count use this; the report file itself is kept as it was (history)."""
    dropped = set((alert.get("qayta_baholash") or {}).get("olib_tashlandi") or [])
    if not dropped:
        return rep
    kept = [f for f in rep.get("topilmalar", []) if f["qoida_id"] not in dropped]
    return {**rep, "topilmalar": kept,
            "daraja": min((f["daraja"] for f in kept), key=lambda d: LEVEL_ORDER.get(d, 3), default="YASHIL")}


def likely_hidden_ad(report: dict) -> bool:
    return (report.get("yashirin_reklama") or {}).get("xulosa") == NATIVE


def refresh_native(tasnif: dict, report: dict) -> dict:
    """A likely hidden ad's classification again from a newer report (after a re-analysis): brand and reason."""
    t = dict(tasnif)
    t["turi"] = "noaniq"
    out = to_native(t, report)
    if (report.get("yashirin_reklama") or {}).get("brend"):
        out["reklama_beruvchi"] = report["yashirin_reklama"]["brend"]
    return out


def to_native(tasnif: dict, report: dict) -> dict:
    """A "noaniq" classification after the native-integration check: the new type, its reason from the signals, the
    model's own answer kept (so the card does not say "no commercial evidence, no alert" next to an alert)."""
    n = report.get("yashirin_reklama") or {}
    codes = ", ".join(s["kod"] for s in n.get("belgilar") or [] if s.get("bor"))
    tasnif.update({"turi": NATIVE, "oldingi_turi": "noaniq",
                   "llm_asl": tasnif.get("llm_asl") or {"turi": "noaniq", "sabab": tasnif.get("sabab")},
                   "reklama_beruvchi": n.get("brend") or tasnif.get("reklama_beruvchi"),
                   "sabab": f"Native integratsiya: {n.get('soni')} ta belgi tasdiqlandi ({codes})"
                            + (f", brend {n['brend']}" if n.get("brend") else "")
                            + ". To'lov fakti aniqlanmagan: daraja va jarima yo'q."})
    return tasnif
POSTS_FILE = "tasnif_postlar.jsonl"  # oddiy and noaniq posts (no alert), the inspector can change their type


def post_key(platform: str, kanal: str, post_id: Any) -> str:
    return f"{'tg' if platform == 'telegram' else 'ig'}-{kanal}/{post_id}"


VIDEO_QOLDA_API = "Instagram API video faylini bermadi: caption va muqova tekshirildi, video qo'lda yuklansin"
VIDEO_QOLDA_XATO = "Video 3 urinishda yuklanmadi: caption va muqova tekshirildi, video qo'lda yuklansin"


class WebSource:
    """t.me/s/<kanal> (public channels, no account)."""
    name = "web"

    def __init__(self, limit: int = 20):
        self.limit = limit

    def fetch(self, channel: str, after_id: int) -> list[dict]:
        from . import telegram

        posts = telegram.fetch_recent(channel, self.limit)
        out = []
        for p in sorted(posts, key=lambda x: x["id"]):
            if p["id"] <= after_id:
                continue
            out.append({"kanal": channel, "id": p["id"], "sana": p.get("sana") or _now(), "matn": p.get("matn") or "",
                        "havola": p.get("havola"), "korishlar": p.get("korishlar"),
                        "rasm_url": (p.get("rasm_urllar") or [None])[0], "video_url": p.get("video_url"),
                        "video_s": p.get("video_s"), "video_bor": bool(p.get("video")),
                        "media_korinmaydi": bool(p.get("media_korinmaydi"))})
        return out

    def load_media(self, post: dict) -> None:
        from . import telegram

        if post.get("video_url") and (post.get("video_s") or 0) <= VIDEO_MAX_S:
            post["video"], post["video_ext"] = telegram.download_video(post["video_url"]), ".mp4"
        if post.get("rasm_url") and not post.get("video"):
            img = telegram.download_image(post["rasm_url"])
            if img:
                post["rasm"], post["rasm_ext"] = img, ".png" if img[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"


class TelethonSource:
    """A logged-in Telegram account (Telethon). Raises SourceError if not configured or not logged in."""
    name = "telethon"

    def __init__(self, api_id: str, api_hash: str, session: str, limit: int = 20):
        if not api_id or not api_hash:
            raise SourceError("TG_API_ID / TG_API_HASH yo'q")
        if not Path(session + ".session").exists() and not Path(session).exists():
            raise SourceError(f"Telethon sessiyasi yo'q ({session}.session): scripts/tg_login.py bilan bir marta kiring")
        self.api_id, self.api_hash, self.session, self.limit = int(api_id), api_hash, session, limit
        self.titles: dict[str, str] = {}
        self._run(self._check())

    def _run(self, coro):
        import asyncio

        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()

    def _client(self):
        from telethon import TelegramClient

        return TelegramClient(self.session, self.api_id, self.api_hash)

    async def _check(self):
        c = self._client()
        await c.connect()
        try:
            if not await c.is_user_authorized():
                raise SourceError("Telethon sessiyasi tasdiqlanmagan: scripts/tg_login.py bilan qayta kiring")
        finally:
            await c.disconnect()

    async def _fetch(self, channel: str, after_id: int) -> list[dict]:
        c = self._client()
        await c.connect()
        out = []
        try:
            ent = await c.get_entity(channel)
            self.titles[channel] = getattr(ent, "title", None) or channel
            msgs = await c.get_messages(ent, limit=self.limit, min_id=after_id)
            for m in sorted(msgs, key=lambda x: x.id):
                post = {"kanal": channel, "id": m.id, "sana": m.date.isoformat() if m.date else _now(),
                        "matn": m.message or "", "havola": f"https://t.me/{channel}/{m.id}",
                        "korishlar": getattr(m, "views", None), "kanal_nomi": self.titles[channel]}
                if m.video or m.gif:
                    dur = next((getattr(a, "duration", None) for a in (m.document.attributes or [])
                                if hasattr(a, "duration")), None) if m.document else None
                    post["video_bor"], post["video_s"] = True, float(dur) if dur else None
                    size = getattr(m.document, "size", 0) or 0
                    if (dur is None or dur <= VIDEO_MAX_S) and size <= 100 * 1024 * 1024:
                        post["video"], post["video_ext"] = await m.download_media(file=bytes), ".mp4"
                elif m.photo:
                    post["rasm"], post["rasm_ext"] = await m.download_media(file=bytes), ".jpg"
                out.append(post)
        finally:
            await c.disconnect()
        return out

    def fetch(self, channel: str, after_id: int) -> list[dict]:
        return self._run(self._fetch(channel, after_id))

    async def _fetch_range(self, channel: str, limit: int | None, since: str | None, until: str | None) -> list[dict]:
        """iter_messages newest first: from `until` (offset_date) back to `since`, at most `limit`. Text only here;
        the media of a post is downloaded later (load_media), so a big range does not download everything at once."""
        import datetime as _dt

        c = self._client()
        await c.connect()
        out = []
        try:
            ent = await c.get_entity(channel)
            self.titles[channel] = getattr(ent, "title", None) or channel
            offset = _dt.datetime.fromisoformat(until + "T23:59:59+00:00") if until else None
            async for m in c.iter_messages(ent, limit=limit, offset_date=offset):
                if since and m.date and m.date.date().isoformat() < since:
                    break
                out.append({"kanal": channel, "id": m.id, "sana": m.date.isoformat() if m.date else _now(),
                            "matn": m.message or "", "havola": f"https://t.me/{channel}/{m.id}",
                            "korishlar": getattr(m, "views", None), "kanal_nomi": self.titles[channel],
                            "video_bor": bool(m.video or m.gif), "_tg_media": bool(m.video or m.gif or m.photo)})
        finally:
            await c.disconnect()
        return out

    def fetch_range(self, channel: str, limit: int | None = None, since: str | None = None,
                    until: str | None = None) -> list[dict]:
        return self._run(self._fetch_range(channel, limit, since, until))

    async def _count(self, channel: str) -> int | None:
        c = self._client()
        await c.connect()
        try:
            msgs = await c.get_messages(await c.get_entity(channel), limit=0)
            return getattr(msgs, "total", None)
        finally:
            await c.disconnect()

    def count(self, channel: str) -> int | None:
        return self._run(self._count(channel))

    async def _load(self, post: dict) -> None:
        c = self._client()
        await c.connect()
        try:
            m = await c.get_messages(post["kanal"], ids=int(post["id"]))
            if m is None:
                return
            if m.video or m.gif:
                size = getattr(m.document, "size", 0) or 0
                if size <= 100 * 1024 * 1024:
                    post["video"], post["video_ext"] = await m.download_media(file=bytes), ".mp4"
            elif m.photo:
                post["rasm"], post["rasm_ext"] = await m.download_media(file=bytes), ".jpg"
        finally:
            await c.disconnect()

    def load_media(self, post: dict) -> None:  # fetch(): media comes with the message; fetch_range(): here
        if post.pop("_tg_media", False):
            self._run(self._load(post))


class DemoSource:
    """DEMO_KANAL folder: postlar.json = [{"kanal", "kanal_nomi"?, "matn", "rasm"?, "video"?, "korishlar"?}, ...]
    (rasm/video: paths relative to the folder). One post per poll, in order, as a new post with today's date."""
    name = "demo"

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        if not self.folder.is_absolute():
            self.folder = ROOT / self.folder
        f = self.folder / "postlar.json"
        if not f.exists():
            raise SourceError(f"demo kanal topilmadi: {f}")
        self.posts = json.loads(f.read_text(encoding="utf-8"))
        for i, p in enumerate(self.posts, 1):
            p.setdefault("id", i)
            p.setdefault("kanal", "demo_kanal")

    def channels(self) -> list[str]:
        return list(dict.fromkeys(p["kanal"] for p in self.posts))

    def fetch(self, channel: str, after_id: int) -> list[dict]:
        nxt = [p for p in self.posts if p["kanal"] == channel and p["id"] > after_id]
        if not nxt:
            return []
        p = dict(nxt[0])  # one new post per poll
        post = {"kanal": channel, "id": p["id"], "sana": _now(), "matn": p.get("matn") or "",
                "havola": p.get("havola") or f"https://t.me/{channel}/{p['id']}", "korishlar": p.get("korishlar"),
                "kanal_nomi": p.get("kanal_nomi"), "demo": True}
        if p.get("rasm"):
            path = self.folder / p["rasm"]
            post["rasm"], post["rasm_ext"] = path.read_bytes(), path.suffix.lower()
        if p.get("video"):
            path = self.folder / p["video"]
            if path.exists():
                post["video"], post["video_ext"], post["video_bor"] = path.read_bytes(), path.suffix.lower(), True
        return [post]

    def load_media(self, post: dict) -> None:
        pass


# --------------------------------------------------------------------------------------------
# Instagram: only the official Graph API (Business Discovery). No scraping libraries.
# --------------------------------------------------------------------------------------------

IG_FIELDS = ("id,caption,media_type,media_product_type,media_url,thumbnail_url,permalink,timestamp,"
             "like_count,comments_count,view_count")  # reach (qamrov): view_count is given for reels
IG_PRODUCT = {"REELS": "reels", "STORY": "story"}
IG_TIMEOUT_S = 120.0  # the Instagram CDN is slow from Uzbekistan (~170 KB/s measured): a 15 MB reel takes 15-90 s
IG_RETRY_WAITS = (2.0, 5.0)  # 3 attempts: wait 2 s before the 2nd, 5 s before the 3rd


class DownloadError(RuntimeError):
    """A media file could not be downloaded; the message lists every attempt with its reason."""


def accounts_from_env() -> list[str]:
    out = []
    for raw in re.split(r"[,\s]+", _env("IG_AKKAUNTLAR")):
        name = raw.strip().lstrip("@").removeprefix("https://www.instagram.com/").removeprefix(
            "https://instagram.com/").removeprefix("instagram.com/").strip("/")
        if name and re.fullmatch(r"[A-Za-z0-9._]{1,30}", name) and name not in out:
            out.append(name)
    return out


def _ig_post(username: str, m: dict) -> dict:
    """A Graph API media object -> a monitor post (media bytes are loaded later by load_media)."""
    kind = m.get("media_type") or "IMAGE"
    product = m.get("media_product_type") or ""
    return {"platforma": "instagram", "kanal": username, "id": str(m["id"]), "sana": m.get("timestamp") or _now(),
            "matn": m.get("caption") or "", "havola": m.get("permalink"), "media_turi": kind,
            "material_turi": IG_PRODUCT.get(product, "video" if kind == "VIDEO" else "post"),
            "video_bor": kind == "VIDEO", "media_url": m.get("media_url"), "thumbnail_url": m.get("thumbnail_url"),
            "korishlar": m.get("view_count"), "layklar": m.get("like_count"), "izohlar": m.get("comments_count")}


class InstagramSource:
    """GET /{IG_USER_ID}?fields=business_discovery.username(<u>){...,media{...}} (Instagram Graph API).
    The access token is sent as a parameter and never written to logs or errors."""
    name = "instagram_api"
    platform = "instagram"

    def __init__(self, user_id: str, token: str, limit: int = 20, version: str | None = None, client: Any = None):
        if not user_id or not token:
            raise SourceError("IG_USER_ID / IG_ACCESS_TOKEN yo'q")
        import httpx

        self.user_id, self.token, self.limit = user_id, token, limit
        self.base = f"https://graph.facebook.com/{version or _env('IG_API_VERSION', 'v21.0')}"
        self.client = client or httpx.Client(timeout=IG_TIMEOUT_S, follow_redirects=True)
        self.titles: dict[str, str] = {}
        self.followers: dict[str, int] = {}

    def _safe(self, text: str) -> str:
        return text.replace(self.token, "***") if self.token else text

    limiter = IG_LIMITER

    def _call(self, fields: str, wait: bool = True, force: bool = False) -> tuple[Any, dict, dict]:
        """One Graph API call through the shared limiter. -> (response, data, error); a rate limit is recorded
        (the limiter blocks every Instagram call for a while). IgRateLimited if blocked before the call."""
        path = _ig_path(fields)
        try:
            self.limiter.before(wait=wait, force=force)
        except IgRateLimited:
            if self.limiter.log:
                self.limiter.log[-1]["yol"] = path
            raise
        t0 = time.perf_counter()
        try:
            r = self.client.get(f"{self.base}/{self.user_id}", params={"fields": fields, "access_token": self.token})
        except Exception as e:  # noqa: BLE001 - the message may contain the URL with the token
            self.limiter.note(path, f"ulanmadi: {type(e).__name__}", ms=(time.perf_counter() - t0) * 1000)
            raise SourceError(self._safe(f"Instagram API'ga ulanib bo'lmadi: {type(e).__name__}")) from None
        try:
            data = r.json()
        except ValueError:
            data = {}
        err = (data.get("error") or {}) if isinstance(data, dict) else {}
        limited = r.status_code == 429 or err.get("code") in RATE_LIMIT_CODES
        self.limiter.note(path, "cheklov" if limited else ("xato" if err or r.status_code != 200 else "ok"),
                          r.status_code, err.get("code"), (time.perf_counter() - t0) * 1000)
        self.limiter.after(getattr(r, "headers", None), limited,
                           self._safe(f"HTTP {r.status_code}, kod {err.get('code')}: {err.get('message')}") if limited
                           else None)
        return r, data, err

    def fetch(self, username: str, after_id: Any = None) -> list[dict]:
        fields = (f"business_discovery.username({username}){{username,name,followers_count,"
                  f"media.limit({self.limit}){{{IG_FIELDS}}}}}")
        r, data, err = self._call(fields)
        if r.status_code != 200 or "error" in data:
            msg = self._safe(f"Instagram API xatosi {r.status_code}: {err.get('message') or 'javob yo`q'}"
                             f" (kod {err.get('code')})")
            if r.status_code == 429 or err.get("code") in RATE_LIMIT_CODES:
                raise IgRateLimited(msg, self.limiter.blocked_until)
            raise SourceError(msg)
        bd = data.get("business_discovery") or {}
        if bd.get("name"):
            self.titles[username] = bd["name"]
        if bd.get("followers_count") is not None:
            self.followers[username] = int(bd["followers_count"])
        media = (bd.get("media") or {}).get("data") or []
        return sorted((_ig_post(username, m) for m in media if m.get("id")), key=lambda p: p["sana"])

    RATE_LIMIT_CODES = RATE_LIMIT_CODES
    RATE_LIMIT_WAITS = (30.0, 60.0, 120.0)  # Graph API "too many calls": wait and try again (bulk checks)

    def _get_with_retry(self, fields: str, log: Callable[[str], None] | None = None, retry: bool = True) -> dict:
        """One Business Discovery call; HTTP 429 or a rate-limit code -> wait (RATE_LIMIT_WAITS) and retry, the
        reason in the log. SourceError after the last try or on any other error."""
        for attempt in range(len(self.RATE_LIMIT_WAITS) + 1):
            # after our own wait the next attempt goes even though the shared block is longer (a bulk check keeps
            # going); a page (retry=False) never waits and is refused while blocked
            r, data, err = self._call(fields, wait=retry, force=retry and attempt > 0)
            if r.status_code == 200 and not err:
                return data
            limited = r.status_code == 429 or err.get("code") in self.RATE_LIMIT_CODES
            msg = self._safe(f"Instagram API xatosi {r.status_code}: {err.get('message') or 'javob yo`q'}"
                             f" (kod {err.get('code')})")
            if limited and retry and attempt < len(self.RATE_LIMIT_WAITS):
                wait = self.RATE_LIMIT_WAITS[attempt]
                if log:
                    log(f"Instagram API cheklovi (HTTP {r.status_code}, kod {err.get('code')}: "
                        f"{self._safe(str(err.get('message') or ''))[:80]}): {wait:.0f} s kutib qayta urinish")
                self._sleep(wait)
                continue
            if limited:
                raise IgRateLimited(msg, self.limiter.blocked_until)
            raise SourceError(msg)
        raise IgRateLimited("Instagram API cheklovi: qayta urinishlar tugadi", self.limiter.blocked_until)

    def media_count(self, username: str) -> int | None:
        data = self._get_with_retry(f"business_discovery.username({username}){{media_count}}")
        return (data.get("business_discovery") or {}).get("media_count")

    def fetch_page(self, username: str, after: str | None = None, limit: int = 50,
                   log: Callable[[str], None] | None = None) -> tuple[list[dict], str | None]:
        """One page of media, newest first, and the cursor of the next page (None: the end)."""
        media = f"media{'.after(' + after + ')' if after else ''}.limit({limit}){{{IG_FIELDS}}}"
        data = self._get_with_retry(f"business_discovery.username({username}){{{media}}}", log)
        m = (data.get("business_discovery") or {}).get("media") or {}
        posts = [_ig_post(username, x) for x in m.get("data") or [] if x.get("id")]
        nxt = ((m.get("paging") or {}).get("cursors") or {}).get("after") if (m.get("paging") or {}).get("next") else None
        return posts, nxt

    PROFILE_FIELDS = "username,name,profile_picture_url,followers_count,follows_count,media_count,biography,website"

    def profile(self, username: str, media: int = 30) -> dict:
        """The account's profile (Business Discovery) and its newest `media` posts. -> {"profil": {...}, "postlar"}."""
        # a page waits for this: no waiting on the rate limit (the last saved data is shown instead)
        data = self._get_with_retry(f"business_discovery.username({username}){{{self.PROFILE_FIELDS},"
                                    f"media.limit({media}){{{IG_FIELDS}}}}}", retry=False)
        bd = data.get("business_discovery") or {}
        prof = {k: bd.get(k) for k in self.PROFILE_FIELDS.split(",")}
        posts = [_ig_post(username, m) for m in (bd.get("media") or {}).get("data") or [] if m.get("id")]
        return {"profil": prof, "postlar": posts}

    def avatar(self, url: str) -> bytes:
        return self._download(url, 5 * 1024 * 1024)

    def verify(self, username: str) -> dict:
        """Before adding: is it a Business/Creator account? -> {"nomi", "obunachilar"}. IgNotBusiness otherwise."""
        fields = f"business_discovery.username({username}){{username,name,followers_count}}"
        r, data, err = self._call(fields, wait=False)
        if r.status_code == 200 and not err and data.get("business_discovery"):
            bd = data["business_discovery"]
            return {"nomi": bd.get("name") or bd.get("username") or username, "obunachilar": bd.get("followers_count")}
        code = (err or {}).get("code")
        if code == 190:
            raise SourceError("Instagram token yaroqsiz yoki muddati o'tgan (IG_ACCESS_TOKEN)")
        if code in (4, 17, 32, 613):
            raise SourceError("Instagram API so'rovlar limiti tugadi, birozdan keyin urinib ko'ring")
        raise IgNotBusiness(IG_NOT_BUSINESS)

    def _download(self, url: str, max_bytes: int = 100 * 1024 * 1024) -> bytes:
        """3 attempts (waits IG_RETRY_WAITS). DownloadError with every attempt's reason; the URL (signed CDN link) is
        not put in the message."""
        reasons = []
        for attempt in range(len(IG_RETRY_WAITS) + 1):
            if attempt:
                self._sleep(IG_RETRY_WAITS[attempt - 1])
            try:
                with self.client.stream("GET", url) as r:
                    if r.status_code != 200:
                        body = b"".join(r.iter_bytes())[:200].decode("utf-8", "replace").strip()
                        reasons.append(f"{attempt + 1}-urinish: HTTP {r.status_code}" + (f" ({body})" if body else ""))
                        if r.status_code in (400, 401, 403, 404, 410):  # a link that expired or is denied stays so
                            break
                        continue
                    buf = bytearray()
                    for chunk in r.iter_bytes():
                        buf += chunk
                        if len(buf) > max_bytes:
                            raise DownloadError(f"fayl {max_bytes // (1024 * 1024)} MB dan katta")
                    return bytes(buf)
            except DownloadError:
                raise
            except Exception as e:  # noqa: BLE001 - timeout, connection reset, ...: the next attempt
                reasons.append(f"{attempt + 1}-urinish: {type(e).__name__}: {self._safe(str(e))[:120]}")
        raise DownloadError("; ".join(reasons))

    @staticmethod
    def _sleep(seconds: float) -> None:
        time.sleep(seconds)

    def load_media(self, post: dict) -> None:
        load_ig_media(post, self._download)


def load_ig_media(post: dict, get: Callable[[str], bytes | None]) -> None:
    """VIDEO with media_url -> the video pipeline. VIDEO without it (Business Discovery omits it, e.g. for
    copyrighted audio) or a failed download -> caption + thumbnail, flagged "video qo'lda yuklansin".
    IMAGE/CAROUSEL -> the image. A failed download's reasons go to post["yuklash_xatosi"] (log and alert)."""
    errors: list[str] = []

    def fetch(url: str, what: str) -> bytes | None:
        try:
            return get(url)
        except DownloadError as e:
            errors.append(f"{what}: {e}")
            return None

    try:
        if post.get("media_turi") == "VIDEO":
            data = fetch(post["media_url"], "video") if post.get("media_url") else None
            if data:
                post["video"], post["video_ext"] = data, ".mp4"
                return
            post["video_qolda"] = True
            thumb = fetch(post["thumbnail_url"], "muqova") if post.get("thumbnail_url") else None
            if thumb:
                post["rasm"], post["rasm_ext"] = thumb, ".png" if thumb[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"
            return
        url = post.get("media_url") or post.get("thumbnail_url")
        data = fetch(url, "rasm") if url else None
        if data:
            post["rasm"], post["rasm_ext"] = data, ".png" if data[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"
    finally:
        if errors:
            post["yuklash_xatosi"] = "; ".join(errors)[:600]


class DemoInstagramSource:
    """DEMO_INSTAGRAM folder: postlar.json = [{"akkaunt", "nomi"?, "obunachilar"?, "media": {Graph API media object;
    media_url / thumbnail_url are file names in the folder, or null}}]. One post per poll, in order."""
    name = "instagram_demo"
    platform = "instagram"
    uses_seen = True

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        if not self.folder.is_absolute():
            self.folder = ROOT / self.folder
        f = self.folder / "postlar.json"
        if not f.exists():
            raise SourceError(f"Instagram demo topilmadi: {f}")
        self.items = json.loads(f.read_text(encoding="utf-8"))
        self.titles = {i["akkaunt"]: i["nomi"] for i in self.items if i.get("nomi")}
        self.followers = {i["akkaunt"]: i["obunachilar"] for i in self.items if i.get("obunachilar")}

    def channels(self) -> list[str]:
        return list(dict.fromkeys(i["akkaunt"] for i in self.items))

    def fetch(self, username: str, after_id: Any = None, seen: set | None = None) -> list[dict]:
        for i in self.items:
            if i["akkaunt"] == username and str(i["media"]["id"]) not in (seen or set()):
                post = _ig_post(username, i["media"])
                post["sana"] = _now()  # a "new" post in the demo
                post["demo"] = True
                return [post]
        return []

    def _read(self, name: str) -> bytes | None:
        p = self.folder / name
        return p.read_bytes() if p.exists() else None

    def load_media(self, post: dict) -> None:
        load_ig_media(post, self._read)


# --------------------------------------------------------------------------------------------
# Monitor: state on disk, one poll, the background loop, the alert queue
# --------------------------------------------------------------------------------------------


def normalize_username(platform: str, raw: str) -> str:
    """'@kanal', 'kanal', 'https://t.me/kanal', 't.me/s/kanal/123' -> 'kanal' (Telegram);
    '@akk', 'https://www.instagram.com/akk/' -> 'akk' (Instagram). Lowercase: both are case-insensitive.
    ValueError if it is not a valid name."""
    from .telegram import CHANNEL_RE

    v = (raw or "").strip()
    v = re.sub(r"^(?:https?://)?(?:www\.)?", "", v, flags=re.I)
    if platform == "telegram":
        v = re.sub(r"^(?:t\.me|telegram\.me|telegram\.dog)/(?:s/)?", "", v, flags=re.I)
        v = v.lstrip("@").split("?")[0].split("/")[0].strip()
        if not CHANNEL_RE.match(v):
            raise ValueError("Telegram kanal nomi noto'g'ri: 4-64 belgi, lotin harflari, raqam va _ (masalan, @kanal yoki "
                             "https://t.me/kanal)")
        return v.lower()
    if platform == "instagram":
        v = re.sub(r"^(?:instagram\.com|instagr\.am)/", "", v, flags=re.I)
        v = v.lstrip("@").split("?")[0].strip("/").split("/")[0].strip()
        if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", v):
            raise ValueError("Instagram akkaunt nomi noto'g'ri (masalan, @akkaunt yoki https://www.instagram.com/akkaunt/)")
        return v.lower()
    raise ValueError("platforma: telegram yoki instagram")


class SourceRegistry:
    """Monitored sources (monitoring/manbalar_royxati.json) and the audit log (monitoring/audit.jsonl).

    On the first run TG_KANALLAR, IG_AKKAUNTLAR and the demo folders are imported; after that the .env lists are not
    used. A source is never removed: "delete" sets faol=false, so old alerts and evidence keep their source."""

    FIELDS = ("id", "platforma", "username", "nom", "izoh", "faol", "qoshgan", "qoshilgan_vaqt", "oxirgi_tekshiruv",
              "oxirgi_xato", "auditoriya", "til", "turi")
    TILLAR = ("uz", "ru", "aralash")  # speech language of the source's videos; aralash = detect per video
    TURLAR = ("brend", "bloger", "ommaviy_kanal")  # source type for the post classification (app/post_turi.py)

    def __init__(self, folder: Path, seed: Callable[[], list[tuple[str, str]]] | None = None):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "manbalar_royxati.json"
        self.lock = threading.RLock()
        if not self.path.exists():
            items = []
            for platform, name in (seed() if seed else []):
                try:
                    u = normalize_username(platform, name)
                except ValueError:
                    continue
                if not any(i["id"] == f"{platform[:2]}-{u}" for i in items):
                    items.append(self._new(platform, u, None, None, "import (.env)"))
            self._write(items)
            for i in items:
                self.audit("import", i["id"], "import (.env)", None, i)

    @staticmethod
    def _new(platform: str, username: str, nom: str | None, izoh: str | None, who: str) -> dict:
        return {"id": f"{'tg' if platform == 'telegram' else 'ig'}-{username}", "platforma": platform,
                "username": username, "nom": nom or username, "izoh": izoh, "faol": True, "qoshgan": who,
                "qoshilgan_vaqt": _now(), "oxirgi_tekshiruv": None, "oxirgi_xato": None, "auditoriya": None,
                "til": "aralash", "turi": "bloger"}

    def _read(self) -> list[dict]:
        """A broken file is set aside (kept for recovery) and the registry starts empty. A file that cannot be read
        right now (OSError) is an error, not an empty list: the next write would wipe the registry (docs/17, X8)."""
        from .atomic import set_aside

        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = None
        if not isinstance(data, list):
            set_aside(self.path)
            return []
        return data

    def _write(self, items: list[dict]) -> None:
        from .atomic import write_text

        write_text(self.path, json.dumps(items, ensure_ascii=False, indent=1))

    def audit(self, action: str, sid: str, who: str, before: dict | None, after: dict | None, ip: str | None = None) -> None:
        row = {"vaqt": _now(), "kim": who, "ip": ip, "amal": action, "manba": sid, "oldin": before, "keyin": after}
        with open(self.dir / "audit.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def audit_rows(self, limit: int = 200) -> list[dict]:
        p = self.dir / "audit.jsonl"
        if not p.exists():
            return []
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        return rows[-limit:][::-1]

    def all(self) -> list[dict]:
        with self.lock:
            return self._read()

    def get(self, sid: str) -> dict | None:
        return next((i for i in self.all() if i["id"] == sid), None)

    def language(self, platform: str, username: str) -> str:
        """The source's speech language for ASR (uz | ru | aralash); unknown source -> aralash."""
        item = self.get(f"{'tg' if platform == 'telegram' else 'ig'}-{username}")
        return (item or {}).get("til") or "aralash"

    def source_type(self, platform: str, username: str) -> str:
        """brend | bloger | ommaviy_kanal (post classification); unknown source -> bloger."""
        item = self.get(f"{'tg' if platform == 'telegram' else 'ig'}-{username}")
        return (item or {}).get("turi") or "bloger"

    def active(self, platform: str) -> list[str]:
        return [i["username"] for i in self.all() if i["platforma"] == platform and i["faol"]]

    def add(self, platform: str, raw: str, izoh: str | None, who: str, ip: str | None = None,
            verify: Callable[[str, str], tuple[dict | None, str | None]] | None = None,
            til: str | None = None, turi: str | None = None) -> tuple[dict, str | None]:
        """-> (source, warning). ValueError: bad name, bad language or duplicate. IgNotBusiness: not a
        Business/Creator account. til: uz | ru | aralash (default aralash)."""
        if til is not None and til not in self.TILLAR:
            raise ValueError("til: uz, ru yoki aralash")
        if turi is not None and turi not in self.TURLAR:
            raise ValueError("turi: brend, bloger yoki ommaviy_kanal")
        u = normalize_username(platform, raw)
        sid = f"{'tg' if platform == 'telegram' else 'ig'}-{u}"
        with self.lock:
            items = self._read()
            old = next((i for i in items if i["id"] == sid), None)
            if old is not None and old["faol"]:
                raise ValueError(f"Bu manba allaqachon kuzatilmoqda: {sid}")
            info, warning = verify(platform, u) if verify else (None, None)
            if old is not None:  # an inactive source is switched on again (its history stays)
                before = dict(old)
                old.update({"faol": True, "izoh": izoh if izoh is not None else old.get("izoh"),
                            "til": til or old.get("til") or "aralash", "turi": turi or old.get("turi") or "bloger"})
                if info:
                    old.update({"nom": info.get("nomi") or old["nom"], "auditoriya": info.get("obunachilar")})
                self._write(items)
                self.audit("qayta_yoqildi", sid, who, before, old, ip)
                return old, warning
            item = self._new(platform, u, (info or {}).get("nomi"), izoh, who)
            item["auditoriya"] = (info or {}).get("obunachilar")
            item["til"] = til or "aralash"
            item["turi"] = turi or "bloger"
            items.append(item)
            self._write(items)
            self.audit("qoshildi", sid, who, None, item, ip)
            return item, warning

    def update(self, sid: str, who: str, ip: str | None = None, **fields) -> dict | None:
        allowed = {k: v for k, v in fields.items() if k in ("faol", "izoh", "nom", "til", "turi") and v is not None}
        if "til" in allowed and allowed["til"] not in self.TILLAR:
            raise ValueError("til: uz, ru yoki aralash")
        if "turi" in allowed and allowed["turi"] not in self.TURLAR:
            raise ValueError("turi: brend, bloger yoki ommaviy_kanal")
        with self.lock:
            items = self._read()
            item = next((i for i in items if i["id"] == sid), None)
            if item is None:
                return None
            before = dict(item)
            item.update(allowed)
            if item == before:
                return item
            self._write(items)
            action = ("faolsizlantirildi" if allowed.get("faol") is False else "yoqildi") if "faol" in allowed \
                and allowed["faol"] != before["faol"] else "ozgartirildi"
            self.audit(action, sid, who, before, item, ip)
            return item

    def record(self, platform: str, username: str, *, checked: bool = False, error: str | None = None,
               title: str | None = None, audience: int | None = None) -> None:
        """The monitor writes the check time / last error (no audit: this is not a user change)."""
        sid = f"{'tg' if platform == 'telegram' else 'ig'}-{username}"
        with self.lock:
            items = self._read()
            item = next((i for i in items if i["id"] == sid), None)
            if item is None:
                return
            if checked:
                item["oxirgi_tekshiruv"] = _now()
                item["oxirgi_xato"] = None
            if error is not None:
                item["oxirgi_xato"] = f"{_now()} {error}"[:400]
            if title and item.get("nom") in (None, "", username):
                item["nom"] = title
            if audience is not None:
                item["auditoriya"] = audience
            self._write(items)


class Feed:
    """One platform: a source and its channels/accounts."""

    def __init__(self, platform: str, source: Any, channels: list[str], note: str | None = None):
        self.platform, self.source, self.channels, self.note = platform, source, channels, note

    def key(self, ch: str) -> str:  # telegram keys stay plain (seen.json of the first version)
        return ch if self.platform == "telegram" else f"ig:{ch}"

class Monitor:
    """Registry mode (default): the active sources are re-read from SourceRegistry on every poll, so sources added
    in the dashboard are monitored without a restart. Fixed mode: `channels` or `feeds` given (tests, scripts)."""

    def __init__(self, svc: Any, data_dir: Path, channels: list[str] | None = None, source: Any = None,
                 interval_min: float | None = None, feeds: list[Feed] | None = None,
                 platform_sources: dict[str, Any] | None = None):
        self.svc = svc
        self.dir = Path(data_dir)
        (self.dir / "alerts").mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.interval_min = interval_min if interval_min is not None else float(_env("KUZATUV_DAQIQA", "10") or 10)
        self.limit = int(_env("KUZATUV_LIMIT", "20") or 20)
        self._pending_error = None
        self.registry: SourceRegistry | None = None
        self._fixed: list[Feed] | None = None
        self.notes: dict[str, str | None] = {}
        self.platform_sources: dict[str, Any] = {}
        if feeds is not None:
            self._fixed = feeds
        elif channels is not None:
            self._fixed = [Feed("telegram", source, channels)] if source is not None else self._fixed_from_env(channels)
        else:
            self.platform_sources = dict(platform_sources or {})
            if source is not None:
                self.platform_sources.setdefault("telegram", source)
            if "telegram" not in self.platform_sources:
                self.platform_sources["telegram"], self.notes["telegram"] = self._pick_source()
            if "instagram" not in self.platform_sources:
                self.platform_sources["instagram"], self.notes["instagram"] = self._pick_instagram()
            self.registry = SourceRegistry(self.dir, seed=self._seed)
        self.seen: dict[str, list] = self._load("seen.json", {})
        self.meta: dict[str, dict] = self._load("manbalar.json", {})
        self.status = {"oxirgi_tekshiruv": None, "keyingi": None, "xatolar": [], "ishlayapti": False,
                       "interval_daqiqa": self.interval_min}
        self._refresh_status()
        self._stop = threading.Event()
        self._wake = threading.Event()  # set_mode(): the loop's wait is recomputed (new interval) or ended
        self.mode = self._load_mode()
        if self.registry is not None:  # the server's monitor: the Instagram limiter's state lives next to it
            self.limiter_load = IG_LIMITER.attach(self.dir / "ig_cheklov.json")
        self.status["rejim"] = self.mode
        self._thread: threading.Thread | None = None
        self._poll_thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._tur_lock = threading.Lock()
        self._seen_lock = threading.Lock()  # alert / oddiy_postlar.jsonl rewrites by the inspector  # stop_poll(): the running check stops after the current post

    # -- feeds (fixed, or rebuilt from the registry) --
    @property
    def feeds(self) -> list[Feed]:
        if self._fixed is not None:
            return self._fixed
        out = []
        for pl in ("telegram", "instagram"):
            src = self.platform_sources.get(pl)
            if src is not None:
                out.append(Feed(pl, src, self.registry.active(pl), self.notes.get(pl)))
        return out

    @property
    def source(self):  # first-version attributes (Telegram)
        tg = next((f for f in self.feeds if f.platform == "telegram"), None)
        return tg.source if tg else None

    @property
    def source_note(self):
        tg = next((f for f in self.feeds if f.platform == "telegram"), None)
        return tg.note if tg else None

    @property
    def channels(self) -> list[str]:
        tg = next((f for f in self.feeds if f.platform == "telegram"), None)
        return tg.channels if tg else []

    def _refresh_status(self) -> None:
        self.status.update({"manba": self.source.name if self.source else None, "manba_izoh": self.source_note,
                            "kanallar": self.channels,
                            "manbalar": [{"platforma": f.platform, "manba": f.source.name, "izoh": f.note,
                                          "akkauntlar": f.channels} for f in self.feeds]})

    def _seed(self) -> list[tuple[str, str]]:
        """First run: TG_KANALLAR, IG_AKKAUNTLAR and the demo folders go into the registry."""
        out = [("telegram", c) for c in channels_from_env()] + [("instagram", a) for a in accounts_from_env()]
        for pl in ("telegram", "instagram"):
            src = self.platform_sources.get(pl)
            if src is not None and hasattr(src, "channels"):
                out += [(pl, c) for c in src.channels()]
        return out

    def _pick_instagram(self):
        demo_ig = _env("DEMO_INSTAGRAM")
        if demo_ig:
            return DemoInstagramSource(demo_ig), "demo rejimi (DEMO_INSTAGRAM)"
        try:
            return InstagramSource(_env("IG_USER_ID"), _env("IG_ACCESS_TOKEN"), self.limit), None
        except SourceError as e:
            return None, str(e)

    def _fixed_from_env(self, channels: list[str]) -> list[Feed]:
        src, note = self._pick_source()
        return [Feed("telegram", src, channels, note)]

    def _pick_source(self):
        demo = _env("DEMO_KANAL")
        if demo:
            return DemoSource(demo), "demo rejimi (DEMO_KANAL)"
        try:
            return TelethonSource(_env("TG_API_ID"), _env("TG_API_HASH"),
                                  _env("TG_SESSION", str(self.dir / "kuzatuv")), self.limit), None
        except SourceError as e:
            return WebSource(self.limit), f"t.me/s/ zaxira yo'li: {e}"
        except Exception as e:  # noqa: BLE001 - no network / Telegram error: the web preview
            return WebSource(self.limit), f"t.me/s/ zaxira yo'li: Telethon ishlamadi ({type(e).__name__}: {e})"

    # -- persistence --
    def _load(self, name: str, default):
        from .atomic import set_aside

        p = self.dir / name
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
        except json.JSONDecodeError:
            set_aside(p)  # kept for recovery, not overwritten by the next save (docs/17, X8)
            return default
        except OSError:
            return default

    def _save(self, name: str, data) -> None:
        from .atomic import write_text

        write_text(self.dir / name, json.dumps(data, ensure_ascii=False, indent=1))  # unique temporary file

    def _log(self, row: dict) -> None:
        with open(self.dir / "postlar.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    # -- one poll --
    def poll_once(self, limit: int | None = None, source: str = "tugma") -> dict:
        """Fetch new posts of every channel/account, filter, analyse. -> counts.
        limit: only the newest `limit` posts of each source (the dashboard button: limit=1); a post already in
        seen.json is never analysed again, so pressing the button twice analyses nothing new."""
        counts = {"yangi_postlar": 0, "saralashdan_otdi": 0, "tahlil": 0, "bildirishnoma": 0, "xato": 0}
        with self.lock:
            if getattr(self, "_pending_error", None):
                self._error(self._pending_error)
                self._pending_error = None
            feeds = self.feeds  # registry mode: the active sources are read again on every poll
            jobs = [(feed, ch) for feed in feeds for ch in feed.channels]
            self._cancel.clear()
            self.status.update({"tekshirilmoqda": True, "boshlangan": _now(), "jarayon": {"jami": len(jobs), "tayyor": 0,
                                "joriy": None, "har_manbadan": limit, "toxtatildi": False,
                                "manba": source}})
            try:
                for i, (feed, ch) in enumerate(jobs):
                    if self._cancel.is_set():
                        break
                    self.status["jarayon"].update({"tayyor": i, "joriy": f"{feed.platform}/{ch}"})
                    self._poll_channel(feed, ch, counts, limit)
                else:
                    self.status["jarayon"]["tayyor"] = len(jobs)
                if self._cancel.is_set():
                    self.status["jarayon"]["toxtatildi"] = True
                    self._error("tekshiruv to'xtatildi (foydalanuvchi): qolgan manbalar keyingi tekshiruvda")
                self.status["jarayon"]["joriy"] = None
            finally:
                self._cancel.clear()
                self.status["jarayon"].pop("toxtatilmoqda", None)  # set by stop_poll() while running
                self.status["tekshirilmoqda"] = False
            if self.registry is not None:  # active sources of a platform without a configured API
                for pl in ("telegram", "instagram"):
                    if self.platform_sources.get(pl) is None:
                        for u in self.registry.active(pl):
                            self.registry.record(pl, u, error=self.notes.get(pl) or f"{pl} manbasi sozlanmagan")
            self._refresh_status()
            self.status["oxirgi_tekshiruv"] = _now()
            self.status["oxirgi_natija"] = counts
        return counts

    def start_poll(self, limit: int | None = None) -> bool:
        """The dashboard button: poll_once(limit) in a background thread. False if a check is already running
        (the button or the periodic loop): one post is never analysed by two checks at once."""
        if self.status.get("tekshirilmoqda") or (self._poll_thread and self._poll_thread.is_alive()):
            return False

        def run():
            try:
                if (self.status.get("ig_token") or {}).get("tekshirildi", "") < (
                        dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat():
                    try:
                        self.check_token()
                    except Exception:  # noqa: BLE001 - shown in the status by check_token itself
                        pass
                self.status["oxirgi_natija"] = self.poll_once(limit)
            except Exception as e:  # noqa: BLE001 - the error is shown in the status
                self._error(f"qo'lda tekshiruv: {type(e).__name__}: {e}")

        self.status["tekshirilmoqda"] = True  # at once: a second click before the thread starts is refused
        self._poll_thread = threading.Thread(target=run, name="kuzatuv-tugma", daemon=True)
        self._poll_thread.start()
        return True

    def stop_poll(self) -> bool:
        """Stops the running check (the button's or the periodic one) after the post being analysed now; an analysis
        is never cut in the middle. The periodic loop goes on. -> False if no check is running."""
        if not self.status.get("tekshirilmoqda"):
            return False
        self._cancel.set()
        self.status.setdefault("jarayon", {})["toxtatilmoqda"] = True
        return True

    def _poll_channel(self, feed: Feed, ch: str, counts: dict, limit: int | None = None) -> None:
        key = feed.key(ch)
        seen_list = self.seen.get(key, [])
        seen = {str(x) for x in seen_list}
        ints = [int(x) for x in seen_list if str(x).isdigit()]
        after = max(ints) if ints and feed.platform == "telegram" else 0
        try:
            if getattr(feed.source, "uses_seen", False):
                posts = feed.source.fetch(ch, after, seen=seen)
            else:
                posts = feed.source.fetch(ch, after)
        except IgRateLimited as e:  # not the source's fault: it waits for the API, retried by itself
            if self.registry is not None:
                self.registry.record(feed.platform, ch, error=f"IgRateLimited: {str(e)[:200]}")
            counts["kutilmoqda"] = counts.get("kutilmoqda", 0) + 1
            return
        except Exception as e:  # noqa: BLE001 - one channel's error does not stop the others
            self._error(f"{feed.platform}/{ch}: {type(e).__name__}: {str(e)[:200]}")
            if self.registry is not None:
                self.registry.record(feed.platform, ch, error=f"{type(e).__name__}: {str(e)[:200]}")
            counts["xato"] += 1
            return
        m = self.meta.setdefault(key, {"tekshirilgan": [], "qoidabuzarlik": []})
        m["oxirgi_tekshiruv"] = _now()
        if getattr(feed.source, "titles", {}).get(ch):
            m["nomi"] = feed.source.titles[ch]
        if getattr(feed.source, "followers", {}).get(ch) is not None:
            m["auditoriya"] = feed.source.followers[ch]
        if self.registry is not None:
            self.registry.record(feed.platform, ch, checked=True, title=m.get("nomi"), audience=m.get("auditoriya"))
        if limit:  # only the newest `limit` posts (by date, then id)
            posts = sorted(posts, key=lambda p: (str(p.get("sana") or ""), str(p["id"]).zfill(20)))[-limit:]
        for post in posts:
            if self._cancel.is_set():  # stop_poll(): the current post is finished, the rest waits for the next check
                break
            if str(post["id"]) in seen:
                continue
            post.setdefault("platforma", feed.platform)
            post["_feed"] = feed
            if post.get("kanal_nomi"):
                m["nomi"] = post["kanal_nomi"]
            counts["yangi_postlar"] += 1
            self._handle(post, m, counts)
            seen.add(str(post["id"]))
            self.mark_seen(key, post["id"])  # after each post: a crash never analyses it twice
        self._save("manbalar.json", self.meta)

    def clear_source_cache(self, platform: str, username: str, who: str = "admin", ip: str | None = None) -> dict:
        """A source taken off the monitoring: its caches go (the posts it saw, the link-check cache, the profile
        cache and avatar), so when it is added again every post is checked anew. Its history stays (alerts, reports,
        evidence, check records, the audit log): an earlier result is no longer reused (kesh_tozalangan)."""
        sid = f"{'tg' if platform == 'telegram' else 'ig'}-{username}"
        key = username if platform == "telegram" else f"ig:{username}"
        out = {"korilgan_postlar": 0, "havola_keshi": 0, "profil_keshi": 0}
        with self._seen_lock:
            out["korilgan_postlar"] = len(self.seen.pop(key, []) or [])
            self._save("seen.json", self.seen)
        checker = getattr(self.svc, "link_checker", None)
        if checker is not None:
            with checker.lock:
                cache = checker._load_cache()
                drop = [k for k in cache if k.startswith(f"{platform}/{username}/")]
                for k in drop:
                    cache.pop(k)
                if drop:
                    checker._save_cache(cache)
                out["havola_keshi"] = len(drop)
        for p in (self.dir / "profillar" / f"{sid}.json", self.dir / "profillar" / f"{sid}.jpg"):
            if p.exists():
                p.unlink()
                out["profil_keshi"] += 1
        if self.registry is not None:
            with self.registry.lock:
                items = self.registry._read()
                item = next((i for i in items if i["id"] == sid), None)
                if item is not None:
                    item["kesh_tozalangan"] = _now()
                    self.registry._write(items)
            self.registry.audit("kesh_tozalandi", sid, who, None, out, ip)
        return out

    def cache_reset_times(self) -> dict[tuple[str, str], str]:
        """(platform, username) -> when the source's caches were cleared: earlier results are not reused."""
        if self.registry is None:
            return {}
        return {(i["platforma"], i["username"]): i["kesh_tozalangan"] for i in self.registry.all()
                if i.get("kesh_tozalangan")}

    def mark_seen(self, key: str, post_id: Any) -> None:
        """A post is analysed: never again (the monitor and bulk checks share seen.json)."""
        with self._seen_lock:
            lst = self.seen.get(key, [])
            if str(post_id) not in {str(x) for x in lst}:
                self.seen[key] = [*lst, post_id][-5000:]
            self._save("seen.json", self.seen)

    def is_seen(self, key: str, post_id: Any) -> bool:
        with self._seen_lock:
            return str(post_id) in {str(x) for x in self.seen.get(key, [])}

    def _error(self, text: str) -> None:
        self.status["xatolar"] = (self.status["xatolar"] + [f"{_now()} {text}"])[-20:]

    def _handle(self, post: dict, meta: dict, counts: dict, priority: int = 0) -> dict:
        """One post through the shared worker slots (svc.post_slots, 2 at a time): the monitor's new posts
        (priority 0) go before bulk and link checks (priority 1). -> the log row."""
        slots = getattr(self.svc, "post_slots", None)
        if slots is None:
            return self._handle_post(post, meta, counts)
        with slots.slot(priority):
            return self._handle_post(post, meta, counts)

    def _handle_post(self, post: dict, meta: dict, counts: dict) -> dict:
        """Media -> post classification (app/post_turi.py). reklama: full analysis, an alert if QIZIL/SARIQ;
        noaniq: analysed, no alert (no commercial evidence: never a hidden-ad accusation), listed with its report;
        oddiy: not analysed, listed with its reason (tasnif_postlar.jsonl). The old keyword filter's reasons stay in
        the log (saralash)."""
        has_img = bool(post.get("rasm") or post.get("rasm_url") or post.get("thumbnail_url")
                       or (post.get("media_url") and not post.get("video_bor")))
        has_vid = bool(post.get("video_bor") or post.get("video"))
        _ok, reasons = triage(post.get("matn", ""), has_img, has_vid)
        if post.get("media_korinmaydi"):
            reasons = ["media t.me/s/ da ko'rinmaydi (katta video yoki boshqa turdagi media): Telethon bilan o'qiladi",
                       *reasons]
        row = {"vaqt": _now(), "platforma": post.get("platforma", "telegram"), "kanal": post["kanal"], "id": post["id"],
               "sana": post.get("sana"),
               "havola": post.get("havola"), "saralash": {"otdi": None, "sabablar": reasons}, "hisobot": None,
               "daraja": None, "xato": None, "ommaviy": post.get("_ommaviy")}
        try:
            stages = row["bosqichlar_ms"] = {}
            t = time.perf_counter()
            (post["_feed"].source if post.get("_feed") else self.source).load_media(post)
            stages["yuklash"] = round((time.perf_counter() - t) * 1000)
            if post.get("yuklash_xatosi"):  # the analysis goes on with the caption and the thumbnail
                row["yuklash_xatosi"] = post["yuklash_xatosi"]
                self._error(f"{post.get('platforma', 'telegram')}/{post['kanal']}/{post['id']}: yuklanmadi: "
                            f"{post['yuklash_xatosi'][:300]}")
            reuse = self._kreativ_reuse(post, stages)  # KREATIV=1: a known creative -> its analysis, no LLM
            if reuse is not None:
                tasnif, rep = reuse
                row["tasnif"] = {k: tasnif.get(k) for k in TASNIF_KEYS}
                row["saralash"]["otdi"] = True
                row["kreativ"] = rep["kreativ"]["id"]
                counts["saralashdan_otdi"] += 1
                counts["kreativ"] = counts.get("kreativ", 0) + 1
                post["_tasnif"] = tasnif
            else:
                t = time.perf_counter()
                tasnif, kirish = self._classify(post)
                stages["tasnif"] = round((time.perf_counter() - t) * 1000)
                stages.update({f"tasnif_{k}": v for k, v in (kirish.pop("_ms", None) or {}).items()})
                row["tasnif"] = {k: tasnif.get(k) for k in TASNIF_KEYS}
                row["saralash"]["otdi"] = tasnif["turi"] != "oddiy"
                if tasnif["turi"] == "oddiy":
                    counts["oddiy"] = counts.get("oddiy", 0) + 1
                    self._save_ordinary(post, tasnif, kirish)
                    self._log(row)
                    return row
                counts["saralashdan_otdi"] += 1
                post["_tasnif"] = tasnif
                t = time.perf_counter()
                rep = self._analyze(post)
                stages["tahlil"] = round((time.perf_counter() - t) * 1000)
                vb = (rep.get("video") or {}).get("bosqichlar_ms") or {}
                stages.update({f"tahlil_{k.removesuffix('_ms')}": round(v) for k, v in vb.items()})
            counts["tahlil"] += 1
            row.update({"hisobot": rep["id"], "daraja": rep["daraja"], "kirish": rep["kirish_turi"],
                        "video_qolda": bool(post.get("video_qolda"))})
            meta["tekshirilgan"] = (meta.get("tekshirilgan", []) + [_now()])[-2000:]
            if tasnif["turi"] == "noaniq" and likely_hidden_ad(rep):
                # native integration (app/native_ad.py): no level, no fine; the inspector establishes the payment
                to_native(tasnif, rep)
                row["tasnif"] = {k: tasnif.get(k) for k in TASNIF_KEYS}
                t = time.perf_counter()
                row["bildirishnoma"] = self._alert(post, rep, reasons)
                stages["bildirishnoma_va_dalil"] = round((time.perf_counter() - t) * 1000)
                counts["bildirishnoma"] += 1
            elif tasnif["turi"] == "noaniq":  # analysed, but no alert: the inspector sees it in the "Noaniq" list
                counts["noaniq"] = counts.get("noaniq", 0) + 1
                self._save_ordinary(post, tasnif, kirish, rep)
            elif rep["daraja"] in ("QIZIL", "SARIQ"):
                meta["qoidabuzarlik"] = (meta.get("qoidabuzarlik", []) + [_now()])[-2000:]
                t = time.perf_counter()
                row["bildirishnoma"] = self._alert(post, rep, reasons)
                stages["bildirishnoma_va_dalil"] = round((time.perf_counter() - t) * 1000)
                counts["bildirishnoma"] += 1
            self._kreativ_register(post, rep, tasnif, row.get("bildirishnoma"))
        except Exception as e:  # noqa: BLE001 - the post is logged with its error; the queue continues
            row["xato"] = f"{type(e).__name__}: {str(e)[:300]}"
            counts["xato"] += 1
            self._error(f"{post.get('platforma', 'telegram')}/{post['kanal']}/{post['id']}: {row['xato']}")
        self._log(row)
        return row

    # -- creative fingerprint (app/kreativ.py, KREATIV=1) --
    @property
    def kreativ_store(self):
        from .kreativ import KreativStore

        return KreativStore(Path(self.svc.data_dir))

    def _kreativ_register(self, post: dict, rep: dict, tasnif: dict | None, alert_id: str | None) -> None:
        """The analysed post's fingerprint goes into the creatives (never breaks the analysis)."""
        from . import kreativ

        if not kreativ.enabled():
            return
        try:
            alert = self._load(f"alerts/{alert_id}.json", None) if alert_id else None
            media = kreativ.media_path(Path(self.svc.data_dir), rep)
            fp = kreativ.fingerprint(rep, media, frames=post.get("_kreativ_kadrlar"))
            pl = kreativ.placement(rep, alert, tasnif)
            pl.update({"platforma": post.get("platforma", "telegram"), "kanal": post["kanal"], "post_id": str(post["id"]),
                       "havola": post.get("havola"), "sana": post.get("sana") or pl.get("sana")})
            if post.get("korishlar") is not None:
                pl["qamrov"] = _views(post.get("korishlar"))
            self.kreativ_store.add(fp, pl)
        except Exception as e:  # noqa: BLE001
            self._error(f"kreativ: {type(e).__name__}: {str(e)[:200]}")

    def _kreativ_reuse(self, post: dict, stages: dict) -> tuple[dict, dict] | None:
        """A post of a known creative (an earlier post classified "reklama" and analysed with the LLM): the analysis
        is reused without the LLM. The new post is still read (speech, screen text, rules); every finding of the
        original is checked again on it (its quotes in the new text, its times from the new post). The ad marker and
        the account-owner rules are decided for this post. Anything not confirmed -> None (the full analysis)."""
        import tempfile

        from . import kreativ
        from .post_turi import (brand_rule, commercial, ident_applies, own_product, require_evidence, signals)

        if not kreativ.enabled() or not (post.get("video") or post.get("rasm")):
            return None
        t0 = time.perf_counter()
        store = self.kreativ_store
        fps = {rid: fp for rid, fp in store.fingerprints().items()
               if (fp.get("joylashuv") or {}).get("turi") == "reklama"
               and not (fp.get("joylashuv") or {}).get("qayta_ishlatilgan")}
        if not fps:
            return None
        th = kreativ.thresholds()
        with tempfile.TemporaryDirectory() as d:
            if post.get("video"):
                vp = Path(d) / f"v{post.get('video_ext') or '.mp4'}"
                vp.write_bytes(post["video"])
                frames = kreativ.video_frame_hashes(vp)
                post["_kreativ_kadrlar"] = frames
                quick = {"tur": "video", "kadrlar": frames}
                cands = [(rid, fp) for rid, fp in fps.items() if fp.get("tur") == "video"
                         and kreativ.frame_pairs(frames, fp.get("kadrlar") or [], th["kadr_hamming"])["juftlar"] >= 1]
            else:
                ip = Path(d) / f"r{post.get('rasm_ext') or '.jpg'}"
                ip.write_bytes(post["rasm"])
                h = kreativ.dhash_image(ip)
                quick = {"tur": "rasm", "rasm": None if h is None else f"{h:016x}"}
                cands = [(rid, fp) for rid, fp in fps.items() if fp.get("tur") == "rasm" and h is not None
                         and fp.get("rasm") and kreativ.hamming(h, int(fp["rasm"], 16)) <= th["rasm_hamming"]]
        stages["kreativ_izi"] = round((time.perf_counter() - t0) * 1000)
        if not cands:
            return None
        # the new post read without the LLM (speech, screen text, rules), then the full match
        owner = self._owner(post)
        kw = {"kanal": post["kanal"], "sana": (post.get("sana") or "")[:10] or None, "havola": post.get("havola")}
        extra = {"post_sanasi": post.get("sana"), "korishlar": post.get("korishlar"), "manba": "kuzatuv",
                 "platforma": post.get("platforma", "telegram")}
        t = time.perf_counter()
        if post.get("video"):
            rep = self.svc.analyze_video(post["video"], post.get("video_ext") or ".mp4", izoh_matn=post.get("matn") or "",
                                         fayl_nomi=f"{post['kanal']}_{post['id']}{post.get('video_ext') or '.mp4'}",
                                         dalil_extra=extra, egasi=owner, ident=False, llm="none", native=False, **kw)
        else:
            rep = self.svc.analyze_image(post["rasm"], post.get("rasm_ext") or ".jpg", izoh_matn=post.get("matn") or "",
                                         kirish_turi="havola", dalil_extra=extra, ident=False, egasi=owner, llm="none",
                                         **kw)
        stages["tahlil"] = round((time.perf_counter() - t) * 1000)

        def refuse(why: str) -> None:
            stages["kreativ_rad"] = why[:200]
            try:  # the rules-only report is not a result: the full analysis makes the real one
                (Path(self.svc.data_dir) / "reports" / f"{rep['id']}.json").unlink()
            except OSError:
                pass
            return None

        fp_new = kreativ.fingerprint(rep, kreativ.media_path(Path(self.svc.data_dir), rep),
                                     frames=quick.get("kadrlar") if quick["tur"] == "video" else None)
        best = None
        for rid, fp in cands:
            m = kreativ.match(fp_new, fp, th)
            if m["mos"] and (best is None or m["ball"] > best[1]["ball"]):
                best = (rid, m)
        if best is None:
            return refuse("tez iz mos keldi, to'liq moslik (kadr / nutq / OCR) tasdiqlanmadi")
        rid, m = best
        try:
            orig = self.svc.load(rid)
        except Exception:  # noqa: BLE001
            return refuse(f"asl hisobot {rid} topilmadi")
        orig_alert = next((a for a in self._alerts_raw() if a.get("hisobot_id") == rid), None)
        ot = (orig_alert or {}).get("tasnif") or (orig.get("dalil") or {}).get("post_tasnifi") or {}
        if ot.get("turi") != "reklama":
            return refuse("asl post tasnifi «reklama» emas")
        found, why = kreativ.reanchor(orig, rep)
        if found is None:
            return refuse(why)
        # this post's own classification: the creative's advertiser and form; the marker from this post's text
        st = self._source_type(post)
        text = "\n".join(x for x in (post.get("matn"), " ".join(kreativ.ocr_lines(rep)), kreativ.transcript_text(rep)) if x)
        sigs = signals(text, owner)
        tasnif = {k: ot.get(k) for k in ("turi", "reklama_shakli", "reklama_beruvchi", "sabab", "ishonch")}
        tasnif.update({"belgi_bor": any(s["belgi"] in ("reklama_heshteg", "homiylik") for s in sigs),
                       "belgilar": sigs, "dalil": [], "manba": "kreativ", "manba_turi": st,
                       "sabab": f"Kreativ asosida: {ot.get('sabab') or ''}".strip()})
        tasnif = brand_rule(require_evidence(own_product(tasnif, owner), st, sigs), st)
        if tasnif["turi"] != "reklama":
            return refuse("bu postda tijoriy dalil yo'q: to'liq tasnif kerak")
        from .owner_match import finding_is_owner

        found = [f for f in found if not finding_is_owner(f, owner)]  # the account owner: per post
        if ident_applies(st, tasnif):  # the ad marker: per post
            from .video_ads import hidden_ad_finding

            hf = hidden_ad_finding(self.svc.engine, {"boshlanish_s": 0.0, "tugash_s": 0.0,
                                                     "reklama_beruvchi": tasnif.get("reklama_beruvchi")})
            if hf is not None:
                hf.explanation = (f"Yashirin reklama ehtimoli: shu postda {tasnif.get('reklama_beruvchi') or 'brend'} "
                                  "reklamasi \"reklama\" yoki \"hamkorlik\" deb belgilanmagan (kreativ asosida).")
                found.append({**hf.to_dict(), "vaqt_s": 0.0, "kadrlar": [], "manba": ["izoh"]})
        for i, f in enumerate(found):
            f["id"] = f"T{i + 1}"
        level, sanction = kreativ.overall(found)
        cid = store.creative_of(rid)
        saved = kreativ.saved_cost(orig, ot)
        note = (f"Kreativ #{cid} asosida, tahlil qayta ishlatildi (asl hisobot {rid}, {m['sabab']}). Topilmalar "
                f"qo'riqchidan qayta o'tdi: har iqtibos shu postda topildi. Tejaldi: {saved['llm_chaqiruvlar']} ta LLM "
                f"chaqiruvi, ${saved['narx_usd']}, ~{saved['vaqt_ms'] / 1000:.1f} s. Reklama belgisi va akkaunt egasi "
                "shu post uchun alohida baholandi.")
        rep.update({"topilmalar": found, "daraja": level, "sanksiya": sanction,
                    "kreativ": {"id": cid, "asos_hisobot": rid, "qayta_ishlatildi": True, "moslik": m,
                                "tejaldi": saved},
                    "eslatmalar": [{"id": "N-KREATIV", "nomi": "Kreativ", "matn": note, "iqtiboslar": [],
                                    "parchalar": []}, *(rep.get("eslatmalar") or [])]})
        rep.setdefault("dalil", {})["post_tasnifi"] = post_classification(tasnif)
        self.svc.save(rep)
        stages["kreativ_jami"] = round((time.perf_counter() - t0) * 1000)
        return tasnif, rep

    # -- post classification (app/post_turi.py) --
    def _source_type(self, post: dict) -> str:
        pl = post.get("platforma", "telegram")
        return self.registry.source_type(pl, post["kanal"]) if self.registry is not None else "bloger"

    def _owner(self, post: dict) -> list[str]:
        feed = post.get("_feed")
        names = [post["kanal"], post.get("kanal_nomi"),
                 (self.meta.get(feed.key(post["kanal"])) or {}).get("nomi") if feed else None]
        return [x for x in names if x]

    def _llm_backend(self):
        """The configured provider for the classification, or None (rules mode, or the provider is unavailable)."""
        from .video_ads import LLM_MODES

        if getattr(self.svc, "llm_mode", "none") not in LLM_MODES:
            return None
        try:
            return self.svc.claude_backend()
        except Exception as e:  # noqa: BLE001 - no key / provider down: rules decide
            self._error(f"tasnif: LLM ishlamadi ({type(e).__name__}): qoidalar bilan")
            return None

    def _classify(self, post: dict) -> tuple[dict, dict]:
        """-> (tasnif, kirish). kirish: caption, cover OCR text, the transcript of the whole video (stored with an ordinary
        post: an inspector who marks it as an ad gets it analysed from this text)."""
        from .post_turi import classify

        from concurrent.futures import ThreadPoolExecutor

        caption = post.get("matn") or ""
        ms: dict[str, int] = {}

        def timed(name, fn, label):
            t = time.perf_counter()
            try:
                return fn(post)
            except Exception as e:  # noqa: BLE001 - optional for the classification: caption and the rest only
                self._error(f"tasnif {label}: {type(e).__name__}: {str(e)[:120]}")
                return ""
            finally:
                ms[name] = round((time.perf_counter() - t) * 1000)

        # the cover OCR (CPU) and the speech (GPU) are independent: both at once
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="tasnif") as pool:
            f_ocr = pool.submit(timed, "muqova_ocr", self._cover_ocr, "OCR")
            f_asr = pool.submit(timed, "asr_nutq", self._first_seconds_transcript, "ASR") if post.get("video") else None
            ocr_text = f_ocr.result()
            transcript = f_asr.result() if f_asr else ""
        t = time.perf_counter()
        tasnif = classify(self._llm_backend(), self._source_type(post), caption, ocr_text, transcript,
                          own=self._owner(post))
        ms["llm"] = round((time.perf_counter() - t) * 1000)
        tasnif["manba_turi"] = self._source_type(post)
        kirish = {"caption": caption, "ocr": ocr_text, "transkript": transcript}
        if tasnif["turi"] == "oddiy" and (post.get("video") or post.get("rasm")):
            t = time.perf_counter()
            self._cheap_check(post, tasnif, kirish)
            ms["arzon_tekshiruv"] = round((time.perf_counter() - t) * 1000)
        kirish["_ms"] = ms  # taken out by _handle_post (stage timings), not stored with the post
        return tasnif, kirish

    def _cheap_check(self, post: dict, tasnif: dict, kirish: dict) -> None:
        """An "oddiy" post with media: a cheap check without the LLM (app/native_ad.cheap_signals: a brand on screen
        incl. mirrored text, the brand in the caption or speech, a product category word, an @mention / #brand).
        >= 2 signals -> "noaniq": the full analysis and the native-integration check run after all."""
        from .native_ad import CHEAP_THRESHOLD, cheap_signals

        t0 = time.perf_counter()
        try:
            lines = self._screen_lines(post)
        except Exception as e:  # noqa: BLE001 - without frames: caption and speech only
            self._error(f"arzon tekshiruv OCR: {type(e).__name__}: {str(e)[:120]}")
            lines = []
        cheap = cheap_signals(kirish["caption"], lines, kirish["transkript"], self._owner(post))
        cheap["vaqt_ms"] = round((time.perf_counter() - t0) * 1000)
        tasnif["arzon_tekshiruv"] = cheap
        kirish["kadr_satrlari"] = [ln["matn"] for ln in lines][:40]
        if cheap["soni"] >= CHEAP_THRESHOLD:
            codes = ", ".join(k for k, v in cheap["belgilar"].items() if v["bor"])
            tasnif.update({"turi": "noaniq", "oldingi_turi": "oddiy",
                           "llm_asl": tasnif.get("llm_asl") or {"turi": "oddiy", "sabab": tasnif.get("sabab")},
                           "sabab": f"Arzon belgi tekshiruvi: {cheap['soni']} ta belgi ({codes})"
                                    + (f", brend {cheap['brend']}" if cheap.get("brend") else "")
                                    + ": to'liq tahlil va native integratsiya tekshiruvi."})

    CHEAP_FRAMES = 4

    def _screen_lines(self, post: dict) -> list[dict]:
        """Text on screen for the cheap check: CHEAP_FRAMES frames spread over the video (or the image), read as they
        are and mirrored (app/video_ads.ocr_frames). -> [{matn, vaqtlar, teskari}]."""
        import tempfile

        from .video_ads import _bin, _run, ocr_frames, probe

        lock = getattr(self.svc, "ocr_lock", None)
        if lock is None:
            return []

        def ocr(img):
            with lock:
                return self.svc.ocr(img)

        with tempfile.TemporaryDirectory() as d:
            frames = []
            if post.get("video"):
                vp = Path(d) / f"v{post.get('video_ext') or '.mp4'}"
                vp.write_bytes(post["video"])
                length = float(probe(vp).get("davomiylik_s") or 0.0)
                times = [round(length * (i + 0.5) / self.CHEAP_FRAMES, 2) for i in range(self.CHEAP_FRAMES)] if length \
                    else [1.0]
                for i, t in enumerate(times):
                    _run([_bin("ffmpeg"), "-y", "-v", "error", "-ss", str(t), "-i", str(vp), "-frames:v", "1",
                          "-vf", "scale='min(1280,iw)':-2", str(Path(d) / f"{i}.jpg")], 60)
                    if (Path(d) / f"{i}.jpg").exists():
                        frames.append({"indeks": i, "vaqt_s": t})
            else:
                (Path(d) / "0.jpg").write_bytes(post["rasm"])
                frames.append({"indeks": 0, "vaqt_s": 0.0})
            lines, _ = ocr_frames(frames, Path(d), ocr)
        return [{"matn": ln.text, "vaqtlar": sorted({round(o[1], 2) for o in ln.occurrences}), "teskari": ln.mirrored}
                for ln in lines]

    def _cover_ocr(self, post: dict) -> str:
        import tempfile

        img = post.get("rasm")
        with tempfile.TemporaryDirectory() as d:
            if not img and post.get("video"):  # the first second of the video as the cover
                from .video_ads import _bin, _run

                vp = Path(d) / f"v{post.get('video_ext') or '.mp4'}"
                vp.write_bytes(post["video"])
                jp = Path(d) / "muqova.jpg"
                _run([_bin("ffmpeg"), "-y", "-v", "error", "-ss", "1", "-i", str(vp), "-frames:v", "1", str(jp)], 60)
                if not jp.exists():
                    return ""
                path = jp
            elif img:
                path = Path(d) / f"rasm{post.get('rasm_ext') or '.jpg'}"
                path.write_bytes(img)
            else:
                return ""
            lock = getattr(self.svc, "ocr_lock", None)
            if lock is None:
                return ""
            with lock:
                o = self.svc.ocr(str(path))
            return " / ".join(ln.text for ln in o.lines)

    def _first_seconds_transcript(self, post: dict) -> str:
        import tempfile

        from .post_turi import TRANSCRIPT_S
        from .video_ads import _bin, _run, transcribe

        til = self.registry.language(post.get("platforma", "telegram"), post["kanal"]) \
            if self.registry is not None else "aralash"
        with tempfile.TemporaryDirectory() as d:
            vp = Path(d) / f"v{post.get('video_ext') or '.mp4'}"
            vp.write_bytes(post["video"])
            wav = Path(d) / "a.wav"
            _run([_bin("ffmpeg"), "-y", "-v", "error", "-i", str(vp), "-t", str(TRANSCRIPT_S), "-vn", "-ac", "1",
                  "-ar", "16000", "-f", "wav", str(wav)], 120)
            if not wav.exists() or wav.stat().st_size < 3200:
                return ""
            out = transcribe(wav, til if til in ("uz", "ru") else None)
            return " ".join(seg["matn"] for seg in out.get("segmentlar", []))

    def _save_ordinary(self, post: dict, tasnif: dict, kirish: dict, rep: dict | None = None) -> None:
        rec = {"id": post_key(post.get("platforma", "telegram"), post["kanal"], post["id"]), "vaqt": _now(),
               "platforma": post.get("platforma", "telegram"), "kanal": post["kanal"], "post_id": str(post["id"]),
               "sana": post.get("sana"), "havola": post.get("havola"),
               "material_turi": post.get("material_turi") or ("video" if post.get("video_bor") else "post"),
               "tasnif": {k: tasnif.get(k) for k in TASNIF_KEYS}, "kirish": kirish, "inspektor_turi": None,
               "demo": bool(post.get("demo")),
               "hisobot": {"id": rep["id"], "daraja": rep["daraja"]} if rep else None}
        with open(self.dir / POSTS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def ordinary_posts(self, limit: int = 200, turi: str = "oddiy") -> list[dict]:
        """Classified posts without an alert, newest first, with the source row and the reason: "oddiy" (not
        analysed) or "noaniq" (analysed, no commercial evidence). The inspector's type wins over the model's."""
        p = self.dir / POSTS_FILE
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []
        rows = [r for r in rows if (r.get("inspektor_turi") or r["tasnif"].get("turi")) == turi
                or (r.get("inspektor_turi") and r["tasnif"].get("turi") == turi)][::-1][:limit]
        counts = self.case_counts() if rows else None
        for r in rows:
            r["manba"] = self.source_row(r["kanal"], r["platforma"], counts)
        return rows

    def set_post_type(self, platform: str, kanal: str, post_id: str, turi: str, who: str, ip: str | None = None,
                      izoh: str | None = None) -> dict:
        """Inspector: "Bu reklama" / "Bu oddiy post". Written to tur_tuzatishlar.jsonl (the future evaluation set)
        and to the audit log. An ordinary post marked as an ad is analysed in the background from its stored text.
        -> {"oldingi", "yangi", "tahlil"}. ValueError: unknown post or type."""
        if turi not in ("reklama", "oddiy"):
            raise ValueError("turi: reklama yoki oddiy")
        key = post_key(platform, kanal, post_id)
        old, found, ordinary = None, False, None
        with self._tur_lock:  # not self.lock: a running check holds it for minutes
            for a in self._alerts_raw():
                if a.get("platforma", "telegram") == platform and a["kanal"] == kanal and str(a["post_id"]) == str(post_id):
                    t = a.setdefault("tasnif", {})
                    old = t.get("inspektor_turi") or t.get("turi")
                    t["inspektor_turi"] = turi
                    self._save(f"alerts/{a['id']}.json", a)
                    found = True
            p = self.dir / POSTS_FILE
            if p.exists():
                rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
                for r in rows:
                    if r["id"] == key:
                        old = old or r.get("inspektor_turi") or r["tasnif"].get("turi")
                        r["inspektor_turi"] = turi
                        ordinary, found = r, True
                if ordinary is not None:
                    from .atomic import write_text

                    write_text(p, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        if not found:
            raise ValueError("Post topilmadi (bildirishnomalar va oddiy postlar orasida yo'q)")
        row = {"vaqt": _now(), "kim": who, "ip": ip, "platforma": platform, "kanal": kanal, "post_id": str(post_id),
               "model_turi": (ordinary or {}).get("tasnif", {}).get("turi") if ordinary else old, "oldingi": old,
               "inspektor_turi": turi, "izoh": izoh}
        with open(self.dir / "tur_tuzatishlar.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        with open(self.dir / "audit.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"vaqt": _now(), "kim": who, "ip": ip, "amal": "post_turi_ozgartirildi", "manba": key,
                                "oldin": {"turi": old}, "keyin": {"turi": turi, "izoh": izoh}}, ensure_ascii=False) + "\n")
        started = False
        if ordinary is not None and turi == "reklama" and not ordinary.get("qayta_tahlil"):
            if ordinary.get("hisobot"):  # noaniq: already analysed -> the alert from that report (no second analysis)
                self._alert_from_report(ordinary)
            else:
                threading.Thread(target=self._analyze_marked, args=(ordinary,), daemon=True).start()
                started = True
        return {"oldingi": old, "yangi": turi, "tahlil": started}

    def _alert_from_report(self, rec: dict) -> None:
        rep = self.svc.load(rec["hisobot"]["id"])
        aid = None
        if rep["daraja"] in ("QIZIL", "SARIQ"):
            post = {"platforma": rec["platforma"], "kanal": rec["kanal"], "id": rec["post_id"], "sana": rec.get("sana"),
                    "havola": rec.get("havola"), "material_turi": rec.get("material_turi"),
                    "_tasnif": {**rec["tasnif"], "inspektor_turi": "reklama"}}
            aid = self._alert(post, rep, ["inspektor: bu reklama"])
        self._update_ordinary(rec["id"], {"qayta_tahlil": {"hisobot": rep["id"], "daraja": rep["daraja"],
                                                           "bildirishnoma": aid}})

    def _analyze_marked(self, rec: dict) -> None:
        """An ordinary post the inspector marked as an ad: text analysis of caption + cover OCR + transcript."""
        from .post_turi import ident_applies

        k = rec.get("kirish") or {}
        text = "\n".join(x for x in (k.get("caption"), k.get("ocr"), k.get("transkript")) if x)
        try:
            tasnif = {**rec["tasnif"], "turi": "reklama"}
            rep = self.svc.analyze_text(text or "(matn yo'q)", kanal=rec["kanal"], havola=rec.get("havola"),
                                        sana=(rec.get("sana") or "")[:10] or None, kirish_turi="havola",
                                        dalil_extra={"manba": "kuzatuv", "platforma": rec["platforma"],
                                                     "inspektor_belgiladi": True},
                                        ident=ident_applies(self._source_type({"platforma": rec["platforma"],
                                                                               "kanal": rec["kanal"]}), tasnif),
                                        reklama_beruvchi=tasnif.get("reklama_beruvchi"))
            aid = None
            if rep["daraja"] in ("QIZIL", "SARIQ"):
                post = {"platforma": rec["platforma"], "kanal": rec["kanal"], "id": rec["post_id"],
                        "sana": rec.get("sana"), "havola": rec.get("havola"), "material_turi": rec.get("material_turi"),
                        "_tasnif": {**tasnif, "inspektor_turi": "reklama"}}
                aid = self._alert(post, rep, ["inspektor: bu reklama"])
            self._update_ordinary(rec["id"], {"qayta_tahlil": {"hisobot": rep["id"], "daraja": rep["daraja"],
                                                               "bildirishnoma": aid}})
        except Exception as e:  # noqa: BLE001
            self._error(f"inspektor belgilagan post tahlili: {type(e).__name__}: {str(e)[:200]}")

    def _update_ordinary(self, key: str, fields: dict) -> None:
        p = self.dir / POSTS_FILE
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        for r in rows:
            if r["id"] == key:
                r.update(fields)
        from .atomic import write_text

        write_text(p, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))

    def _analyze(self, post: dict) -> dict:
        from .post_turi import ident_applies

        svc, kw = self.svc, {"kanal": post["kanal"], "sana": (post.get("sana") or "")[:10] or None,
                             "havola": post.get("havola")}
        tasnif = post.get("_tasnif")
        ident = ident_applies(self._source_type(post), tasnif) if tasnif else None
        who = (tasnif or {}).get("reklama_beruvchi")
        extra = {"post_sanasi": post.get("sana"), "korishlar": post.get("korishlar"), "manba": "kuzatuv",
                 "platforma": post.get("platforma", "telegram")}
        if tasnif:  # the post's classification in the report, with the model's original answer if a rule changed it
            extra["post_tasnifi"] = post_classification(tasnif)
        if post.get("demo"):
            extra["demo"] = True  # demo source: shown as DEMO on the card and in the PDF
        if post.get("video_qolda"):
            extra["video_qolda"] = (VIDEO_QOLDA_XATO if post.get("media_url") else VIDEO_QOLDA_API)
            extra["video_sabab"] = "yuklanmadi" if post.get("media_url") else "api_bermadi"  # the result page banner
        if post.get("yuklash_xatosi"):
            extra["yuklash_xatosi"] = post["yuklash_xatosi"]
        feed = post.get("_feed")
        owner = [x for x in (post["kanal"], post.get("kanal_nomi"),
                             (self.meta.get(feed.key(post["kanal"])) or {}).get("nomi") if feed else None) if x]
        if post.get("video"):
            from .video import VideoError

            pl = post.get("platforma", "telegram")
            til = self.registry.language(pl, post["kanal"]) if self.registry is not None else "aralash"
            try:
                return svc.analyze_video(post["video"], post.get("video_ext") or ".mp4", izoh_matn=post.get("matn") or "",
                                         fayl_nomi=f"{post['kanal']}_{post['id']}{post.get('video_ext') or '.mp4'}",
                                         dalil_extra=extra, til=til, egasi=owner, ident=ident,
                                         native=(tasnif or {}).get("turi") != "reklama", **kw)
            except VideoError as e:  # too long / broken: the text and thumbnail are still checked
                extra["video_xato"] = str(e)
        if post.get("rasm"):
            return svc.analyze_image(post["rasm"], post.get("rasm_ext") or ".jpg", izoh_matn=post.get("matn") or "",
                                     kirish_turi="havola", dalil_extra=extra, ident=ident, reklama_beruvchi=who,
                                     egasi=owner, **kw)
        return svc.analyze_text(post.get("matn") or "", kirish_turi="havola", dalil_extra=extra, ident=ident,
                                reklama_beruvchi=who, egasi=owner, **kw)

    def _material(self, post: dict, rep: dict) -> dict:
        """The alert card's material (frame, video length, the ad segment's start) from the post and its report."""
        material = {"tur": post.get("material_turi") or ("video" if rep["kirish_turi"] == "video" else "post"),
                    "havola": post.get("havola"), "korishlar": _views(post.get("korishlar")),
                    "layklar": _views(post.get("layklar")), "izohlar": _views(post.get("izohlar"))}
        if post.get("video_qolda"):
            material["video_qolda"] = True  # the queue shows "video qo'lda yuklansin"
        if post.get("yuklash_xatosi"):
            material["yuklash_xatosi"] = post["yuklash_xatosi"]  # the alert shows why (HTTP status, timeout, ...)
        if rep["kirish_turi"] == "video":
            v = rep.get("video") or {}
            # the card shows the frame of the most severe finding (not the video's first frame)
            worst = sorted((f for f in rep.get("topilmalar", []) if f.get("kadrlar")),
                           key=lambda f: (LEVEL_ORDER.get(f["daraja"], 3), f.get("vaqt_s") or 0))
            frame = worst[0]["kadrlar"][0]["indeks"] if worst else 0
            material.update({"davomiylik_s": v.get("davomiylik_s"),
                             "rasm": f"/api/reports/{rep['id']}/kadr/{frame}?belgilangan=1",
                             "rasm_shakli": "tik" if (v.get("olcham") or [16, 9])[1] > (v.get("olcham") or [16, 9])[0]
                             else "yotiq"})
            q = [x for x in (v.get("reklama_qismlari") or []) if x.get("topilmalar")]
            if q:
                material["boshlanish_s"] = q[0]["boshlanish_s"]
        elif (rep.get("dalil") or {}).get("fayl"):
            material.update({"rasm": f"/api/reports/{rep['id']}/rasm",
                             "rasm_shakli": "tik" if material["tur"] in ("reels", "story") else "kvadrat"})
        else:
            material["rasm"] = None
        return material

    def _alert(self, post: dict, rep: dict, reasons: list[str]) -> str:
        aid = uuid.uuid4().hex[:12]
        material = self._material(post, rep)
        alert = {"id": aid, "yaratilgan": _now(), "holat": "yangi", "oqilgan": False, "izoh": None,
                 "platforma": post.get("platforma", "telegram"), "kanal": post["kanal"], "post_id": post["id"],
                 "post_sanasi": post.get("sana"), "video_qolda": bool(post.get("video_qolda")),
                 "demo": bool(post.get("demo")),
                 "material": material, "hisobot_id": rep["id"], "saralash": reasons,
                 "tasnif": _tasnif_card(post.get("_tasnif")) if post.get("_tasnif") else None,
                 "ommaviy": post.get("_ommaviy"),  # "Ommaviy tekshiruv #id": the bulk check that found it
                 **({"toifa": NATIVE} if (post.get("_tasnif") or {}).get("turi") == NATIVE else {})}
        self._save(f"alerts/{aid}.json", alert)
        if rep.get("kirish_turi") == "video":
            self.ensure_evidence(alert, rep)
        return aid

    # -- evidence archive (app/evidence.py) --
    @property
    def evidence_dir(self) -> Path:
        return Path(self.svc.data_dir) / "dalil"

    def _evidence_card(self, a: dict) -> dict | None:
        from . import evidence

        note = a.get("dalil_paketi")
        if not note:
            return None
        if note.get("xato"):
            return note
        return {**note, **(evidence.summary(evidence.manifest_of(self.evidence_dir, a["id"])) or {})}

    def ensure_evidence(self, a: dict, rep: dict | None = None, who: str = "tizim") -> dict | None:
        """Build the alert's evidence package (clip, key frames, transcript, caption, original, manifest with
        SHA-256) and note it on the alert. A failure is logged, the alert stays. -> the alert's package note."""
        from . import evidence

        rep = rep or self.svc.load(a["hisobot_id"])
        if rep.get("kirish_turi") != "video":
            return None
        try:
            m = evidence.build(self.svc, a, rep, self.evidence_dir)
        except Exception as e:  # noqa: BLE001 - no video file / ffmpeg error: the alert itself is not affected
            self._error(f"dalil paketi {a['id']}: {type(e).__name__}: {str(e)[:200]}")
            note = {"xato": f"{type(e).__name__}: {str(e)[:200]}", "vaqt": _now()}
        else:
            msha = evidence.sha256_file(self.evidence_dir / a["id"] / "manifest.json")
            note = {"yaratildi": m["paket_yaratildi_utc"], "hisobot": rep["id"], "oraliq_s": m["oraliq_s"],
                    "klip_oraliq_s": m["klip_oraliq_s"], "fayllar": len(m["fayllar"]) + 1, "manifest_sha256": msha}
            self._audit_alert("dalil_paketi_yaratildi", a["id"], who, None, None,
                              {"hisobot": rep["id"], "oraliq_s": m["oraliq_s"], "manifest_sha256": msha,
                               "asl_video_sha256": m["asl_video"]["sha256"]})
        p = self.dir / "alerts" / f"{a['id']}.json"
        if p.exists():  # re-read: the caller may hold an older copy
            cur = json.loads(p.read_text(encoding="utf-8"))
            cur["dalil_paketi"] = note
            self._save(f"alerts/{a['id']}.json", cur)
        a["dalil_paketi"] = note
        return note

    def original_exists(self, a: dict, pages: dict | None = None) -> bool | None:
        """Is the alert's post still published? True / False (deleted) / None (cannot tell: no API, demo, error).
        pages: one check run's cache of an account's pages (10 alerts of one account = one request, not 10)."""
        pl = a.get("platforma", "telegram")
        if a.get("demo"):
            return None
        try:
            if pl == "instagram":
                src = self.platform_sources.get("instagram")
                if not hasattr(src, "fetch_page"):
                    return None
                since = (a.get("post_sanasi") or "")[:19]
                after = None
                for _ in range(6):  # newest first: stop at posts older than this one
                    key = (a["kanal"], after)
                    if pages is not None and key in pages:
                        page, after = pages[key]
                    else:
                        page, nxt = src.fetch_page(a["kanal"], after, 50)
                        if pages is not None:
                            pages[key] = (page, nxt)
                        after = nxt
                    found = next((x for x in page if str(x["id"]) == str(a["post_id"])), None)
                    if found is not None:
                        a["_qamrov"] = {k: found.get(k) for k in ("korishlar", "layklar", "izohlar")}
                        return True
                    if not after or (page and since and min(str(x["sana"])[:19] for x in page) < since):
                        return False
                return None
            from .telegram import post_exists

            return post_exists(a["kanal"], a["post_id"])
        except Exception as e:  # noqa: BLE001 - network / API: unknown, checked again next time
            self._error(f"asl post {a['id']}: {type(e).__name__}: {str(e)[:120]}")
            return None

    ORIGINAL_CHECK_DAYS = 7
    ORIGINAL_CHECK_EVERY_H = 6.0

    def check_originals(self, days: int | None = None, who: str = "tizim",
                        stop: threading.Event | None = None) -> list[dict]:
        """The posts of the last `days` days' alerts: still published? A deleted one is marked on the alert
        ("Asl post o'chirilgan · dalil arxivda saqlangan") and written to the audit log. -> one row per alert."""
        since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days or self.ORIGINAL_CHECK_DAYS)).isoformat()
        out = []
        pages: dict = {}  # one run: an account's pages are fetched once for all its alerts
        for a in self._alerts_raw():
            if (stop is not None and stop.is_set()) or self._cancel.is_set():  # manual mode / "To'xtatish"
                return out
            if (a.get("yaratilgan") or "") < since or (a.get("asl_post") or {}).get("holat") == "ochirilgan":
                continue
            ok = self.original_exists(a, pages)
            state = {True: "bor", False: "ochirilgan", None: "nomalum"}[ok]
            p = self.dir / "alerts" / f"{a['id']}.json"
            cur = json.loads(p.read_text(encoding="utf-8"))
            cur["asl_post"] = {"holat": state, "tekshirildi": _now()}
            fresh = {k: _views(v) for k, v in (a.get("_qamrov") or {}).items() if v is not None}
            if fresh:  # the reach as of now (views keep growing after the alert)
                cur["material"] = {**(cur.get("material") or {}), **fresh, "qamrov_yangilandi": _now()}
            self._save(f"alerts/{a['id']}.json", cur)
            if ok is False:
                self._audit_alert("asl_post_ochirilgan", a["id"], who, None, None,
                                  {"havola": (cur.get("material") or {}).get("havola"),
                                   "dalil_paketi": bool((cur.get("dalil_paketi") or {}).get("yaratildi"))})
            out.append({"id": a["id"], "kanal": a["kanal"], "post_id": str(a.get("post_id")), "holat": state})
        self.status["asl_postlar_tekshirildi"] = _now()
        return out

    # -- re-analysis with report versions --
    def report_history(self, a: dict) -> list[dict]:
        """The alert's reports, oldest first: [{versiya, hisobot_id, sana, qoidalar, daraja, joriy}]. An alert from
        before versioning has one: its report as v1."""
        from .reevaluate import rules_version

        rows = a.get("hisobot_tarixi")
        if not rows:
            try:
                rep = self.svc.load(a["hisobot_id"])
            except Exception:  # noqa: BLE001 - the report file is missing
                rep = {}
            rows = [{"versiya": 1, "hisobot_id": a["hisobot_id"], "sana": rep.get("yaratilgan") or a.get("yaratilgan"),
                     "qoidalar": rules_version(rep), "daraja": rep.get("daraja")}]
        return [{**r, "joriy": r["hisobot_id"] == a["hisobot_id"]} for r in rows]

    def _post_from_report(self, old: dict, base: dict) -> dict:
        """The post to analyse again from a stored report: the downloaded video / image and its caption, or the text."""
        d = old.get("dalil") or {}
        post = dict(base)
        media = self.svc.data_dir / "uploads" / d["fayl"] if d.get("fayl") else None
        if media is not None and media.exists():
            key = "video" if old.get("kirish_turi") == "video" else "rasm"
            post.update({key: media.read_bytes(), f"{key}_ext": media.suffix, "matn": d.get("izoh_matn") or ""})
        elif old.get("kirish_turi") == "video":
            raise ValueError("Videoning saqlangan fayli topilmadi: qayta tahlil qilib bo'lmaydi")
        else:  # a text post: the analysed text
            post["matn"] = old.get("matn") or ""
        return post

    def reanalyze_post(self, platform: str, kanal: str, post_id: str, who: str = "tizim", ip: str | None = None,
                       sabab: str | None = None) -> dict:
        """A post of the "Noaniq" list (analysed, no alert) analysed again with the current rules and pipeline. The new
        report is version N+1 of the post (the old one is kept). A likely hidden ad (native integration) now becomes a
        "Yashirin reklama ehtimoli" alert. Written to the audit log."""
        from .reevaluate import RULES_VERSION, rules_version

        key = post_key(platform, kanal, post_id)
        rec = next((r for r in self.ordinary_posts(5000, "noaniq") if r["id"] == key), None)
        if rec is None or not (rec.get("hisobot") or {}).get("id"):
            raise ValueError("Tahlil qilingan noaniq post topilmadi")
        old = self.svc.load(rec["hisobot"]["id"])
        d = old.get("dalil") or {}
        tasnif = dict(rec["tasnif"])
        post = self._post_from_report(old, {
            "platforma": platform, "kanal": kanal, "id": str(post_id), "sana": rec.get("sana"),
            "havola": rec.get("havola") or d.get("havola"), "korishlar": d.get("korishlar"),
            "material_turi": rec.get("material_turi"), "demo": rec.get("demo"), "_tasnif": tasnif})
        rep = self._analyze(post)
        history = rec.get("hisobot_tarixi") or [{"versiya": 1, "hisobot_id": old["id"], "sana": old.get("yaratilgan"),
                                                  "qoidalar": rules_version(old), "daraja": old.get("daraja")}]
        history = history + [{"versiya": history[-1]["versiya"] + 1, "hisobot_id": rep["id"],
                              "sana": rep["yaratilgan"], "qoidalar": RULES_VERSION, "daraja": rep["daraja"]}]
        aid = None
        if tasnif.get("turi") == "noaniq" and likely_hidden_ad(rep):
            to_native(tasnif, rep)
            post["_tasnif"] = tasnif
            aid = self._alert(post, rep, ["qayta tahlil: native integratsiya belgilari"])
            pa = self.dir / "alerts" / f"{aid}.json"
            alert = json.loads(pa.read_text(encoding="utf-8"))
            alert["hisobot_tarixi"] = history
            self._save(f"alerts/{aid}.json", alert)
        self._update_ordinary(key, {"hisobot": {"id": rep["id"], "daraja": rep["daraja"]}, "hisobot_tarixi": history,
                                    "tasnif": tasnif,
                                    "qayta_tahlil": {"hisobot": rep["id"], "daraja": rep["daraja"], "bildirishnoma": aid}})
        native = rep.get("yashirin_reklama") or {}
        after = {"hisobot_id": rep["id"], "versiya": history[-1]["versiya"], "daraja": rep["daraja"],
                 "turi": tasnif.get("turi"), "belgilar": native.get("soni"), "bildirishnoma": aid,
                 "qoidalar": RULES_VERSION, **({"sabab": sabab} if sabab else {})}
        with open(self.dir / "audit.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"vaqt": _now(), "kim": who, "ip": ip, "amal": "qayta_tahlil", "manba": f"post/{key}",
                                "oldin": {"hisobot_id": old["id"], "versiya": history[-2]["versiya"],
                                          "daraja": old.get("daraja"), "turi": "noaniq"},
                                "keyin": after}, ensure_ascii=False) + "\n")
        return {"post": key, "oldingi": {"hisobot_id": old["id"]}, "yangi": after}

    def attach_video_report(self, aid: str, rid: str, who: str = "inspektor", ip: str | None = None) -> dict:
        """An alert whose video the API did not give ("Video qo'lda yuklansin"): the inspector recorded it from the
        screen (or uploaded it) and analysed it; that report becomes the alert's next version, the evidence package
        is built from it (with the link the inspector gave) and the audit log gets the row."""
        from .reevaluate import RULES_VERSION, rules_version

        p = self.dir / "alerts" / f"{aid}.json"
        if not p.exists():
            raise ValueError("Bildirishnoma topilmadi")
        a = json.loads(p.read_text(encoding="utf-8"))
        rep = self.svc.load(rid)
        if rep.get("kirish_turi") != "video":
            raise ValueError("Faqat video hisobotni biriktirish mumkin")
        history = [{k: v for k, v in r.items() if k != "joriy"} for r in self.report_history(a)]
        if any(r["hisobot_id"] == rid for r in history):
            raise ValueError("Bu hisobot allaqachon biriktirilgan")
        history.append({"versiya": history[-1]["versiya"] + 1, "hisobot_id": rid, "sana": rep.get("yaratilgan"),
                        "qoidalar": rules_version(rep) if rep.get("qoidalar_versiyasi") else RULES_VERSION,
                        "daraja": rep.get("daraja"), "sabab": "inspektor videoni qo'lda yukladi (ekrandan yozib)"})
        before = {"hisobot_id": a["hisobot_id"], "video_qolda": bool(a.get("video_qolda"))}
        post = {"material_turi": a["material"].get("tur"), "havola": (rep.get("dalil") or {}).get("havola")
                or a["material"].get("havola"), "korishlar": a["material"].get("korishlar")}
        keep = {k: a["material"][k] for k in ("korishlar", "layklar", "izohlar", "qamrov_yangilandi")
                if a["material"].get(k) is not None}
        a.update({"hisobot_id": rid, "hisobot_tarixi": history, "video_qolda": False, "ozgartirilgan": _now(),
                  "material": {**self._material(post, rep), **keep}})
        a["material"].pop("video_qolda", None)
        self._save(f"alerts/{aid}.json", a)
        self._audit_alert("qolda_video_biriktirildi", aid, who, ip, before,
                          {"hisobot_id": rid, "versiya": history[-1]["versiya"], "daraja": rep.get("daraja"),
                           "havola": post["havola"]})
        self.ensure_evidence(a, rep, who)
        return self._full(json.loads(p.read_text(encoding="utf-8")))

    def reanalyze_alert(self, aid: str, who: str = "tizim", ip: str | None = None, sabab: str | None = None) -> dict:
        """Analyse the alert's post again with the current rules and pipeline, from the stored material (the
        downloaded video / image, the caption). The new report becomes version N+1; the earlier reports are kept and
        stay openable. Written to the audit log. A new report without a QIZIL/SARIQ finding cancels the alert
        (bekor_qilindi, with the reason), it is not deleted. -> {"bildirishnoma", "oldingi", "yangi"}."""
        from .reevaluate import CANCELLED, OPEN_STATES, RULES_VERSION

        p = self.dir / "alerts" / f"{aid}.json"
        if not p.exists():
            raise ValueError("Bildirishnoma topilmadi")
        a = json.loads(p.read_text(encoding="utf-8"))
        old = self.svc.load(a["hisobot_id"])
        d = old.get("dalil") or {}
        post = self._post_from_report(old, {
            "platforma": a.get("platforma", "telegram"), "kanal": a["kanal"], "id": a["post_id"],
            "sana": a.get("post_sanasi") or d.get("post_sanasi"), "havola": d.get("havola") or a["material"].get("havola"),
            "korishlar": d.get("korishlar"), "material_turi": a["material"].get("tur"), "demo": a.get("demo"),
            "_tasnif": a.get("tasnif"), "_ommaviy": a.get("ommaviy")})
        rep = self._analyze(post)
        history = self.report_history(a)
        for r in history:
            r.pop("joriy", None)
        version = history[-1]["versiya"] + 1
        history.append({"versiya": version, "hisobot_id": rep["id"], "sana": rep["yaratilgan"],
                        "qoidalar": RULES_VERSION, "daraja": rep["daraja"]})
        before = {"hisobot_id": a["hisobot_id"], "versiya": version - 1, "daraja": old.get("daraja"),
                  "holat": a["holat"]}
        a.update({"hisobot_id": rep["id"], "hisobot_tarixi": history, "ozgartirilgan": _now(),
                  "material": {**self._material(post, rep), **{k: a["material"][k] for k in ("korishlar",)
                                                                 if a["material"].get(k) is not None}}})
        a.pop("qayta_baholash", None)  # the note was about the old report
        native_stands = a.get("toifa") == NATIVE and likely_hidden_ad(rep)  # no level by design: it stays
        if native_stands:  # the card's classification follows the new report (its brand, its signals)
            a["tasnif"] = refresh_native(dict(a.get("tasnif") or {}), rep)
        if rep["daraja"] not in ("QIZIL", "SARIQ") and a["holat"] in OPEN_STATES and not native_stands:
            a.update({"holat": CANCELLED, "oqilgan": True,
                      "tizim_sababi": f"Tizim tomonidan bekor qilindi (qoida {RULES_VERSION}): qayta tahlilda "
                                      "qoidabuzarlik belgisi qolmadi"})
        self._save(f"alerts/{aid}.json", a)
        if rep.get("kirish_turi") == "video":
            self.ensure_evidence(a, rep, who)
        after = {"hisobot_id": rep["id"], "versiya": version, "daraja": rep["daraja"], "holat": a["holat"],
                 "qoidalar": RULES_VERSION, **({"sabab": sabab} if sabab else {})}
        with open(self.dir / "audit.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"vaqt": _now(), "kim": who, "ip": ip, "amal": "qayta_tahlil",
                                "manba": f"bildirishnoma/{aid}", "oldin": before, "keyin": after},
                               ensure_ascii=False) + "\n")
        return {"bildirishnoma": aid, "oldingi": before, "yangi": after}

    def payment_decision(self, aid: str, confirmed: bool, who: str = "admin", ip: str | None = None,
                         izoh: str | None = None) -> dict:
        """A "yashirin reklama ehtimoli" alert: the inspector established the payment fact (a contract, paid or free
        product). confirmed -> a new report version with the Article 18 finding (R-IDENT, SARIQ, with its fine); the
        alert becomes an ordinary open case. Not confirmed -> closed (rad_etilgan). Both written to the audit log."""
        from .reevaluate import RULES_VERSION
        from .video_ads import hidden_ad_finding

        p = self.dir / "alerts" / f"{aid}.json"
        if not p.exists():
            raise ValueError("Bildirishnoma topilmadi")
        a = json.loads(p.read_text(encoding="utf-8"))
        if a.get("toifa") != NATIVE or a.get("holat") not in ("yangi", "korilmoqda"):
            raise ValueError("Bu bildirishnoma to'lov faktini kutmayapti")
        before = {"holat": a["holat"], "toifa": a["toifa"], "hisobot_id": a["hisobot_id"]}
        decision = {"tasdiqlandi": confirmed, "kim": who, "vaqt": _now(), "izoh": izoh}
        if not confirmed:
            a.update({"holat": "rad_etilgan", "oqilgan": True, "ozgartirilgan": _now(), "tolov": decision,
                      "izoh": izoh or "To'lov (reklama shartnomasi) fakti tasdiqlanmadi"})
            self._save(f"alerts/{aid}.json", a)
            self._audit_alert("tolov_tasdiqlanmadi", aid, who, ip, before, {"holat": "rad_etilgan", "izoh": a["izoh"]})
            return self._full(a)
        old = self.svc.load(a["hisobot_id"])
        native = old.get("yashirin_reklama") or {}
        seg = {"boshlanish_s": 0.0, "tugash_s": (old.get("video") or {}).get("davomiylik_s") or 0.0,
               "reklama_beruvchi": native.get("brend"), "ishonch": 0.7}
        f = hidden_ad_finding(self.svc.engine, seg)
        if f is None:
            raise ValueError("18-modda qoidasi (R-IDENT) bazada yo'q")
        fd = f.to_dict()
        fd["izoh"] = (f"Inspektor to'lov (reklama shartnomasi) faktini tasdiqladi: {native.get('brend') or 'brend'} "
                      "mahsuloti reklama belgisisiz ko'rsatilgan (native integratsiya)."
                      + (f" Izoh: {izoh}" if izoh else ""))
        rep = json.loads(json.dumps(old))
        rep.update({"id": uuid.uuid4().hex[:12], "yaratilgan": _now(), "korib_chiqish": [],
                    "qoidalar_versiyasi": RULES_VERSION, "reklama_ehtimoli": "reklama",
                    "tolov_tasdiqlandi": decision})
        rep["topilmalar"] = [x for x in rep.get("topilmalar") or [] if x.get("qoida_id") != fd["qoida_id"]] + [fd]
        for i, x in enumerate(rep["topilmalar"]):
            x["id"] = f"T{i + 1}"
        rank = {"QIZIL": 2, "SARIQ": 1, "YASHIL": 0}
        rep["daraja"] = max((x["daraja"] for x in rep["topilmalar"]), key=lambda d: rank.get(d, 0), default="YASHIL")
        top = [x for x in rep["topilmalar"] if x["daraja"] == rep["daraja"] and x.get("sanksiya")]
        rep["sanksiya"] = max((x["sanksiya"] for x in top), key=lambda s_: (s_["bhm"][1], s_["bhm"][0]), default=None)
        self.svc.save(rep)
        history = [{k: v for k, v in r.items() if k != "joriy"} for r in self.report_history(a)]
        history.append({"versiya": history[-1]["versiya"] + 1, "hisobot_id": rep["id"], "sana": rep["yaratilgan"],
                        "qoidalar": RULES_VERSION, "daraja": rep["daraja"], "sabab": "inspektor: to'lov tasdiqlandi"})
        tasnif = dict(a.get("tasnif") or {})
        tasnif.update({"turi": "reklama", "oldingi_turi": NATIVE})
        a.update({"hisobot_id": rep["id"], "hisobot_tarixi": history, "tolov": decision, "tasnif": tasnif,
                  "ozgartirilgan": _now()})
        a.pop("toifa", None)  # an ordinary open case now (SARIQ, Article 18)
        self._save(f"alerts/{aid}.json", a)
        self._audit_alert("tolov_tasdiqlandi", aid, who, ip, before,
                          {"hisobot_id": rep["id"], "daraja": rep["daraja"], "modda": 18, "izoh": izoh})
        return self._full(a)

    def _audit_alert(self, action: str, aid: str, who: str, ip: str | None, before: dict | None, after: dict) -> None:
        with open(self.dir / "audit.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"vaqt": _now(), "kim": who, "ip": ip, "amal": action, "manba": f"bildirishnoma/{aid}",
                                "oldin": before, "keyin": after}, ensure_ascii=False) + "\n")

    # -- background loop --
    TOKEN_WARN_DAYS = 7

    def check_token(self) -> dict | None:
        """The Instagram token's expiry (Graph API /debug_token): at start and once a day. Fewer than TOKEN_WARN_DAYS
        days left, or an invalid token -> the dashboard warns. -> the status row (also in status["ig_token"])."""
        src = self.platform_sources.get("instagram")
        token = getattr(src, "token", None)
        if not token or not hasattr(src, "client"):
            return None
        row: dict[str, Any] = {"tekshirildi": _now()}
        try:
            IG_LIMITER.before(wait=False)
            t0 = time.perf_counter()
            r = src.client.get(f"{src.base.rsplit('/', 1)[0]}/debug_token",
                               params={"input_token": token, "access_token": token})
            data = r.json() if hasattr(r, "json") else {}
            err = (data.get("error") or {}) if isinstance(data, dict) else {}
            limited = r.status_code == 429 or err.get("code") in RATE_LIMIT_CODES
            IG_LIMITER.note("debug_token", "cheklov" if limited else ("xato" if err else "ok"), r.status_code,
                            err.get("code"), (time.perf_counter() - t0) * 1000)
            IG_LIMITER.after(getattr(r, "headers", None), limited)
            if err:
                row.update({"xato": src._safe(f"kod {err.get('code')}: {err.get('message')}")[:200],
                            "yaroqli": None if limited else False})
            else:
                d = data.get("data") or {}
                exp = int(d.get("expires_at") or 0)
                row.update({"yaroqli": bool(d.get("is_valid")), "muddatsiz": exp == 0,
                            "tugaydi": dt.datetime.fromtimestamp(exp, dt.timezone.utc).isoformat(timespec="seconds")
                            if exp else None,
                            "qolgan_kun": round((exp - time.time()) / 86400, 1) if exp else None})
        except IgRateLimited as e:
            row.update({"xato": str(e), "yaroqli": None})
        except Exception as e:  # noqa: BLE001 - network: checked again tomorrow
            row.update({"xato": f"{type(e).__name__}: {str(e)[:120]}", "yaroqli": None})
        row["ogohlantirish"] = (row.get("yaroqli") is False or (row.get("qolgan_kun") is not None
                                                               and row["qolgan_kun"] < self.TOKEN_WARN_DAYS))
        self.status["ig_token"] = row
        return row

    # -- monitoring mode: manual (default) or automatic every N minutes (monitoring/sozlamalar.json) --
    MODES = ("qolda", "avtomatik")

    def _load_mode(self) -> dict:
        """The saved mode wins; .env KUZATUV=1 / KUZATUV_DAQIQA only give the first value (no file yet)."""
        saved = self._load("sozlamalar.json", {}).get("kuzatuv")
        if isinstance(saved, dict) and saved.get("rejim") in self.MODES:
            return {"rejim": saved["rejim"], "daqiqa": float(saved.get("daqiqa") or self.interval_min),
                    "ozgartirilgan": saved.get("ozgartirilgan"), "kim": saved.get("kim")}
        return {"rejim": "avtomatik" if _env("KUZATUV", "0") == "1" else "qolda", "daqiqa": self.interval_min,
                "ozgartirilgan": None, "kim": None}

    def set_mode(self, rejim: str, daqiqa: float | None = None, who: str = "admin", ip: str | None = None) -> dict:
        """Manual: no background work at all (posts, reach, original posts); a running automatic check stops after
        its current post. Automatic: a check every `daqiqa` minutes. Saved and written to the audit log."""
        if rejim not in self.MODES:
            raise ValueError(f"rejim: {', '.join(self.MODES)}")
        minutes = float(daqiqa if daqiqa is not None else self.mode.get("daqiqa") or self.interval_min)
        if not 1 <= minutes <= 1440:
            raise ValueError("daqiqa: 1 dan 1440 gacha")
        before = {k: self.mode.get(k) for k in ("rejim", "daqiqa")}
        self.mode = {"rejim": rejim, "daqiqa": minutes, "ozgartirilgan": _now(), "kim": who}
        settings = self._load("sozlamalar.json", {})
        first = "kuzatuv" not in settings  # the first explicit choice is audited even if it equals the .env value
        settings["kuzatuv"] = self.mode
        self._save("sozlamalar.json", settings)
        self.status["rejim"] = self.mode
        self.interval_min = minutes
        self.status["interval_daqiqa"] = minutes
        if first or before != {k: self.mode[k] for k in ("rejim", "daqiqa")}:
            self._audit_alert_like("kuzatuv_rejimi", who, ip, before, {"rejim": rejim, "daqiqa": minutes})
        if rejim == "avtomatik":
            self.start()
        else:
            self.stop()
            if (self.status.get("jarayon") or {}).get("manba") == "avtomatik" and self.status.get("tekshirilmoqda"):
                self.stop_poll()  # the automatic check in progress: stops after the current post
        self._wake.set()
        return self.mode

    def _audit_alert_like(self, action: str, who: str, ip: str | None, before: dict | None, after: dict) -> None:
        with open(self.dir / "audit.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"vaqt": _now(), "kim": who, "ip": ip, "amal": action, "manba": "kuzatuv",
                                "oldin": before, "keyin": after}, ensure_ascii=False) + "\n")

    def apply_mode(self) -> None:
        """Server start: the automatic loop only in the automatic mode."""
        self.interval_min = float(self.mode.get("daqiqa") or self.interval_min)
        self.status["interval_daqiqa"] = self.interval_min
        if self.mode["rejim"] == "avtomatik":
            self.start()

    def start(self) -> None:
        self._stop.clear()  # before the check: a loop still finishing its last check goes on
        if self._thread and self._thread.is_alive():
            return
        threading.Thread(target=self.check_token, name="ig-token", daemon=True).start()
        self._thread = threading.Thread(target=self._loop, name="kuzatuv", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def _loop(self) -> None:
        self.status["ishlayapti"] = True
        try:
            self._loop_body()
        finally:
            self.status["ishlayapti"] = False
            self.status["keyingi"] = None

    def _loop_body(self) -> None:
        while not self._stop.is_set():
            if not self.status.get("tekshirilmoqda"):  # a button check is running: this round waits for the next
                try:
                    self.poll_once(source="avtomatik")
                except Exception as e:  # noqa: BLE001
                    self._error(f"tekshiruv: {type(e).__name__}: {e}")
            stopped = (self.status.get("jarayon") or {}).get("toxtatildi")
            last = self.status.get("asl_postlar_tekshirildi") or ""
            due = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=self.ORIGINAL_CHECK_EVERY_H)).isoformat()
            if last < due and not stopped and not self._stop.is_set():
                try:
                    self.check_originals(stop=self._stop)
                except Exception as e:  # noqa: BLE001
                    self._error(f"asl postlar: {type(e).__name__}: {e}")
            if self._stop.is_set():
                break
            if (self.status.get("ig_token") or {}).get("tekshirildi", "") < (
                    dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat():
                self.check_token()
            since = time.monotonic()
            while not self._stop.is_set():  # set_mode() wakes the wait: a new interval counts from the last check
                factor = IG_LIMITER.slow_factor() if any(f.platform == "instagram" for f in self.feeds) else 1.0
                wait = max(5.0, self.interval_min * 60) * factor
                self.status["sekinlashuv"] = factor  # Instagram usage above 80 %: the monitor polls less often
                left = wait - (time.monotonic() - since)
                if left <= 0:
                    break
                self.status["keyingi"] = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=left)).isoformat(
                    timespec="seconds")
                self._wake.wait(left)
                self._wake.clear()

    # -- queue (shapes of web/src/lib/kuzatuv.ts) --
    def case_counts(self, raw: list[dict] | None = None) -> dict:
        """Every count of the Sources list, the Panel and the queue (app/stats.case_counts), in one pass."""
        from .stats import case_counts

        pairs = []
        for a in self._alerts_raw() if raw is None else raw:
            try:
                pairs.append((a, _effective_report(a, self.svc.load(a["hisobot_id"]))))
            except Exception:  # noqa: BLE001 - a report file was removed: the alert is not shown, not counted
                continue
        reports = [r for r in (self.svc.summary(p) for p in (self.svc.data_dir / "reports").glob("*.json")) if r]
        return case_counts(pairs, reports)

    def source_row(self, ch: str, platform: str = "telegram", counts: dict | None = None) -> dict:
        from .stats import source_key

        if platform == "tv":  # live TV channel (app/tv.py): name and source from the TV registry
            info = getattr(getattr(self.svc, "_tv", None), "channels", {}).get(ch, {})
            return {"id": f"tv-{ch}", "platforma": "tv", "nomi": info.get("nom") or ch, "handle": info.get("nom") or ch,
                    "havola": None, "auditoriya": None, "tur": "telekanal", "oxirgi_tekshiruv": "",
                    "faol": bool(info.get("faol")), "tekshirilgan": 0, "qoidabuzarlik": 0, "ochiq": 0,
                    "ochiq_qizil": 0, "ochiq_sariq": 0, "bildirishnomasiz": 0}
        key = ch if platform == "telegram" else f"ig:{ch}"
        m = self.meta.get(key, {})
        active = any(f.platform == platform and ch in f.channels for f in self.feeds)
        c = ((counts if counts is not None else self.case_counts())["manbalar"].get(source_key(platform, ch))
             or {"ochiq_qizil": 0, "ochiq_sariq": 0, "ochiq": 0, "tasdiqlangan": 0, "material": 0,
                 "bildirishnomasiz": 0, "ehtimol": 0})
        common = {"oxirgi_tekshiruv": m.get("oxirgi_tekshiruv") or "", "faol": active,
                  "tekshirilgan": c["material"],  # the analyses in the history (Tarix), 30 days
                  "qoidabuzarlik": c["tasdiqlangan"],  # confirmed by the inspector only
                  "ochiq": c["ochiq"], "ochiq_qizil": c["ochiq_qizil"], "ochiq_sariq": c["ochiq_sariq"],
                  "bildirishnomasiz": c["bildirishnomasiz"], "ehtimol": c.get("ehtimol", 0)}
        if platform == "instagram":
            return {"id": f"ig-{ch}", "platforma": "instagram", "nomi": m.get("nomi") or ch, "handle": f"@{ch}",
                    "havola": f"https://www.instagram.com/{ch}/", "auditoriya": m.get("auditoriya"), "tur": "bloger",
                    **common}
        info = self.svc.engine.channels.get(ch.lower(), {}) if hasattr(self.svc.engine, "channels") else {}
        return {"id": f"tg-{ch}", "platforma": "telegram", "nomi": m.get("nomi") or info.get("nomi") or ch,
                "handle": f"@{ch}", "havola": f"https://t.me/{ch}", "auditoriya": m.get("auditoriya"),
                "tur": info.get("turi") or "boshqa", **common}

    def sources(self) -> list[dict]:
        if self.registry is not None:  # every registered source, the inactive ones too (their history stays)
            alerts = self._alerts_raw()
            counts = self.case_counts(alerts)
            return [self._registry_row(i, alerts, counts) for i in self.registry.all()]
        counts = self.case_counts()
        pairs = [(f.platform, ch) for f in self.feeds for ch in f.channels]
        pairs += [("instagram", k[3:]) if k.startswith("ig:") else ("telegram", k) for k in self.meta]
        return [self.source_row(ch, pl, counts) for pl, ch in dict.fromkeys(pairs)]

    def _registry_row(self, item: dict, alerts: list[dict] | None = None, counts: dict | None = None) -> dict:
        """The queue's source shape (web/src/lib/kuzatuv.ts KuzatuvManbasi) + the registry fields."""
        row = self.source_row(item["username"], item["platforma"], counts)
        alerts = self._alerts_raw() if alerts is None else alerts
        n = sum(1 for a in alerts if a["kanal"] == item["username"] and a.get("platforma", "telegram") == item["platforma"]
                and a.get("holat") not in NOT_COUNTED)  # "Asossiz" / cancelled: in no count
        row.update({"nomi": item.get("nom") or row["nomi"], "faol": item["faol"],
                    "auditoriya": item.get("auditoriya") if item.get("auditoriya") is not None else row["auditoriya"],
                    "oxirgi_tekshiruv": item.get("oxirgi_tekshiruv") or row["oxirgi_tekshiruv"],
                    "username": item["username"], "nom": item.get("nom"), "izoh": item.get("izoh"),
                    "qoshgan": item.get("qoshgan"), "qoshilgan_vaqt": item.get("qoshilgan_vaqt"),
                    "oxirgi_xato": item.get("oxirgi_xato"), "xato": error_card(item.get("oxirgi_xato")),
                    "til": item.get("til") or "aralash",
                    "turi": item.get("turi") or "bloger",
                    "bildirishnomalar": n})
        return row

    def verify_source(self, platform: str, username: str) -> tuple[dict | None, str | None]:
        """Before adding: Instagram -> Business Discovery (IgNotBusiness), Telegram -> the public channel's title.
        A missing token or a network error only gives a warning (the source is saved)."""
        if platform == "instagram":
            src = self.platform_sources.get("instagram")
            if src is None or not hasattr(src, "verify"):
                if isinstance(src, DemoInstagramSource):
                    known = username in src.channels()
                    return ({"nomi": src.titles.get(username), "obunachilar": src.followers.get(username)},
                            None if known else "Demo rejimi: akkaunt Instagram API bilan tekshirilmadi")
                return None, ("Instagram API sozlanmagan (IG_USER_ID / IG_ACCESS_TOKEN): akkaunt tekshirilmadi, "
                              "token qo'yilgach kuzatiladi")
            try:
                return src.verify(username), None
            except IgNotBusiness:
                raise
            except SourceError as e:
                return None, f"Akkaunt tekshirilmadi: {e}"
        if isinstance(self.platform_sources.get("telegram"), (DemoSource, TelethonSource)):
            return None, None  # demo, or an account that may also read private channels: checked on the next poll
        try:
            from .telegram import fetch_channel_info

            info = fetch_channel_info(username)
        except Exception as e:  # noqa: BLE001 - offline: saved, checked on the next poll
            return None, f"Kanal tekshirilmadi ({type(e).__name__}): keyingi tekshiruvda ko'riladi"
        if info is None:
            raise ValueError(f"Ochiq Telegram kanali topilmadi: @{username} (yopiq kanal t.me/s/ orqali ko'rinmaydi)")
        return info, None

    def _alerts_raw(self) -> list[dict]:
        out = []
        for p in (self.dir / "alerts").glob("*.json"):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        return out

    def _full(self, a: dict, report: dict | None = None, earlier: int | None = None,
              counts: dict | None = None) -> dict:
        rep = _effective_report(a, report or self.svc.load(a["hisobot_id"]))
        if a.get("tasnif"):  # older / rule-made alerts stored null lists: the card always gets lists
            a = {**a, "tasnif": {**a["tasnif"], **{k: list(a["tasnif"].get(k) or []) for k in LIST_KEYS}}}
        since = a["yaratilgan"]
        pl = a.get("platforma", "telegram")
        src = self.source_row(a["kanal"], pl, counts)
        if earlier is None:  # one alert: one pass over the files (alerts() counts all of them at once)
            earlier = sum(1 for x in self._alerts_raw() if x["kanal"] == a["kanal"] and x.get("holat") not in NOT_COUNTED
                          and x.get("platforma", "telegram") == pl and x["yaratilgan"] < since)
        return {"id": a["id"], "yaratilgan": a["yaratilgan"], "holat": a["holat"], "oqilgan": a["oqilgan"],
                "izoh": a["izoh"], "manba": src, "material": a["material"],
                "takroriy": earlier, "post_sanasi": a.get("post_sanasi"), "saralash": a.get("saralash", []),
                "video_qolda": bool(a.get("video_qolda")),
                "tasnif": a.get("tasnif"), "kanal": a["kanal"], "post_id": str(a.get("post_id")),
                "ommaviy": a.get("ommaviy"), "tizim_sababi": a.get("tizim_sababi"),
                "qayta_baholash": a.get("qayta_baholash"), "hisobot_tarixi": self.report_history(a),
                "toifa": a.get("toifa"), "tolov": a.get("tolov"),
                "dalil_paketi": self._evidence_card(a), "asl_post": a.get("asl_post"),
                "qamrov": reach(a.get("material") or {}, src),
                "demo": bool(a.get("demo") or (rep.get("dalil") or {}).get("demo")),
                "tahlil_rejimi": mode_label(rep), "hisobot": rep}

    def row(self, a: dict, earlier: int | None = None, counts: dict | None = None) -> dict:
        full = self._full(a, earlier=earlier, counts=counts)
        h = full.pop("hisobot")
        tops = sorted(h.get("topilmalar", []), key=lambda f: (LEVEL_ORDER.get(f["daraja"], 3), len(f["moddalar"])))
        parts = list(dict.fromkeys(p["matn"] for f in tops for p in f.get("parchalar", [])))[:4]
        return {**full, "daraja": h["daraja"], "sarlavha": tops[0]["nomi"] if tops else "Shubhali holat",
                "moddalar": sorted({m for f in h.get("topilmalar", []) for m in f["moddalar"]}),
                "topilmalar": len(h.get("topilmalar", [])), "taxminlar": len(h.get("taxminlar") or []),
                "hisobot_id": h["id"], "parchalar": parts,
                "matn_boshi": (h.get("matn") or "")[:240]}

    def alerts(self, holat: str | None = None, daraja: str | None = None, limit: int = 200,
               platforma: str | None = None) -> dict:
        from bisect import bisect_left

        from .stats import is_likely, is_open

        raw = self._alerts_raw()  # read once (docs/17, T4: before, every row read every file again)
        times: dict[tuple, list[str]] = {}
        for x in raw:
            if x.get("holat") in NOT_COUNTED:  # "Asossiz" / cancelled: not an earlier case
                continue
            times.setdefault((x.get("kanal"), x.get("platforma", "telegram")), []).append(x.get("yaratilgan") or "")
        for v in times.values():
            v.sort()
        counts = self.case_counts(raw)
        rows = []
        for a in raw:
            try:
                same = times.get((a.get("kanal"), a.get("platforma", "telegram")), [])
                rows.append(self.row(a, earlier=bisect_left(same, a.get("yaratilgan") or ""), counts=counts))
            except Exception:  # noqa: BLE001 - a report file was removed: skip the alert
                continue
        if holat == "faol":  # the same rule as the counts (app/stats.is_open)
            rows = [r for r in rows if is_open(r, r["daraja"])]
        elif holat == "ehtimol":  # likely hidden ads waiting for the payment fact (app/stats.is_likely)
            rows = [r for r in rows if is_likely(r)]
        elif holat:
            rows = [r for r in rows if r["holat"] == holat]
        if daraja:
            rows = [r for r in rows if r["daraja"] == daraja]
        if platforma:
            rows = [r for r in rows if r["manba"]["platforma"] == platforma]
        # QIZIL first, then SARIQ; inside a level the widest reach first (views, else followers), then the newest.
        # The reach orders the queue only: it never changes the level.
        rows.sort(key=lambda r: r["yaratilgan"], reverse=True)
        rows.sort(key=lambda r: ((r.get("qamrov") or {}).get("son") or 0), reverse=True)
        rows.sort(key=lambda r: LEVEL_ORDER.get(r["daraja"], 3))
        return {"jami": len(rows), "oqilmagan": sum(1 for r in rows if not r["oqilgan"]), "bildirishnomalar": rows[:limit],
                "sanoqlar": {"navbat": counts["navbat"], "moddalar_7kun": counts["moddalar_7kun"]}}

    def alert_status_for_report(self, rid: str) -> str | None:
        """The alert's state (yangi | korilmoqda | tasdiqlangan | rad_etilgan) for a report, None if no alert:
        the report's fine is shown big only after the inspector confirmed the violation (HTML/PDF)."""
        for a in self._alerts_raw():
            if a.get("hisobot_id") == rid:
                return a.get("holat")
        return None

    def alert(self, aid: str) -> dict | None:
        p = self.dir / "alerts" / f"{aid}.json"
        if not re.fullmatch(r"[0-9a-f]{12}", aid or "") or not p.exists():
            return None
        return self._full(json.loads(p.read_text(encoding="utf-8")))

    def update(self, aid: str, holat: str | None = None, oqilgan: bool | None = None, izoh: str | None = None,
               who: str = "admin", ip: str | None = None) -> dict | None:
        """The inspector's decision. A change of state or note goes to the audit log (who, IP, before -> after)."""
        with self.lock:
            p = self.dir / "alerts" / f"{aid}.json"
            if not re.fullmatch(r"[0-9a-f]{12}", aid or "") or not p.exists():
                return None
            a = json.loads(p.read_text(encoding="utf-8"))
            before = {k: a.get(k) for k in ("holat", "oqilgan", "izoh")}
            if holat is not None:
                if holat not in STATES:
                    raise ValueError(f"holat: {', '.join(STATES)}")
                a["holat"] = holat
                if holat != "yangi":
                    a["oqilgan"] = True
            if oqilgan is not None:
                a["oqilgan"] = bool(oqilgan)
            if izoh is not None:
                a["izoh"] = izoh.strip() or None
            a["ozgartirilgan"] = _now()
            self._save(f"alerts/{aid}.json", a)
            after = {k: a.get(k) for k in ("holat", "oqilgan", "izoh")}
            if before["holat"] != after["holat"] or before["izoh"] != after["izoh"]:  # "read" alone: not audited
                self._audit_alert("holat_ozgardi", aid, who, ip, before, after)
            return self._full(a)


def mode_label(report: dict) -> str:
    """Which provider made the report: "Claude", "Lokal: <model>", "Qoidalar" (rules mode) or "Qoidalar (zaxira)"
    (an LLM was configured but did not answer). Older reports without rejim.provayder: derived from rejim.llm."""
    rejim = report.get("rejim") or {}
    if rejim.get("provayder"):
        return rejim["provayder"]
    if rejim.get("llm") in ("claude", "claude_only") and not rejim.get("llm_xato"):
        return "Claude"
    if rejim.get("llm") == "local" and not rejim.get("llm_xato"):
        return f"Lokal: {rejim.get('llm_model') or 'model'}"
    return "Qoidalar (zaxira)" if rejim.get("llm_xato") else "Qoidalar"


def reach(material: dict, source: dict | None) -> dict:
    """Qamrov: the post's views (Instagram reels view_count, Telegram views); without them the account's followers.
    -> {son, turi: korishlar | obunachilar | None, korishlar, layklar, izohlar, obunachilar}."""
    views = _views(material.get("korishlar"))
    followers = (source or {}).get("auditoriya")
    return {"son": views if views is not None else followers,
            "turi": "korishlar" if views is not None else ("obunachilar" if followers is not None else None),
            "korishlar": views, "layklar": _views(material.get("layklar")), "izohlar": _views(material.get("izohlar")),
            "obunachilar": followers, "yangilandi": material.get("qamrov_yangilandi")}


def _views(v: Any) -> int | None:
    """'12.3K' / '1.2M' / 1234 -> int."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int(v)
    m = re.fullmatch(r"([\d.,]+)\s*([KkMm]?)", str(v).strip())
    if not m:
        return None
    n = float(m.group(1).replace(",", "."))
    return int(n * {"k": 1e3, "m": 1e6}.get(m.group(2).lower(), 1))


def start_from_env(svc: Any) -> Monitor | None:
    """For scripts/serve.py: the monitor with its saved mode (monitoring/sozlamalar.json). Manual (the default): no
    background work, only the buttons. Automatic: a check every N minutes. .env KUZATUV=1 is only the first value."""
    mon = Monitor(svc, Path(svc.data_dir) / "monitoring")
    mon.apply_mode()
    return mon
