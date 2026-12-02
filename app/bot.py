"""Telegram bot (leader decision 2026-12-02, docs/11): a thin client of the local API.

A message -> a request to the local API (AI17_API, default http://127.0.0.1:8000) -> a short Uzbek answer. Reports,
history and PDFs stay in the API, so the bot, the web UI and the history page share them.

  * Telegram Bot API through httpx (no new package): getUpdates (long polling), sendMessage, sendDocument, getFile.
  * Settings (.env): TELEGRAM_BOT_TOKEN (from @BotFather), TELEGRAM_RUXSAT (allowed user ids, comma separated; empty
    = nobody). /start tells the user his id, so the leader can add it. The token is never logged or sent back.
  * Input: text -> analyze/text; photo or image document (caption = izoh_matn) -> analyze/image; video (Bot API
    limit 20 MB) -> analyze/video; a t.me post link or a post forwarded from a channel -> analyze/url;
    /kanal <nom> -> channels/scan (polled); /start, /yordam.
  * Answer: level with a colour sign, category, up to 3 findings (name, article, short quote, question for the
    inspector), total sanction, the disclaimer and a "PDF hisobot" button.
  * Material sent to the bot passes through Telegram's servers: fine for the demo; the committee would use an internal
    messenger or an on-prem solution (roadmap).
"""
from __future__ import annotations

import logging
import os
import re
import time
from typing import Any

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


def format_report(rep: dict) -> str:
    """A report of the API (models/namuna_natija.json format) as a short Uzbek message."""
    lines = [LEVELS.get(rep.get("daraja", ""), rep.get("daraja", "")),
             f"Kategoriya: {(rep.get('kategoriya') or 'boshqa').replace('_', ' ')}"]
    if rep.get("kirish_turi") == "video" and rep.get("video"):
        v = rep["video"]
        lines.append(f"Video: {v.get('davomiylik_s', 0):g} s, {v.get('olingan_kadrlar', 0)} kadr o'qildi")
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


class Bot:
    def __init__(self, token: str, allowed: set[int], api: str = API_DEFAULT, client: httpx.Client | None = None):
        if not token:
            raise BotError("TELEGRAM_BOT_TOKEN berilmagan (.env)")
        self._token = token
        self.allowed = set(allowed)
        self.api = api.rstrip("/")
        self.http = client or httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0))
        self.offset = 0

    # ------------------------------------------------------------------ Telegram
    def _hide(self, text: str) -> str:
        return str(text).replace(self._token, "***")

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

    def send(self, chat_id: int, text: str, report_id: str | None = None) -> None:
        params: dict[str, Any] = {"chat_id": chat_id, "text": text[:4096], "disable_web_page_preview": True}
        if report_id:
            params["reply_markup"] = {"inline_keyboard": [[{"text": "📄 PDF hisobot", "callback_data": f"pdf:{report_id}"}]]}
        self.tg("sendMessage", **params)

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
        try:
            return self.http.request(method, f"{self.api}{path}", **kw)
        except httpx.HTTPError as e:
            raise BotError(f"API: {type(e).__name__}") from None

    def report_or_error(self, r: httpx.Response) -> tuple[dict | None, str | None]:
        if r.status_code == 200:
            return r.json(), None
        detail = None
        try:
            detail = r.json().get("detail")
        except ValueError:
            pass
        if r.status_code in (400, 404, 413, 415, 422) and isinstance(detail, str) and len(detail) < 200:
            return None, detail  # the API's own short Uzbek message (format, size, broken file...)
        return None, ERROR

    # ------------------------------------------------------------------ handlers
    def handle(self, update: dict) -> None:
        try:
            if "callback_query" in update:
                self.on_callback(update["callback_query"])
            elif "message" in update:
                self.on_message(update["message"])
        except BotError as e:
            log.warning("xato: %s", self._hide(str(e)))
            chat = ((update.get("message") or (update.get("callback_query") or {}).get("message") or {})
                    .get("chat") or {}).get("id")
            if chat is not None:
                try:
                    self.send(chat, "Fayl juda katta: bot 20 MB gacha qabul qiladi." if str(e) == "katta" else ERROR)
                except BotError:
                    pass

    def on_message(self, msg: dict) -> None:
        chat = msg["chat"]["id"]
        user = (msg.get("from") or {}).get("id")
        text = msg.get("text") or ""
        if user not in self.allowed:
            self.send(chat, f"Sizga ruxsat yo'q. ID: {user}\nUni liderga yuboring, ro'yxatga qo'shadi.")
            return
        if text.startswith("/start"):
            self.send(chat, f"Assalomu alaykum! ID: {user}\n\n{HELP}")
            return
        if text.startswith(("/yordam", "/help")):
            self.send(chat, HELP)
            return
        if text.startswith("/kanal"):
            self.scan(chat, text.split(maxsplit=1)[1] if len(text.split(maxsplit=1)) > 1 else "")
            return
        caption = msg.get("caption") or ""
        link = forward_link(msg) or post_link(text) or (post_link(caption) if not (msg.get("photo") or msg.get("video")) else None)
        doc = msg.get("document") or {}
        mime = (doc.get("mime_type") or "").lower()
        if link:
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
        rep, err = self.report_or_error(r)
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
            _, err = self.report_or_error(r)
            self.send(chat, err or ERROR)
            return
        job = r.json()
        self.send(chat, f"Kanal @{job.get('kanal')} tekshirilmoqda…")
        deadline = time.monotonic() + SCAN_WAIT_S
        while job.get("holat") not in ("tayyor", "xato") and time.monotonic() < deadline:
            time.sleep(2.0)
            job = self.call_api("GET", f"/api/channels/{job['id']}").json()
        self.send(chat, format_scan(job))

    def on_callback(self, cb: dict) -> None:
        user = (cb.get("from") or {}).get("id")
        chat = ((cb.get("message") or {}).get("chat") or {}).get("id")
        self.tg("answerCallbackQuery", callback_query_id=cb["id"])
        if user not in self.allowed or chat is None:
            return
        data = cb.get("data") or ""
        if data.startswith("pdf:") and REPORT_ID.match(data[4:]):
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
            self.handle(u)
        return len(updates)

    def run(self) -> None:
        log.info("bot ishga tushdi; API %s; ruxsat: %d foydalanuvchi", self.api, len(self.allowed))
        while True:
            try:
                self.poll_once()
            except BotError as e:
                log.warning("%s", self._hide(str(e)))
                time.sleep(3.0)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx logs request URLs, and the URL holds the token
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    allowed = parse_allowed(os.environ.get("TELEGRAM_RUXSAT"))
    api = os.environ.get("AI17_API", API_DEFAULT)
    if not token:
        print("TELEGRAM_BOT_TOKEN berilmagan: .env fayliga yozing (@BotFather beradi).")
        return 1
    if not allowed:
        print("Ogohlantirish: TELEGRAM_RUXSAT bo'sh, hech kimga ruxsat yo'q. /start yuborgan foydalanuvchi o'z ID'sini "
              "ko'radi, uni .env dagi TELEGRAM_RUXSAT ga qo'shing va botni qayta ishga tushiring.")
    try:
        httpx.get(f"{api.rstrip('/')}/api/health", timeout=5.0).raise_for_status()
    except httpx.HTTPError:
        print(f"Ogohlantirish: API javob bermadi ({api}). Avval scripts/serve.py ni ishga tushiring.")
    Bot(token, allowed, api).run()
    return 0
