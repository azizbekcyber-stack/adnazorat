"""Telegram bot (leader decision, docs/11): a thin client of the local API.

A message -> a request to the local API (AI17_API, default http://127.0.0.1:8000) -> a short Uzbek answer. Reports,
history and PDFs stay in the API, so the bot, the web UI and the history page share them.

  * Telegram Bot API through httpx (no new package): getUpdates (long polling), sendMessage, sendDocument, getFile.
  * Settings (.env): TELEGRAM_BOT_TOKEN (from @BotFather), TELEGRAM_RUXSAT (allowed user ids, comma separated; empty
    = nobody). /start tells the user their id, so the leader can add it. The token is never logged or sent back.
  * Input: text -> analyze/text; photo or image document (caption = izoh_matn) -> analyze/image; video (Bot API
    limit 20 MB) -> analyze/video; a t.me post link or a post forwarded from a channel -> analyze/url;
    /kanal <nom> -> channels/scan (polled); /start, /yordam.
  * Profile (name, descriptions, command menus, no groups) is set on every start: app/bot_profile.py.
  * Answer: level with a colour sign, category, up to 3 findings (name, article, short quote, question for the
    inspector), total sanction, the disclaimer and a "PDF hisobot" button.
  * Material sent to the bot passes through Telegram's servers: fine for the demo; the committee would use an internal
    messenger or an on-prem solution (roadmap).

Two roles (consumer complaints, docs/11 "darvoza"; the bot is open to everybody, leader): users in TELEGRAM_RUXSAT
are inspectors (everything above). Everybody else is a citizen (private chats only); TELEGRAM_FUQARO=0 closes the bot
again (strangers only learn their id). The start is logged as "OCHIQ REJIM" or "yopiq rejim".
  * A citizen's material goes to /api/complaints/submit/* (the API runs the gate, app/complaints.py). The citizen gets
    a short result and the next step only: no report, no articles, no sanctions.
  * Passed the gate -> "send it to the committee staff in your name?" with Yes / No buttons.
  * SARIQ without evidence -> the bot asks for it; the next text or image of that citizen is the evidence (/bekor
    cancels). A caption under the citizen's own photo is evidence too; a forwarded post's caption is the ad's text.
  * The API's outbox is read after every poll: a new complaint goes to every inspector with Confirm / Reject / PDF
    buttons, a decision goes to the citizens who agreed. ADMIN_TOKEN (if set) is sent with these calls.
  * Protections of the open bot (the API checks them as well): 3 materials a minute and 20 a day per citizen, checked
    before a file is downloaded; a citizen's video up to 60 s (Telegram's duration, before the download).
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
import traceback
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

import httpx

API_DEFAULT = "http://127.0.0.1:8000"
TELEGRAM = "https://api.telegram.org"
MAX_BOT_FILE = 20 * 1024 * 1024  # Bot API: getFile downloads files up to 20 MB
MAX_MESSAGE = 4000  # Telegram: 4096 characters per message
QUOTE_LEN = 150
SCAN_WAIT_S = 120.0
LEVELS = {"QIZIL": "🔴 QIZIL: qonunbuzarlik", "SARIQ": "🟡 SARIQ: tekshirish kerak",
          "YASHIL": "🟢 YASHIL: qonunbuzarlik topilmadi"}
POST_LINK = re.compile(r"https?://(?:www\.)?t\.me/(?:s/)?([A-Za-z][A-Za-z0-9_]{3,})/(\d+)")
REPORT_ID = re.compile(r"^[0-9a-f]{12}$")
ONLY_LINK = re.compile(r"^\s*(https?://\S+|(?:www\.)?[\w-]+\.[a-z]{2,}/\S*)\s*$", re.IGNORECASE)
PRIVATE_LINK = re.compile(r"^(?:https?://)?(?:www\.)?t\.me/c/\d+/\d+", re.IGNORECASE)
PRIVATE_POST = ("Bu yopiq kanal yoki guruh posti (t.me/c/...): uni faqat a'zolar ko'radi, ochiq sahifasi yo'q, shuning "
                "uchun bot havoladan o'qiy olmaydi. Postni shu botga forward qiling: video yoki rasmi bilan birga "
                "tekshiraman. Forward taqiqlangan bo'lsa, ekran yozuvini yuboring.")
CHANNEL_LINK = re.compile(r"^(?:https?://)?(?:www\.)?t\.me/(?:s/)?([A-Za-z][A-Za-z0-9_]{3,})/?$", re.IGNORECASE)
ACCOUNT_NAME = re.compile(r"^@?([A-Za-z0-9._]{1,30})$")
INSTAGRAM_ACCOUNT_LINK = re.compile(r"^(?:https?://)?(?:www\.)?instagram\.com/([A-Za-z0-9._]{1,30})/?(?:\?\S*)?$",
                                    re.IGNORECASE)
IG_WAIT_S = 600.0  # the account name for an Instagram link is awaited this long
IG_ASK = ("Bu reel qaysi akkauntniki? Akkaunt nomini yozing, masalan: casino_uz yoki @casino_uz. "
          "(Instagram API postni faqat akkaunt bo'yicha topadi.)")
LINK_CANNOT_OPEN = ("Bu havolani bot ocha olmaydi: TikTok va boshqa saytlardan material yuklab olinmaydi. "
                    "Reklamaning skrinshotini yoki ekran yozuvini (video) shu yerga yuboring, tekshiraman.")
VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/webm"}
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
HELP = ("Reklamani \"Reklama to'g'risida\"gi Qonun (O'RQ-776) bo'yicha tekshiraman.\n\n"
        "Yuboring:\n"
        "• reklama matnini;\n"
        "• rasm yoki skrinshotni (izohi bilan bo'lsa, izoh ham tekshiriladi);\n"
        "• videoni (20 MB gacha);\n"
        "• Telegram post havolasini (https://t.me/kanal/123) yoki kanaldan forward qiling;\n"
        "• /kanal <nom>: kanalning oxirgi postlarini tekshirish.\n\n"
        "Natija yuridik xulosa emas: topilmalarni inspektor tasdiqlaydi.")
DISCLAIMER = "Bu yuridik xulosa emas, topilmalarni inspektor tasdiqlaydi."
ERROR = "Tekshirib bo'lmadi. Birozdan keyin qayta urinib ko'ring."
CITIZEN_HELLO = "Assalomu alaykum! AdNazorat: reklamani qonun bo'yicha tekshiruvchi bot.\n\n"
CITIZEN_HELP = ("Reklama haqida shikoyat qilish uchun yuboring:\n"
                "• reklama rasmini yoki skrinshotini;\n"
                "• videoni (20 MB gacha);\n"
                "• reklama matnini yoki Telegram post havolasini (https://t.me/kanal/123), yoki postni forward qiling.\n\n"
                "Tizim avval tekshiradi. Qoidabuzarlik belgisi bor reklama sizning roziligingiz bilan qo'mita xodimiga "
                "yuboriladi. Telefon raqamingiz so'ralmaydi.")
EVIDENCE_ASK = "\n\nDalilni shu yerga yuboring (rasm yoki matn). Bekor qilish: /bekor"
EVIDENCE_WAIT_S = 1800.0  # a SARIQ draft waits this long for the citizen's evidence
OUTBOX_EVERY_S = 10  # getUpdates long-poll timeout: the outbox is read between polls
WORKERS = 4  # updates handled at the same time (different users); one user's updates stay in order
SHORT_DETAIL = (400, 403, 404, 409, 413, 415, 422, 429, 502)  # the API's own short Uzbek message is shown as is

log = logging.getLogger("ai17.bot")


class BotError(RuntimeError):
    pass


def parse_allowed(value: str | None) -> set[int]:
    """TELEGRAM_RUXSAT: "123, 456" -> {123, 456}; empty -> nobody."""
    return {int(x) for x in re.split(r"[,\s]+", value or "") if x.strip().lstrip("-").isdigit()}


def post_link(text: str | None) -> str | None:
    """The first public Telegram post link in a text, as https://t.me/<kanal>/<id>."""
    m = POST_LINK.search(text or "")
    return f"https://t.me/{m.group(1)}/{m.group(2)}" if m else None


def link_problem(text: str | None, inspector: bool) -> str | None:
    """A message that is only a link the bot cannot check (not a t.me post) -> what to send instead; else None.
    Without this the link itself was analysed as ad text ("not an ad")."""
    m = ONLY_LINK.match(text or "")
    if not m or post_link(m.group(1)):
        return None
    if PRIVATE_LINK.match(m.group(1)):
        return PRIVATE_POST
    ch = CHANNEL_LINK.match(m.group(1))
    if ch:
        return (f"Bu kanal havolasi. Kanalning oxirgi postlari: /kanal {ch.group(1)}. Bitta post uchun post havolasini "
                f"yuboring (https://t.me/{ch.group(1)}/123)." if inspector else
                "Bu kanal havolasi. Reklama qilingan postning havolasini yuboring (postni bosib ushlab, \"Copy link\"): "
                f"https://t.me/{ch.group(1)}/123 kabi, yoki postni forward qiling.")
    return LINK_CANNOT_OPEN


def instagram_link(text: str | None) -> tuple[str, str | None] | None:
    """A message that is only an Instagram post/reel link -> (link, account in the link or None)."""
    from .link_check import IG_POST_RE, IG_RESERVED

    m = IG_POST_RE.match((text or "").strip())
    if not m:
        return None
    user = m.group(1)
    return (text or "").strip(), (user.lower() if user and user.lower() not in IG_RESERVED else None)


def instagram_account(text: str | None) -> str | None:
    """ "casino_uz", "@casino_uz" or "instagram.com/casino_uz" -> "casino_uz"; anything else -> None."""
    m = INSTAGRAM_ACCOUNT_LINK.match((text or "").strip()) or ACCOUNT_NAME.match((text or "").strip())
    return m.group(1).lower() if m else None


def forward_link(message: dict) -> str | None:
    """A post forwarded from a public channel -> its link (Bot API forward_origin; older forward_from_chat)."""
    origin = message.get("forward_origin") or {}
    if origin.get("type") == "channel":
        username = (origin.get("chat") or {}).get("username")
        if username and origin.get("message_id"):
            return f"https://t.me/{username}/{origin['message_id']}"
    chat = message.get("forward_from_chat") or {}
    if chat.get("type") == "channel" and chat.get("username") and message.get("forward_from_message_id"):
        return f"https://t.me/{chat['username']}/{message['forward_from_message_id']}"
    return None


def _short(text: str, n: int = QUOTE_LEN) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _som(x: float) -> str:
    return f"{int(x):,}".replace(",", " ")


def format_sanction(s: dict | None) -> str | None:
    if not s or not s.get("bhm"):
        return None
    lo, hi = s["bhm"][0], s["bhm"][-1]
    slo, shi = (s.get("som") or [0, 0])[0], (s.get("som") or [0, 0])[-1]
    bhm = f"{lo:g}" if lo == hi else f"{lo:g}–{hi:g}"
    som = _som(slo) if slo == shi else f"{_som(slo)}–{_som(shi)}"
    return f"Jami sanksiya: {bhm} BHM ({som} so'm)" + (f". {s['izoh']}" if s.get("izoh") else "")


def checked_line(rep: dict) -> str:
    """What the system actually read, so an inspector sees a short answer is not an unchecked one."""
    if rep.get("kirish_turi") == "video" and rep.get("video"):
        v = rep["video"]
        return (f"Tekshirildi: video {v.get('davomiylik_s', 0):g} s (nutq va {v.get('olingan_kadrlar', 0)} ta kadr "
                f"yozuvi)")
    n = len(" ".join((rep.get("matn") or "").split()))
    if rep.get("ocr") is not None or rep.get("kirish_turi") == "rasm":
        return f"Tekshirildi: rasm (OCR) va matn, {n} belgi"
    return f"Tekshirildi: matn, {n} belgi"


def format_report(rep: dict) -> str:
    """A report of the API (models/namuna_natija.json format) as a short Uzbek message."""
    lines = [LEVELS.get(rep.get("daraja", ""), rep.get("daraja", "")),
             f"Kategoriya: {(rep.get('kategoriya') or 'boshqa').replace('_', ' ')}"]
    lines.append(checked_line(rep))
    note = (rep.get("dalil") or {}).get("video_qolda")
    if note:
        lines.append(f"⚠️ {note}")
    found = rep.get("topilmalar") or []
    for i, f in enumerate(found[:3], 1):
        arts = ", ".join(f"{a}-m." for a in f.get("moddalar") or [])
        lines.append("")
        lines.append(f"{i}. {f.get('nomi') or f.get('qoida_id')}" + (f" ({arts})" if arts else ""))
        quotes = f.get("iqtiboslar") or []
        if quotes and quotes[0].get("iqtibos"):
            lines.append(f"   «{_short(quotes[0]['iqtibos'])}»")
        if f.get("savol"):
            lines.append(f"   Savol: {f['savol']}")
        if f.get("kadrlar"):
            lines.append(f"   Kadr: {f['kadrlar'][0].get('vaqt_s', 0):g} s")
    if len(found) > 3:
        lines.append(f"\n… yana {len(found) - 3} ta topilma PDF hisobotda")
    if not found and rep.get("daraja") == "YASHIL":
        notes = rep.get("eslatmalar") or []
        if notes:
            lines.append("")
            lines.append(_short(str(notes[0].get("matn") if isinstance(notes[0], dict) else notes[0]), 300))
    sanction = format_sanction(rep.get("sanksiya"))
    if sanction:
        lines.append("")
        lines.append(sanction)
    lines.append("")
    lines.append("⚠️ " + (rep.get("ogohlantirish") or DISCLAIMER))
    text = "\n".join(lines)
    return text if len(text) <= MAX_MESSAGE else text[: MAX_MESSAGE - 1] + "…"


def format_scan(job: dict) -> str:
    n = job.get("natija") or {}
    if job.get("holat") != "tayyor" or not n:
        return f"Kanal @{job.get('kanal')}: tekshirib bo'lmadi."
    lv = n.get("daraja") or {}
    lines = [f"Kanal @{job.get('kanal')} ({n.get('manba')}): {n.get('postlar', 0)} ta post, "
             f"{n.get('reklama_postlar', 0)} tasi reklama",
             f"🔴 {lv.get('QIZIL', 0)}  🟡 {lv.get('SARIQ', 0)}  🟢 {lv.get('YASHIL', 0)}",
             f"Qoidabuzarlik ulushi: {round(100 * float(n.get('qoidabuzarlik_ulushi') or 0))}%"]
    top = sorted((n.get("qoidalar") or {}).items(), key=lambda kv: -kv[1])[:3]
    if top:
        lines.append("Ko'p uchragan: " + ", ".join(f"{k} ({v})" for k, v in top))
    for r in (n.get("takroriy_shoshirish") or [])[:2]:
        lines.append(f"Takroriy shoshirish: \"{r.get('ibora')}\" {r.get('kunlar_soni')} kunda")
    lines.append("")
    lines.append("⚠️ " + DISCLAIMER)
    return "\n".join(lines)


def parse_switch(value: str | None, default: bool = True) -> bool:
    """TELEGRAM_FUQARO: empty -> default; 0, false, no, off, yo'q -> False; anything else -> True."""
    v = (value or "").strip().lower()
    if not v:
        return default
    return v not in ("0", "false", "no", "off", "yo'q", "yoq")


class Bot:
    def __init__(self, token: str, allowed: set[int], api: str = API_DEFAULT, client: httpx.Client | None = None,
                 citizens: bool = False, admin_token: str | None = None):
        if not token:
            raise BotError("TELEGRAM_BOT_TOKEN berilmagan (.env)")
        self._token = token
        self.allowed = set(allowed)
        self.api = api.rstrip("/")
        self.http = client or httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0))
        self.offset = 0
        self.citizens = citizens  # open bot: everybody outside TELEGRAM_RUXSAT is a citizen
        self._admin_token = admin_token or None
        self.waiting: dict[int, tuple[str, float]] = {}  # citizen -> (SARIQ draft waiting for evidence, deadline)
        self.recent: dict[int, list[float]] = {}  # citizen -> times of materials today (checked before downloads)
        self.ig_waiting: dict[int, tuple[str, float]] = {}  # user -> (Instagram link waiting for its account, deadline)
        # updates run in WORKERS threads (docs/17, T2): one citizen's video does not keep everybody waiting. Each
        # user has a queue with at most one worker on it: their messages are handled one by one, in order.
        self.pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="bot")
        self.queues: dict[Any, deque] = {}
        self.queues_lock = threading.Lock()

    # ------------------------------------------------------------------ Telegram
    def _hide(self, text: str) -> str:
        text = str(text).replace(self._token, "***")
        return text.replace(self._admin_token, "***") if self._admin_token else text

    def tg(self, method: str, *, files: dict | None = None, **params) -> Any:
        url = f"{TELEGRAM}/bot{self._token}/{method}"
        try:
            if files:
                r = self.http.post(url, data={k: str(v) for k, v in params.items()}, files=files)
            else:
                r = self.http.post(url, json=params)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise BotError(f"Telegram {method}: {self._hide(type(e).__name__)}") from None
        if not data.get("ok"):
            raise BotError(f"Telegram {method}: {self._hide(data.get('description', 'xato'))}")
        return data.get("result")

    def send(self, chat_id: int, text: str, report_id: str | None = None,
             buttons: list[list[dict]] | None = None) -> None:
        params: dict[str, Any] = {"chat_id": chat_id, "text": text[:4096], "disable_web_page_preview": True}
        if report_id:
            buttons = (buttons or []) + [[{"text": "📄 PDF hisobot", "callback_data": f"pdf:{report_id}"}]]
        if buttons:
            params["reply_markup"] = {"inline_keyboard": buttons}
        self.tg("sendMessage", **params)

    def drop_buttons(self, message: dict | None) -> None:
        """After a Yes/No or Confirm/Reject press: the buttons go away, a second press cannot happen."""
        chat = ((message or {}).get("chat") or {}).get("id")
        if chat is None or not (message or {}).get("message_id"):
            return
        try:
            self.tg("editMessageReplyMarkup", chat_id=chat, message_id=message["message_id"],
                    reply_markup={"inline_keyboard": []})
        except BotError:
            pass

    def download(self, file_id: str, size: int | None = None) -> bytes:
        if size and size > MAX_BOT_FILE:
            raise BotError("katta")
        info = self.tg("getFile", file_id=file_id)
        if (info.get("file_size") or 0) > MAX_BOT_FILE:
            raise BotError("katta")
        r = self.http.get(f"{TELEGRAM}/file/bot{self._token}/{info['file_path']}")
        if r.status_code != 200:
            raise BotError("Telegram fayli olinmadi")
        return r.content

    # ------------------------------------------------------------------ API
    def call_api(self, method: str, path: str, **kw) -> httpx.Response:
        if path.startswith("/api/complaints") and self._admin_token:  # the API lets only the bot speak for citizens
            kw["headers"] = {"X-Admin-Token": self._admin_token, **(kw.get("headers") or {})}
        try:
            return self.http.request(method, f"{self.api}{path}", **kw)
        except httpx.HTTPError as e:
            raise BotError(f"API: {type(e).__name__}") from None

    def report_or_error(self, r: httpx.Response, statuses: tuple[int, ...] = (400, 404, 413, 415, 422)
                        ) -> tuple[dict | None, str | None]:
        if r.status_code == 200:
            return r.json(), None
        detail = None
        try:
            detail = r.json().get("detail")
        except ValueError:
            pass
        if r.status_code in statuses and isinstance(detail, str) and len(detail) < 200:
            return None, detail  # the API's own short Uzbek message (format, size, broken file...)
        return None, ERROR

    def admin_headers(self, who: str | None = None) -> dict[str, str]:
        h = {"X-Admin-Token": self._admin_token} if self._admin_token else {}
        if who:
            h["X-Admin-Ism"] = quote(who[:100])  # the API unquotes it (non-ASCII names)
        return h

    # ------------------------------------------------------------------ handlers
    def handle(self, update: dict) -> None:
        """One update. No error stops the bot (docs/17, X6): it is logged (token hidden) and the user gets a short
        message."""
        try:
            if "callback_query" in update:
                self.on_callback(update["callback_query"])
            elif "message" in update:
                self.on_message(update["message"])
        except BotError as e:
            log.warning("xato: %s", self._hide(str(e)))
            self._apologise(update, "Fayl juda katta: bot 20 MB gacha qabul qiladi." if str(e) == "katta" else ERROR)
        except Exception:  # noqa: BLE001 - a broken answer or a strange update: the next updates still work
            log.error("kutilmagan xato: %s", self._hide(traceback.format_exc()))
            self._apologise(update, ERROR)

    def _apologise(self, update: dict, text: str) -> None:
        chat = (((update.get("message") or (update.get("callback_query") or {}).get("message") or {})
                 .get("chat") or {}).get("id"))
        if chat is not None:
            try:
                self.send(chat, text)
            except Exception:  # noqa: BLE001 - Telegram itself is down: nothing more to do
                pass

    def on_message(self, msg: dict) -> None:
        chat = msg["chat"]["id"]
        user = (msg.get("from") or {}).get("id")
        text = msg.get("text") or ""
        if user not in self.allowed:
            if self.citizens and user is not None:
                if (msg.get("chat") or {}).get("type", "private") == "private":
                    self.on_citizen(msg, user)  # groups are ignored: the open bot answers citizens in private only
                return
            self.send(chat, f"Sizga ruxsat yo'q. ID: {user}\nUni liderga yuboring, ro'yxatga qo'shadi.")
            return
        if text.startswith("/start"):
            self.send(chat, f"Assalomu alaykum! AdNazorat, inspektor rejimi. ID: {user}\n\n{HELP}")
            return
        if text.startswith(("/yordam", "/help")):
            self.send(chat, HELP)
            return
        if text.startswith("/kanal"):
            self.scan(chat, text.split(maxsplit=1)[1] if len(text.split(maxsplit=1)) > 1 else "")
            return
        if self.instagram_step(chat, user, msg, None):
            return
        caption = msg.get("caption") or ""
        link = forward_link(msg) or post_link(text) or (post_link(caption) if not (msg.get("photo") or msg.get("video")) else None)
        doc = msg.get("document") or {}
        mime = (doc.get("mime_type") or "").lower()
        problem = None if (link or msg.get("photo") or doc or msg.get("video")) else link_problem(text, True)
        if problem:
            self.send(chat, problem)
        elif link:
            self.answer(chat, self.call_api("POST", "/api/analyze/url", json={"havola": link}))
        elif msg.get("photo"):
            best = max(msg["photo"], key=lambda p: p.get("file_size") or p.get("width", 0) * p.get("height", 0))
            self.media(chat, best["file_id"], best.get("file_size"), "image/jpeg", "/api/analyze/image", caption)
        elif doc and mime in IMAGE_TYPES:
            self.media(chat, doc["file_id"], doc.get("file_size"), mime, "/api/analyze/image", caption)
        elif msg.get("video") or (doc and mime in VIDEO_TYPES):
            v = msg.get("video") or doc
            vmime = (v.get("mime_type") or "video/mp4").lower()
            if vmime not in VIDEO_TYPES:
                self.send(chat, "Video formati qo'llanmaydi: mp4, mov yoki webm yuboring.")
                return
            self.send(chat, "Video tekshirilmoqda, bu bir necha soniya oladi…")
            self.media(chat, v["file_id"], v.get("file_size"), vmime, "/api/analyze/video", caption)
        elif doc:
            self.send(chat, "Bu fayl turi qo'llanmaydi: rasm (jpg, png, webp) yoki video (mp4, mov, webm) yuboring.")
        elif text.strip():
            self.answer(chat, self.call_api("POST", "/api/analyze/text", json={"matn": text}))
        else:
            self.send(chat, HELP)

    def media(self, chat: int, file_id: str, size: int | None, mime: str, path: str, caption: str) -> None:
        data = self.download(file_id, size)
        params = {"izoh_matn": caption} if caption else {}
        self.answer(chat, self.call_api("POST", path, content=data, headers={"Content-Type": mime}, params=params,
                                        timeout=300.0))

    def answer(self, chat: int, r: httpx.Response) -> None:
        rep, err = self.report_or_error(r, SHORT_DETAIL)  # e.g. 502 "Post olinmadi"
        if err:
            self.send(chat, err)
            return
        self.send(chat, format_report(rep), rep.get("id"))

    def scan(self, chat: int, name: str) -> None:
        name = name.strip()
        if not name:
            self.send(chat, "Kanal nomini yozing: /kanal texnomart")
            return
        r = self.call_api("POST", "/api/channels/scan", json={"kanal": name, "limit": 40})
        if r.status_code not in (200, 202):
            _, err = self.report_or_error(r, SHORT_DETAIL)
            self.send(chat, err or ERROR)
            return
        job = r.json()
        self.send(chat, f"Kanal @{job.get('kanal')} tekshirilmoqda…")
        deadline = time.monotonic() + SCAN_WAIT_S
        while job.get("holat") not in ("tayyor", "xato") and time.monotonic() < deadline:
            time.sleep(2.0)
            job = self.call_api("GET", f"/api/channels/{job['id']}").json()
        self.send(chat, format_scan(job))

    # ------------------------------------------------------------------ citizens (open bot, docs/11)
    # ------------------------------------------------------------------ Instagram (the API's Graph API token)
    def instagram_step(self, chat: int, user: int, msg: dict, citizen: dict | None) -> bool:
        """An Instagram post link, or the account name the bot asked for. True if the message was handled here.
        The API finds a post by its account (Business Discovery), so a link without one makes the bot ask."""
        text = (msg.get("text") or "").strip()
        if msg.get("photo") or msg.get("video") or msg.get("document"):
            self.ig_waiting.pop(user, None)
            return False
        ig = instagram_link(text)
        if ig:
            url, account = ig
            if not account:
                self.ig_waiting[user] = (url, time.monotonic() + IG_WAIT_S)
                self.send(chat, IG_ASK)
                return True
            self.instagram(chat, user, url, account, citizen)
            return True
        pending = self.ig_waiting.pop(user, None)
        account = instagram_account(text)
        if pending and pending[1] > time.monotonic() and account:
            self.instagram(chat, user, pending[0], account, citizen)
            return True
        if account is not None and INSTAGRAM_ACCOUNT_LINK.match(text):
            self.send(chat, "Bu akkaunt havolasi. Bitta post yoki reel havolasini yuboring "
                            "(postda \"Ulashish\" → \"Havolani nusxalash\").")
            return True
        return False

    def instagram(self, chat: int, user: int, url: str, account: str, citizen: dict | None) -> None:
        if citizen is not None and not self.citizen_rate_ok(chat, user):
            return
        self.send(chat, f"Instagram post @{account} akkauntidan olinmoqda va tekshirilmoqda, bu 1-3 daqiqa oladi…")
        body = {"havola": url, "akkaunt": account}
        if citizen is None:
            self.answer(chat, self.call_api("POST", "/api/analyze/url", json=body, timeout=600.0))
        else:
            self.citizen_answer(chat, user, self.call_api("POST", "/api/complaints/submit/text",
                                                          json={**citizen, **body}, timeout=600.0))

    def citizen_rate_ok(self, chat: int, user: int) -> bool:
        """The API's per-citizen limits, checked here too before anything is downloaded from Telegram."""
        from .complaints import MATERIAL_PER_DAY, MATERIAL_PER_MINUTE, too_many_text

        now = time.time()

        def day(t: float) -> str:
            return time.strftime("%Y-%m-%d", time.gmtime(t + 5 * 3600))  # Tashkent

        times = [t for t in self.recent.get(user, []) if day(t) == day(now)]
        if len(times) >= MATERIAL_PER_DAY:
            self.send(chat, too_many_text("kun", MATERIAL_PER_DAY))
            return False
        if sum(1 for t in times if now - t < 60) >= MATERIAL_PER_MINUTE:
            self.send(chat, too_many_text("daqiqa", MATERIAL_PER_MINUTE))
            return False
        self.recent[user] = times + [now]
        return True

    def on_citizen(self, msg: dict, user: int) -> None:
        """A citizen: material -> the gate (/api/complaints/submit/*) -> a short answer and the next step."""
        from .complaints import CITIZEN_VIDEO_MAX_S

        chat = msg["chat"]["id"]
        text = msg.get("text") or ""
        caption = msg.get("caption") or ""
        if text.startswith(("/start", "/yordam", "/help")):
            self.waiting.pop(user, None)
            self.send(chat, (CITIZEN_HELLO if text.startswith("/start") else "") + CITIZEN_HELP)
            return
        if text.startswith("/bekor"):
            self.send(chat, "Bekor qilindi." if self.waiting.pop(user, None) else CITIZEN_HELP)
            return
        if text.startswith("/"):
            self.send(chat, CITIZEN_HELP)  # inspector commands (/kanal ...) are not for citizens
            return
        username = (msg.get("from") or {}).get("username")
        if self.instagram_step(chat, user, msg, {"telegram_id": user, **({"username": username} if username else {})}):
            self.waiting.pop(user, None)
            return
        doc = msg.get("document") or {}
        mime = (doc.get("mime_type") or "").lower()
        if msg.get("photo"):
            image = max(msg["photo"], key=lambda p: p.get("file_size") or p.get("width", 0) * p.get("height", 0))
        else:
            image = doc if doc and mime in IMAGE_TYPES else None
        video = msg.get("video") or (doc if doc and mime in VIDEO_TYPES else None)
        link = forward_link(msg) or post_link(text) or (post_link(caption) if not (image or video) else None)
        pending = self.waiting.get(user)
        if pending and pending[1] < time.monotonic():
            self.waiting.pop(user, None)
            pending = None
        if pending and not link and not video and (image or text.strip()):
            self.evidence(chat, user, pending[0], image, msg, text)
            return
        self.waiting.pop(user, None)  # a new material instead of evidence: the old request is dropped
        if doc and not image and not video:
            self.send(chat, "Bu fayl turi qo'llanmaydi: rasm (jpg, png, webp) yoki video (mp4, mov, webm) yuboring.")
            return
        if not (link or image or video or text.strip()):
            self.send(chat, CITIZEN_HELP)
            return
        problem = None if (link or image or video) else link_problem(text, False)
        if problem:
            self.send(chat, problem)  # before the rate limit: nothing was checked
            return
        if video:
            vmime = (video.get("mime_type") or "video/mp4").lower()
            if vmime not in VIDEO_TYPES:
                self.send(chat, "Video formati qo'llanmaydi: mp4, mov yoki webm yuboring.")
                return
            if (video.get("duration") or 0) > CITIZEN_VIDEO_MAX_S:
                self.send(chat, f"Video {CITIZEN_VIDEO_MAX_S:.0f} soniyagacha bo'lsin: reklama qismini qirqib "
                                f"yuboring.")
                return
        if not self.citizen_rate_ok(chat, user):
            return
        username = (msg.get("from") or {}).get("username")
        who: dict[str, Any] = {"telegram_id": user, **({"username": username} if username else {})}
        forwarded = any(msg.get(k) for k in ("forward_origin", "forward_from", "forward_from_chat",
                                             "forward_sender_name"))
        # a forwarded post's caption is the ad's own text; under the citizen's own photo it is the citizen's word
        params = dict(who, **({("izoh_matn" if forwarded else "dalil_matn"): caption} if caption else {}))
        if link:
            r = self.call_api("POST", "/api/complaints/submit/text", json={**who, "havola": link})
        elif image:
            data = self.download(image["file_id"], image.get("file_size"))
            r = self.call_api("POST", "/api/complaints/submit/image", content=data, params=params, timeout=300.0,
                              headers={"Content-Type": "image/jpeg" if msg.get("photo") else mime})
        elif video:
            self.send(chat, "Video tekshirilmoqda, bu bir-ikki daqiqa oladi…")
            data = self.download(video["file_id"], video.get("file_size"))
            r = self.call_api("POST", "/api/complaints/submit/video", content=data, params=params, timeout=600.0,
                              headers={"Content-Type": (video.get("mime_type") or "video/mp4").lower()})
        else:
            r = self.call_api("POST", "/api/complaints/submit/text", json={**who, "matn": text})
        self.citizen_answer(chat, user, r)

    def evidence(self, chat: int, user: int, draft_id: str, image: dict | None, msg: dict, text: str) -> None:
        if image:
            mime = "image/jpeg" if msg.get("photo") else (image.get("mime_type") or "image/jpeg").lower()
            r = self.call_api("POST", f"/api/complaints/drafts/{draft_id}/evidence/image", params={"telegram_id": user},
                              content=self.download(image["file_id"], image.get("file_size")),
                              headers={"Content-Type": mime}, timeout=120.0)
        else:
            r = self.call_api("POST", f"/api/complaints/drafts/{draft_id}/evidence",
                              json={"telegram_id": user, "matn": text})
        if r.status_code != 422:  # 422: too short, the citizen may try again
            self.waiting.pop(user, None)
        self.citizen_answer(chat, user, r)

    def citizen_answer(self, chat: int, user: int, r: httpx.Response) -> None:
        d, err = self.report_or_error(r, SHORT_DETAIL)
        if err:
            self.send(chat, err)
            return
        text = d.get("xabar") or ERROR
        if d.get("malumot"):  # what was found, risks, rights (app/complaints.py citizen_info); the question last
            text = f"{d['malumot']}\n\n{text}"
        buttons = None
        draft = d.get("qoralama") or ""
        if d.get("holat") == "rozilik_kutilmoqda" and REPORT_ID.match(draft):
            buttons = [[{"text": "✅ Ha, yuboring", "callback_data": f"roz:{draft}:1"},
                        {"text": "❌ Yo'q", "callback_data": f"roz:{draft}:0"}]]
        elif d.get("dalil_kerak") and REPORT_ID.match(draft):
            self.waiting[user] = (draft, time.monotonic() + EVIDENCE_WAIT_S)
            text += EVIDENCE_ASK
        self.send(chat, text, buttons=buttons)

    def consent(self, chat: int, user: int, data: str, message: dict) -> None:
        _, draft, answer = (data.split(":") + ["", ""])[:3]
        if not REPORT_ID.match(draft) or answer not in ("0", "1"):
            return
        r = self.call_api("POST", f"/api/complaints/drafts/{draft}/consent",
                          json={"telegram_id": user, "rozi": answer == "1"})
        self.drop_buttons(message)
        d, err = self.report_or_error(r, SHORT_DETAIL)
        self.send(chat, err or (d or {}).get("xabar") or ERROR)

    def decide(self, chat: int, who: dict, data: str, message: dict) -> None:
        """An inspector's Confirm / Reject under a new complaint's message."""
        _, cid, verdict = (data.split(":") + ["", ""])[:3]
        if not REPORT_ID.match(cid) or verdict not in ("t", "r"):
            return
        name = f"@{who['username']}" if who.get("username") else f"Telegram {who.get('id')}"
        r = self.call_api("POST", f"/api/complaints/{cid}", headers=self.admin_headers(name),
                          json={"qaror": "tasdiqlash" if verdict == "t" else "rad_etish"})
        d, err = self.report_or_error(r, SHORT_DETAIL)
        if err:
            self.send(chat, err)
            return
        self.drop_buttons(message)
        done = "tasdiqlandi ✅" if d.get("holat") == "tasdiqlangan" else "rad etildi ❌"
        self.send(chat, f"Shikoyat #{cid} {done}. Fuqaroga xabar yuboriladi.")

    def deliver(self, limit: int = 50) -> int:
        """The API's outbox: a new complaint -> every inspector (Confirm / Reject / PDF), a decision -> its citizens."""
        try:
            r = self.call_api("GET", "/api/complaints/outbox", params={"limit": limit}, headers=self.admin_headers(),
                              timeout=10.0)
            items = (r.json().get("xabarlar") or []) if r.status_code == 200 else []
        except (BotError, ValueError):
            return 0
        done = 0
        for m in items:
            if not REPORT_ID.match(str(m.get("id") or "")):
                continue
            cid, rid = str(m.get("shikoyat") or ""), str(m.get("hisobot") or "")
            targets: list[int] = []
            buttons = None
            if m.get("kimga") == "fuqaro" and m.get("telegram_id"):
                targets = [int(m["telegram_id"])]
            elif m.get("kimga") == "inspektor":
                targets = sorted(self.allowed)  # a private chat's id is the user's id
                if REPORT_ID.match(cid):
                    buttons = [[{"text": "✅ Tasdiqlash", "callback_data": f"shk:{cid}:t"},
                                {"text": "❌ Rad etish", "callback_data": f"shk:{cid}:r"}]]
            for chat in targets:
                try:
                    self.send(chat, m.get("matn") or "", report_id=rid if buttons and REPORT_ID.match(rid) else None,
                              buttons=buttons)
                except BotError as e:  # a blocked bot or a deleted chat: not retried
                    log.warning("xabar yetkazilmadi: %s", self._hide(str(e)))
            try:
                self.call_api("POST", f"/api/complaints/outbox/{m['id']}/ack", headers=self.admin_headers(),
                              timeout=10.0)
            except BotError:
                pass
            done += 1
        return done

    def on_callback(self, cb: dict) -> None:
        user = (cb.get("from") or {}).get("id")
        message = cb.get("message") or {}
        chat = (message.get("chat") or {}).get("id")
        self.tg("answerCallbackQuery", callback_query_id=cb["id"])
        data = cb.get("data") or ""
        if chat is None or user is None:
            return
        if data.startswith("roz:"):
            if self.citizens or user in self.allowed:
                self.consent(chat, user, data, message)
            return
        if user not in self.allowed:
            return  # PDF and decisions are for inspectors only
        if data.startswith("shk:"):
            self.decide(chat, cb.get("from") or {}, data, message)
        elif data.startswith("pdf:") and REPORT_ID.match(data[4:]):
            r = self.call_api("GET", f"/api/reports/{data[4:]}/pdf", timeout=120.0)
            if r.status_code != 200 or not r.content.startswith(b"%PDF"):
                self.send(chat, "PDF tayyorlanmadi (serverda Edge yoki Chrome kerak).")
                return
            self.tg("sendDocument", chat_id=chat,
                    files={"document": (f"hisobot_{data[4:]}.pdf", r.content, "application/pdf")})

    # ------------------------------------------------------------------ loop
    def poll_once(self, timeout: int = 30) -> int:
        updates = self.tg("getUpdates", offset=self.offset, timeout=timeout,
                          allowed_updates=["message", "callback_query"]) or []
        for u in updates:
            self.offset = max(self.offset, int(u["update_id"]) + 1)
            self.dispatch(u)
        return len(updates)

    @staticmethod
    def _user_of(update: dict) -> Any:
        src = update.get("message") or update.get("callback_query") or {}
        return (src.get("from") or {}).get("id")

    def dispatch(self, update: dict) -> None:
        """Queue the update behind the same user's earlier ones; start a worker if that user has none."""
        user = self._user_of(update)
        with self.queues_lock:
            q = self.queues.setdefault(user, deque())
            q.append(update)
            if len(q) > 1:
                return  # this user's worker takes it after the earlier ones
        self.pool.submit(self._drain, user)

    def _drain(self, user: Any) -> None:
        while True:
            with self.queues_lock:
                update = self.queues[user][0]
            try:
                self.handle(update)  # never raises (X6)
            finally:
                with self.queues_lock:
                    q = self.queues[user]
                    q.popleft()
                    if not q:
                        del self.queues[user]
                        return

    def run(self) -> None:
        mode = ("OCHIQ REJIM: ruxsat ro'yxatidan tashqaridagi har kim fuqaro (shikoyat darvozasi)" if self.citizens
                else "yopiq rejim: faqat ruxsat ro'yxati")
        log.info("bot ishga tushdi; %s; API %s; inspektorlar: %d", mode, self.api, len(self.allowed))
        self.profile()
        while True:
            self.step()

    def profile(self) -> None:
        """Name, descriptions, command menus and settings (app/bot_profile.py); never stops the bot."""
        from .bot_profile import apply_profile

        try:
            changed = apply_profile(self)
            log.info("profil: %s", ", ".join(changed) if changed else "o'zgarish yo'q")
        except Exception:  # noqa: BLE001 - the profile is decoration
            log.warning("profil qo'yilmadi: %s", self._hide(traceback.format_exc()))

    def step(self) -> None:
        """One long poll and the outbox. Errors are logged and the loop goes on (docs/17, X6)."""
        try:
            self.poll_once(timeout=OUTBOX_EVERY_S)
            self.deliver()
        except BotError as e:
            log.warning("%s", self._hide(str(e)))
            time.sleep(3.0)
        except Exception:  # noqa: BLE001 - e.g. a non-JSON answer of Telegram: wait a little, try again
            log.error("kutilmagan xato: %s", self._hide(traceback.format_exc()))
            time.sleep(3.0)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx logs request URLs, and the URL holds the token
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    allowed = parse_allowed(os.environ.get("TELEGRAM_RUXSAT"))
    api = os.environ.get("AI17_API", API_DEFAULT)
    citizens = parse_switch(os.environ.get("TELEGRAM_FUQARO"), default=True)  # open bot (leader); 0 closes it
    if not token:
        print("TELEGRAM_BOT_TOKEN berilmagan: .env fayliga yozing (@BotFather beradi).")
        return 1
    if not allowed:
        print("Ogohlantirish: TELEGRAM_RUXSAT bo'sh: inspektor yo'q"
              + (", yangi shikoyatlar haqidagi xabarni hech kim olmaydi." if citizens else ", hech kimga ruxsat yo'q.")
              + " Inspektor ID'sini .env dagi TELEGRAM_RUXSAT ga qo'shing va botni qayta ishga tushiring.")
    try:
        httpx.get(f"{api.rstrip('/')}/api/health", timeout=5.0).raise_for_status()
    except httpx.HTTPError:
        print(f"Ogohlantirish: API javob bermadi ({api}). Avval scripts/serve.py ni ishga tushiring.")
    Bot(token, allowed, api, citizens=citizens,
        admin_token=os.environ.get("ADMIN_TOKEN", "").strip() or None).run()
    return 0
