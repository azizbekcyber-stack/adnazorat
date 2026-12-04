"""HTTP API (FastAPI) for the inspector UI. Endpoints follow the docs/04 draft "API (qoralama)".

Every analysis returns a **report** in the format of models/namuna_natija.json: the rule engine's result
(AnalysisResult.to_dict(): daraja, topilmalar, iqtiboslar, parchalar, savol, sanksiya, eslatmalar, kanal, sana ...;
images add rasmdagi_joylar and ocr) plus report fields: id, kirish_turi, yaratilgan, dalil (sha256, link, time),
ogohlantirish, rejim; every finding gets an id ("T1", "T2", ...) for the inspector's review.

    POST /api/analyze/text           JSON {matn, kanal?, manba_turi?, sana?, havola?, majburiy?}
    POST /api/analyze/image          the image itself as the request body (image/jpeg|png|webp);
                                     query: izoh_matn?, kanal?, manba_turi?, sana?, havola?, majburiy?
    POST /api/analyze/video          the video itself as the request body (video/mp4|quicktime|webm, <= 100 MB,
                                     <= 3 min); same query fields as image. Frames -> OCR -> rules (app/video.py)
    POST /api/analyze/url            JSON {havola}: a public Telegram post link (t.me/<kanal>/<id>)
    POST /api/channels/scan          JSON {kanal, limit?, manba?: auto|internet|kesh} -> job (runs in background)
    GET  /api/channels/{job_id}      job status and the channel report (posts, repeated "faqat bugun", rating)
    GET  /api/reports                history, newest first: ?daraja, kirish_turi, dan, gacha (YYYY-MM-DD),
                                     qaror (korilmagan|tasdiqlangan|rad_etilgan), manba (fuqaro|hammasi), limit,
                                     offset. Citizens' material (complaints) is left out unless manba is given
    GET  /api/reports/{id}           the report again
    GET  /api/reports/{id}/html      printable report;  /pdf: the same as PDF (headless Edge or Chrome)
    GET  /api/reports/{id}/rasm      uploaded image; ?belgilangan=1 with finding boxes (red QIZIL, yellow SARIQ)
    GET  /api/reports/{id}/kadr/{i}  a video frame (evidence); ?belgilangan=1 with the boxes of its findings
    POST /api/reports/{id}/review    JSON {topilma: "T1", qaror: tasdiqlash|rad_etish, izoh?}
    GET  /api/benchmark              4-mode benchmark table (docs/14 `Benchmark`): the final measurement
                                     models/eval_toplamlar*.json, total and per set
    GET  /api/health, /api/meta      status; rules, categories, channel types (for UI filters)

Consumer complaints (the gate, app/complaints.py; the Telegram bot's citizen role). With ADMIN_TOKEN set, everything
here except the queue and the stats needs it: only the bot speaks for a citizen, and a complaint holds personal data.
    POST /api/complaints/submit/text   JSON {telegram_id, username?, matn | havola, dalil_matn?}
    POST /api/complaints/submit/image  the image as the body; query telegram_id, username?, izoh_matn?, dalil_matn?
    POST /api/complaints/submit/video  the video as the body; the same query
                                       -> the citizen's answer: holat, sabab, xabar (no report, articles, sanctions)
    POST /api/complaints/drafts/{id}/evidence        JSON {telegram_id, matn}: evidence for a SARIQ submission
    POST /api/complaints/drafts/{id}/evidence/image  the screenshot as the body; query telegram_id
    POST /api/complaints/drafts/{id}/consent         JSON {telegram_id, rozi}: send it in the citizen's name?
    GET  /api/complaints               the staff queue: ?holat (yangi|tasdiqlangan|rad_etilgan), daraja, limit, offset
    GET  /api/complaints/stats         came in, stopped at the gate (by reason), reached the staff, decisions
    GET  /api/complaints/{id}          one complaint: citizens who agreed, evidence, report id, finding names
    POST /api/complaints/{id}          JSON {qaror: tasdiqlash|rad_etish, izoh?} (ADMIN_TOKEN if set)
    GET  /api/complaints/outbox, POST /api/complaints/outbox/{id}/ack   messages for the bot (ADMIN_TOKEN if set)
    GET  /                           the built web UI (web/dist, Lochinbek) if it exists: one command, one address
                                     for the demo (docs/11 request 5). Without web/dist the server is API only.

Inspector material is checked with force=True (leader): a "not an ad" estimate is only a note.
The channel scanner keeps the filter. Request field names are Uzbek; English aliases from docs/04 also work
(text, source_url, channel, source_type, url, finding_id, verdict, comment).

Run (uploads and downloaded pages are untrusted data, so isolated mode; the launcher adds the project root):
    .venv\\Scripts\\python -I scripts\\serve.py          ->  http://127.0.0.1:8000/docs
Environment: AI17_CORS_ORIGINS (comma separated), LLM_MODE (none|local|claude), LLM_MODEL, AI17_MODEL
(classifier .joblib, "" = off), AI17_DATA (runtime data: reports, uploads, reviews), AI17_KESH (cached posts),
AI17_WEB_DIST (built UI folder, default web/dist), AI17_ALLOWED_HOSTS (Host names besides 127.0.0.1 and localhost,
comma separated; scripts/serve.py adds its --host).
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import html
import json
import time
import os
import re
import shutil
import subprocess
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response
from pydantic import AliasChoices, BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from .law import ROOT

VERSION = "0.3.0"
DEFAULT_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
DEFAULT_DATA = ROOT / "data" / "train" / "raw" / "api"  # inside data/train/raw/: in .gitignore (texts, phones)
DEFAULT_KESH = ROOT / "data" / "train" / "raw"
DEFAULT_MODEL = ROOT / "models" / "category_tfidf.joblib"
DEFAULT_MODELS_DIR = ROOT / "models"  # evaluation reports for /api/benchmark
DEFAULT_WEB_DIST = ROOT / "web" / "dist"  # Lochinbek's built UI (npm run build); the code session never writes web/
MAX_UPLOAD = 15 * 1024 * 1024
MAX_TEXT = 20_000
VIDEO_NOT_CHECKED = ("Video tekshirilmadi ({sabab}): faqat muqova rasmi va post matni tekshirildi. Videoni yuklab "
                     "olib, alohida yuboring.")
IG_NEED_ACCOUNT = ("Bu Instagram havolasida akkaunt nomi yo'q. Instagram API postni faqat akkaunt nomi bo'yicha topadi: "
                   "akkaunt nomini ham yuboring (akkaunt maydoni).")
IG_NOT_BUSINESS_BOT = ("@{u} Business yoki Creator akkaunt emas (yoki bunday akkaunt yo'q): Instagram API uning "
                       "postlarini bermaydi. Reklamaning ekran yozuvini (video) yoki skrinshotini yuboring.")
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
VIDEO_TYPES = {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm"}
MAX_VIDEO = 100 * 1024 * 1024
MAX_VIDEO_JOBS = 3  # background video jobs waiting or running; the next one is refused (429), not queued
MAX_PIXELS = 40_000_000  # Pillow's decompression-bomb limit: a bigger picture is refused (413), docs/17 X4
_ID_RE = re.compile(r"^[0-9a-f]{12}$")
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]


def _now() -> str:
    # milliseconds: the history is ordered by creation time, reports can come in the same second
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def read_body(request: Request, max_size: int, what: str) -> bytes:
    """The upload, read only up to max_size (docs/17, X3): the declared Content-Length first, then the stream
    itself, so a huge or endless body never sits whole in memory. 413 too big, 422 empty."""
    too_big = f"{what} {max_size // (1024 * 1024)} MB dan katta"
    declared = request.headers.get("content-length")
    if declared is not None:
        if not declared.strip().isdigit():
            raise HTTPException(400, "Content-Length noto'g'ri")
        if int(declared) > max_size:
            raise HTTPException(413, too_big)
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > max_size:
            raise HTTPException(413, too_big)
    if not buf:
        raise HTTPException(422, f"{what} bo'sh")
    return bytes(buf)


def check_pixels(path: Path) -> None:
    """Only the image header is read (no decoding): more than MAX_PIXELS -> 413 before OCR (docs/17, X4)."""
    import warnings

    from PIL import Image

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)  # 1x..2x the limit is a warning
            with Image.open(path):
                pass
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(413, f"Rasm juda katta: {MAX_PIXELS // 1_000_000} megapikseldan oshmasin") from None
    except OSError:
        pass  # not an image after all: the OCR step reports it as before


# ------------------------------------------------------------------------------------------- request models

class TextRequest(BaseModel):
    matn: str = Field(..., min_length=1, max_length=MAX_TEXT, validation_alias=AliasChoices("matn", "text"),
                      description="Reklama matni")
    kanal: str | None = Field(None, validation_alias=AliasChoices("kanal", "channel"),
                              description="Kanal nomi yoki havolasi (R-IDENT, xususiy e'lon, 6-m. istisnosi)")
    manba_turi: str | None = Field(None, validation_alias=AliasChoices("manba_turi", "source_type"),
                                   description="tg_uchinchi_tomon | tg_oz_kanali | bloger | banner | sayt | instagram_skrinshot")
    sana: str | None = Field(None, description="Post yoki rasm sanasi YYYY-MM-DD (R-AKSIYA-MUDDAT); bo'lmasa bugun")
    havola: str | None = Field(None, validation_alias=AliasChoices("havola", "source_url"), description="Manba havolasi")
    majburiy: bool = Field(True, description="Reklamaga o'xshamasa ham tekshirish (inspektor materiali)")


class BulkCheckRequest(BaseModel):
    manbalar: list[str] = Field(..., min_length=1, max_length=50, description="Registrdagi manba id'lari (ig-..., tg-...)")
    rejim: str = Field(..., pattern="^(n|hammasi|oraliq)$", description="n (5/10/100) | hammasi | oraliq (dan-gacha)")
    n: int | None = Field(None, description="rejim=n: 5, 10 yoki 100")
    dan: str | None = Field(None, description="rejim=oraliq: YYYY-MM-DD")
    gacha: str | None = Field(None, description="rejim=oraliq: YYYY-MM-DD")


class LinkCheckRequest(BaseModel):
    havola: str = Field(..., min_length=2, max_length=500, description="Kanal, akkaunt yoki post havolasi (@kanal ham)")
    n: int = Field(10, ge=1, le=30, description="Sahifa yoki kanal uchun oxirgi N ta post (5/10/20/30)")
    akkaunt: str | None = Field(None, max_length=64, description="Instagram post havolasida akkaunt nomi bo'lmasa")
    turi: str | None = Field(None, pattern="^(brend|bloger|ommaviy_kanal)$",
                             description="Akkaunt turi; berilmasa registrdan, u yerda ham bo'lmasa bloger")


class UrlRequest(BaseModel):
    havola: str = Field(..., min_length=8, max_length=500, validation_alias=AliasChoices("havola", "url"),
                        description="Ochiq Telegram post havolasi (https://t.me/<kanal>/<id>) yoki Instagram post/reel")
    majburiy: bool = True
    akkaunt: str | None = Field(None, max_length=64, description="Instagram havolasida akkaunt nomi bo'lmasa")


class SourceAdd(BaseModel):
    platforma: str = Field(..., pattern="^(telegram|instagram)$")
    username: str = Field(..., min_length=1, max_length=200, description="@nom, nom yoki havola")
    izoh: str | None = Field(None, max_length=500)
    qoshgan: str | None = Field(None, max_length=100, description="Kim qo'shdi (audit uchun)")
    til: str | None = Field(None, pattern="^(uz|ru|aralash)$",
                            description="Videolardagi nutq tili: uz | ru | aralash (standart, til aniqlanadi)")
    turi: str | None = Field(None, pattern="^(brend|bloger|ommaviy_kanal)$",
                             description="Manba turi (post tasnifi uchun): brend | bloger (standart) | ommaviy_kanal")


class SourcePatch(BaseModel):
    faol: bool | None = None
    izoh: str | None = Field(None, max_length=500)
    nom: str | None = Field(None, max_length=200)
    til: str | None = Field(None, pattern="^(uz|ru|aralash)$", description="Nutq tili: uz | ru | aralash")
    turi: str | None = Field(None, pattern="^(brend|bloger|ommaviy_kanal)$", description="brend | bloger | ommaviy_kanal")
    qoshgan: str | None = Field(None, max_length=100, description="Kim o'zgartirdi (audit uchun)")


class PostTuri(BaseModel):
    platforma: str = Field(..., pattern="^(telegram|instagram)$")
    kanal: str = Field(..., min_length=1, max_length=100)
    post_id: str = Field(..., min_length=1, max_length=64)
    turi: str = Field(..., pattern="^(reklama|oddiy)$", description="Inspektor qarori")
    izoh: str | None = Field(None, max_length=500)


class AttachVideo(BaseModel):
    hisobot_id: str = Field(..., pattern="^[0-9a-f]{12}$")


class PaymentDecision(BaseModel):
    tasdiqlandi: bool
    izoh: str | None = Field(None, max_length=1000)


class AdvertiserMerge(BaseModel):
    manba: str = Field(..., description="birlashtiriladigan reklama beruvchi id")
    ichiga: str = Field(..., description="qaysi reklama beruvchiga")


class AdvertiserSplit(BaseModel):
    beruvchi: str
    aliaslar: list[str] = Field(..., min_length=1, description="alohida reklama beruvchi bo'ladigan nomlar")


class AdvertiserReject(BaseModel):
    beruvchi: str
    emas: bool = Field(True, description="true: reklama beruvchi emas; false: qayta tiklash")


class OpenCase(BaseModel):
    hisobot: str = Field(..., pattern=r"^[0-9a-f]{12}$")
    sabab: str | None = Field(None, max_length=500)


class MonitorMode(BaseModel):
    rejim: str = Field(..., description="qolda | avtomatik")
    daqiqa: float | None = Field(None, ge=1, le=1440, description="avtomatik: har necha daqiqada (standart 10)")


class AlertUpdate(BaseModel):
    holat: str | None = Field(None, description="yangi | korilmoqda | tasdiqlangan | rad_etilgan")
    oqilgan: bool | None = None
    izoh: str | None = Field(None, max_length=2000)


class ScanRequest(BaseModel):
    kanal: str = Field(..., min_length=4, max_length=200, validation_alias=AliasChoices("kanal", "channel"))
    limit: int = Field(40, ge=1, le=200, description="Oxirgi nechta post")
    manba: str = Field("auto", pattern="^(auto|internet|kesh)$",
                       description="auto: avval internet, bo'lmasa kesh; internet; kesh (yig'ilgan postlar)")


class ReviewRequest(BaseModel):
    topilma: str = Field(..., min_length=1, max_length=40, validation_alias=AliasChoices("topilma", "finding_id"),
                         description="Topilma id (T1, T2...) yoki qoida ID")
    qaror: str = Field(..., validation_alias=AliasChoices("qaror", "verdict"),
                       description="tasdiqlash | rad_etish (confirm | reject)")
    izoh: str | None = Field(None, max_length=2000, validation_alias=AliasChoices("izoh", "comment"))


class ComplaintText(BaseModel):
    telegram_id: int = Field(..., description="Fuqaroning Telegram ID'si (bot beradi)")
    username: str | None = Field(None, max_length=64)
    matn: str | None = Field(None, max_length=MAX_TEXT, validation_alias=AliasChoices("matn", "text"),
                             description="Reklama matni (yoki havola, bittasi)")
    havola: str | None = Field(None, max_length=500, validation_alias=AliasChoices("havola", "url"),
                               description="Ochiq Telegram post havolasi yoki Instagram post/reel havolasi")
    akkaunt: str | None = Field(None, max_length=64, description="Instagram havolasida akkaunt nomi bo'lmasa")
    dalil_matn: str | None = Field(None, max_length=2000,
                                   description="Fuqaroning qo'shimcha dalili: qayerda ko'rdi, eski narx va hokazo")


class ComplaintEvidence(BaseModel):
    telegram_id: int
    matn: str = Field(..., min_length=1, max_length=2000, description="Qayerda ko'rdingiz, eski narx va hokazo")


class ComplaintConsent(BaseModel):
    telegram_id: int
    rozi: bool = Field(..., description="Shikoyat fuqaro nomidan xodimga yuborilsinmi")


class ComplaintDecision(BaseModel):
    qaror: str = Field(..., validation_alias=AliasChoices("qaror", "verdict"),
                       description="tasdiqlash | rad_etish (confirm | reject)")
    izoh: str | None = Field(None, max_length=2000, validation_alias=AliasChoices("izoh", "comment"))


# ------------------------------------------------------------------------------------------- service

class Service:
    """Engine, OCR, classifier and LLM step, report storage and channel jobs (one per app)."""

    def __init__(self, data_dir: Path, kesh_dir: Path, model_path: str | None, llm_mode: str,
                 llm_model: str | None = None):
        from .llm import MODES
        from .rules import get_engine

        self.engine = get_engine()
        self.data_dir = Path(data_dir)
        self.kesh_dir = Path(kesh_dir)
        for sub in ("reports", "uploads"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)
        self.model_path = model_path
        self._model = None
        self._model_error: str | None = None
        from .llm import normalize_mode

        self.llm_mode = normalize_mode(llm_mode)  # claude | ollama (local) | rules (none); older names work too
        self._llm_model = llm_model or None  # None: the mode's standard model (see llm_model())
        self._llm_error_at = 0.0
        self._resolver = None
        self._llm_error: str | None = None
        self._image_reader = None  # Claude reads hard camera photos (LLM_MODE=claude only)
        self._reader_error: str | None = None
        self._ocr = None
        self.ocr_lock = threading.Lock()
        self.store_lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        from .link_check import PostSlots

        # one worker pool for every post analysis: the monitor (first), link checks and bulk checks, 2 at a time
        self.post_slots = PostSlots(int(os.environ.get("POST_ISHCHILAR", "2") or 2))
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="kanal")
        self.video_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="video")
        # a pool of videos at once: their stages overlap (one video's LLM call while another's speech is read); the
        # ASR model and the OCR engine keep their own locks (app/video_ads.ASR_RUN_LOCK, ocr_lock)
        self.video_workers = max(1, int(os.environ.get("VIDEO_WORKERS") or 2))
        self.video_lock = threading.BoundedSemaphore(self.video_workers)
        self.citizen_video_lock = threading.Lock()  # one citizen video at a time; the next one is refused, not queued
        self.monitor = None  # app/monitoring.py (started by scripts/serve.py, or created on first request)
        self._complaints = None  # app/complaints.py (citizens' complaints and the gate)
        self._summaries: dict[str, tuple[float, dict]] = {}  # history rows, by report file mtime

    # lazy components ---------------------------------------------------------------------------
    @property
    def model(self):
        if self._model is None and self.model_path and self._model_error is None:
            try:
                from .classifier import load_model

                self._model = load_model(str(self.model_path))
            except Exception as e:  # noqa: BLE001 - scikit-learn missing or no model file: rules only
                self._model_error = str(e)
        return self._model

    @property
    def resolver(self):
        import time

        if self.llm_mode == "none":
            return None
        if self._llm_error is not None and time.monotonic() - self._llm_error_at < 60:
            return None  # the provider failed: rules for a minute, then it is tried again (Ollama may start later)
        if self._llm_error is not None and self._resolver is not None:
            self._llm_error = None  # the minute is over: try the provider again
        if self._resolver is None:
            try:
                from .llm import make_resolver

                inner = make_resolver(self.llm_mode, self._llm_model)

                def guarded(text, res, meta, _inner=inner):
                    out, stats = _inner(text, res, meta)
                    reason = str(stats.get("zaxira_sababi") or "")
                    if "vaqti tugadi" in reason or "ulanib bo'lmadi" in reason:
                        # the provider is down or too slow: rules only for a minute (the next requests do not wait)
                        self._llm_error, self._llm_error_at = reason, time.monotonic()
                    return out, stats

                self._resolver = guarded
                self._llm_error = None
            except Exception as e:  # noqa: BLE001 - no key / no Ollama: rules only
                self._llm_error, self._llm_error_at = str(e), time.monotonic()
                return None
        return self._resolver

    def llm_model(self) -> str | None:
        from .llm import deepseek_model, local_model, resolve_model

        if self.llm_mode in ("claude", "claude_only"):
            return resolve_model(self._llm_model)
        if self._llm_model and self.llm_mode != "none":
            return self._llm_model
        if self.llm_mode == "deepseek":
            return deepseek_model()
        return local_model() if self.llm_mode == "local" else None

    @property
    def image_reader(self):
        if self._image_reader is not None:
            return self._image_reader
        if self.llm_mode != "claude" or self._reader_error is not None:
            return None  # LLM-less and local modes: no change (leader)
        try:
            from .llm import make_image_reader

            self._image_reader = make_image_reader(self._llm_model)
        except Exception as e:  # noqa: BLE001 - no key: OCR only
            self._reader_error = str(e)
            return None
        return self._image_reader

    def locked_ocr(self, image):
        """The OCR engine is shared by images, videos and the monitor: one call at a time, nothing else locked."""
        with self.ocr_lock:
            return self.ocr(image)

    @property
    def ocr(self):
        if self._ocr is None:
            from .ocr import get_ocr

            self._ocr = get_ocr()
        return self._ocr

    def mode_info(self) -> dict:
        from .llm import provider_label

        active = self.resolver is not None
        return {"llm": self.llm_mode if active else "none",
                "llm_xato": self._llm_error,
                "sozlangan": self.llm_mode,
                "provayder": provider_label(self.llm_mode, self.llm_model(), fallback=self.llm_mode != "none" and not active),
                "llm_model": self.llm_model() if active else None,
                "model": Path(self.model_path).name if self.model is not None else None,
                "foto_oqish": "claude" if self.image_reader is not None else None}

    # storage -----------------------------------------------------------------------------------
    def _report_path(self, rid: str) -> Path:
        if not _ID_RE.match(rid or ""):
            raise HTTPException(404, "Hisobot topilmadi")
        return self.data_dir / "reports" / f"{rid}.json"

    def save(self, report: dict) -> None:
        from .atomic import write_text

        with self.store_lock:  # atomic: a reader never sees half a report (docs/17, X8)
            write_text(self._report_path(report["id"]), json.dumps(report, ensure_ascii=False, indent=1))

    def load(self, rid: str) -> dict:
        p = self._report_path(rid)
        if not p.exists():
            raise HTTPException(404, "Hisobot topilmadi")
        return json.loads(p.read_text(encoding="utf-8"))

    @staticmethod
    def review_status(report: dict) -> str:
        """korilmagan | tasdiqlangan (at least one finding confirmed) | rad_etilgan (all reviewed rejected)."""
        latest: dict[str, str] = {}
        for r in report.get("korib_chiqish") or []:
            latest[r.get("topilma", "")] = r.get("qaror", "")
        if not latest:
            return "korilmagan"
        return "tasdiqlangan" if "tasdiqlash" in latest.values() else "rad_etilgan"

    def summary(self, path: Path) -> dict | None:
        """One history row; cached by file modification time."""
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return None
        cached = self._summaries.get(path.name)
        if cached and cached[0] == mtime:
            return cached[1]
        try:
            r = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        text = " ".join((r.get("matn") or "").split())
        row = {"id": r.get("id"), "yaratilgan": r.get("yaratilgan"), "kirish_turi": r.get("kirish_turi"),
               "daraja": r.get("daraja"), "kategoriya": r.get("kategoriya"),
               "matn_boshi": text[:120] + ("…" if len(text) > 120 else ""),
               "topilmalar_soni": len(r.get("topilmalar") or []), "qaror": self.review_status(r),
               "kanal": r.get("kanal"), "manba": (r.get("dalil") or {}).get("manba"),
               "platforma": (r.get("dalil") or {}).get("platforma")}
        self._summaries[path.name] = (mtime, row)
        return row

    def history(self, *, daraja=None, kirish_turi=None, dan=None, gacha=None, qaror=None, manba=None,
                limit=20, offset=0) -> dict:
        """manba None: the inspector's own material only; "fuqaro": citizens' complaints; "hammasi": both."""
        rows = []
        for path in (self.data_dir / "reports").glob("*.json"):
            row = self.summary(path)
            if row is None:
                continue
            if manba != "hammasi" and (row.get("manba") == "fuqaro") != (manba == "fuqaro"):
                continue
            day = (row.get("yaratilgan") or "")[:10]
            if daraja and row["daraja"] != daraja:
                continue
            if kirish_turi and row["kirish_turi"] != kirish_turi:
                continue
            if dan and day < dan:
                continue
            if gacha and day > gacha:
                continue
            if qaror and row["qaror"] != qaror:
                continue
            rows.append(row)
        rows.sort(key=lambda r: (r.get("yaratilgan") or "", r.get("id") or ""), reverse=True)  # creation time
        return {"jami": len(rows), "limit": limit, "offset": offset, "hisobotlar": rows[offset:offset + limit]}

    def save_upload(self, data: bytes, ext: str) -> tuple[Path, str]:
        digest = _sha256(data)
        path = self.data_dir / "uploads" / f"{digest}{ext}"
        if not path.exists():
            path.write_bytes(data)
        return path, digest

    # reports -----------------------------------------------------------------------------------
    def build_report(self, result: dict, kirish_turi: str, dalil: dict, llm: dict | None = None) -> dict:
        for i, f in enumerate(result.get("topilmalar", [])):
            f["id"] = f"T{i + 1}"
        rejim = self.mode_info()
        # did anything of this ad leave the country (Claude)? the LLM step or the photo reader
        rejim["chetga_chiqdi"] = bool((llm or {}).get("chaqiruvlar")) and self.llm_mode in ("claude", "claude_only",
                                                                                         "deepseek") \
            or result.get("matn_manbasi") == "claude"
        llm_failed = bool((llm or {}).get("xato")) or (llm or {}).get("zaxira_sababi")
        if llm_failed:  # the provider was configured but this call failed: rules result, with the reason
            from .llm import provider_label

            rejim["provayder"] = provider_label(self.llm_mode, fallback=True)
            rejim["zaxira_sababi"] = (llm or {}).get("zaxira_sababi") or "LLM javob bermadi"
        elif rejim.get("llm_xato") and self.llm_mode != "none":
            rejim["zaxira_sababi"] = rejim["llm_xato"]
        report = {"id": uuid.uuid4().hex[:12], "kirish_turi": kirish_turi, "yaratilgan": _now(), "dalil": dalil,
                  "ogohlantirish": self.engine.disclaimer, "rejim": rejim}
        if llm:
            report["llm"] = llm
        report.update(result)
        report["korib_chiqish"] = []
        from .reevaluate import RULES_VERSION

        report["qoidalar_versiyasi"] = RULES_VERSION  # the alert's report history shows it (v1 qoida v4 · v2 qoida v5)
        return report

    def _extra(self, text: str):
        m = self.model
        return m.predict_proba_dict(text) if m is not None else None

    def _resolver_for(self, llm: str):
        """llm: "full" (inspector: every LLM step of the mode), "noaniq" (only the ambiguous-case resolver: citizens'
        material), "none" (no LLM: citizens after the daily LLM limit)."""
        return self.resolver if llm in ("full", "noaniq") else None

    def analyze_text(self, text: str, *, kanal=None, manba_turi=None, sana=None, havola=None, majburiy=True,
                     kirish_turi="matn", dalil_extra: dict | None = None, llm: str = "full",
                     ident: bool | None = None, reklama_beruvchi: str | None = None,
                     egasi: list[str] | None = None) -> dict:
        """ident: the monitor's post classification decides R-IDENT (app/post_turi.apply_ident); None: rules.
        egasi: the account's names: R-SHAXS-ROZILIK about the owner herself is dropped (app/owner_match)."""
        res = self.engine.analyze(text, source_type=manba_turi, channel=kanal or havola,
                                  extra_categories=self._extra(text), force=majburiy, reference_date=sana,
                                  reference_source="post sanasi" if sana else None)
        stats = {}
        resolver = self._resolver_for(llm)
        if resolver is not None:
            res, stats = resolver(text, res, {"source_type": manba_turi, "channel": res.channel})
        from .post_turi import apply_ident

        ident_izoh = apply_ident(self.engine, res, ident, reklama_beruvchi)
        from .owner_match import drop_owner_person

        drop_owner_person(self.engine, res, [x for x in (egasi or [kanal]) if x])
        dalil = {"sha256": _sha256(text.encode("utf-8")), "havola": havola, "olingan_vaqt": _now()}
        if ident_izoh:
            dalil["ident_izoh"] = ident_izoh
        dalil.update(dalil_extra or {})
        report = self.build_report(res.to_dict(), kirish_turi, dalil, stats)
        self.save(report)
        return report

    def analyze_image(self, data: bytes, ext: str, *, izoh_matn="", kanal=None, manba_turi=None, sana=None,
                      havola=None, majburiy=True, kirish_turi="rasm", dalil_extra: dict | None = None,
                      llm: str = "full", ident: bool | None = None, reklama_beruvchi: str | None = None,
                      egasi: list[str] | None = None) -> dict:
        from .ocr import analyze_image

        path, digest = self.save_upload(data, ext)
        check_pixels(path)  # a decompression bomb never reaches the OCR
        model = self.model
        # only the OCR engine is locked (docs/17, T1): rules and a slow LLM call do not hold up other images
        a = analyze_image(path, source_type=manba_turi, channel=kanal or havola, caption=izoh_matn or "",
                          reference_date=sana, reference_source="post sanasi" if sana else None,
                          model=model, force=majburiy, ocr=self.locked_ocr, engine=self.engine,
                          resolver=self._resolver_for(llm), reader=self.image_reader if llm == "full" else None)
        from .post_turi import apply_ident

        ident_izoh = apply_ident(self.engine, a.result, ident, reklama_beruvchi)
        from .owner_match import drop_owner_person

        drop_owner_person(self.engine, a.result, [x for x in (egasi or [kanal]) if x])
        dalil = {"sha256": digest, "fayl": path.name, "havola": havola, "olingan_vaqt": _now(),
                 "izoh_matn": izoh_matn or ""}
        if ident_izoh:
            dalil["ident_izoh"] = ident_izoh
        dalil.update(dalil_extra or {})
        report = self.build_report(a.to_dict(), kirish_turi, dalil, a.llm)
        self.save(report)
        return report

    def frames_dir(self, digest: str) -> Path:
        return self.data_dir / "uploads" / f"{digest}_kadrlar"

    def claude_backend(self):
        """LLM backend for video prompt A (the configured provider: Claude or Ollama); LLMError if unavailable."""
        from .llm import make_backend

        return make_backend(self.llm_mode)

    def analyze_video(self, data: bytes, ext: str, *, izoh_matn="", kanal=None, manba_turi=None, sana=None,
                      havola=None, majburiy=True, fayl_nomi: str | None = None, progress=None,
                      dalil_extra: dict | None = None, til: str | None = None,
                      egasi: list[str] | None = None, llm: str = "full", ident: bool | None = None,
                      native: bool = True) -> dict:
        """app/video_ads.py: ffmpeg frames + audio -> speech -> ad segments (Claude) -> existing analysis per segment.
        native: also the native-integration check (app/native_ad.py: a likely hidden ad without the word "reklama").
        VideoError -> 422 in the endpoint. The result is cached by the video's sha256.
        til: speech language of the source (uz | ru | aralash; None = .env / aralash). egasi: the account's names
        (username, title): an ad of the owner itself on its own page is not a hidden ad (R-IDENT).
        llm "noaniq" / "none": no LLM search for ad segments (the whole video is one segment)."""
        from .video_ads import VideoAdsPipeline

        rewrapped = None
        if ext == ".webm":  # a browser screen recording: no duration in the header until rewrapped
            from .video_ads import remux_webm

            fixed, changed = remux_webm(data)
            if changed:
                rewrapped = {"asl_sha256": _sha256(data), "asl_bayt": len(data),
                             "sabab": "WebM sarlavhasida davomiylik yo'q (brauzer yozuvi): FFmpeg bilan qayta o'raldi "
                                      "(-c copy, qayta kodlanmagan); tahlil va dalil paketi shu fayldan"}
                data = fixed
        path, digest = self.save_upload(data, ext)
        full = llm == "full"
        pipe = VideoAdsPipeline(engine=self.engine, model=self.model, resolver=self._resolver_for(llm),
                                ocr=self.locked_ocr,
                                llm_mode=self.llm_mode if full else "none",
                                claude_backend_factory=self.claude_backend if full else None,
                                llm_model=self.llm_model() if full else None)
        analyze_kw = {"source_type": manba_turi, "channel": kanal or havola, "force": majburiy,
                      "reference_date": sana, "reference_source": "post sanasi" if sana else None}
        with self.video_lock:
            result = pipe.run(path, digest, self.data_dir / "uploads" / f"{digest}_video", self.frames_dir(digest),
                              caption=izoh_matn or "", name=fayl_nomi, analyze_kw=analyze_kw,
                              progress=progress or (lambda _: None), til=til, owner=egasi, ident=ident)
        result = json.loads(json.dumps(result))  # a fresh copy (the cache may be reused)
        llm = result.pop("_llm", None) or {}
        a = (result.get("video") or {}).get("qismlarni_topish") or {}
        if a.get("chaqiruvlar") and not a.get("kesh"):  # prompt A counts as an LLM call (data left the country)
            llm = {**llm, "chaqiruvlar": llm.get("chaqiruvlar", 0) + 1,
                   "kirish_tokenlar": llm.get("kirish_tokenlar", 0) + a.get("kirish_tokenlar", 0),
                   "chiqish_tokenlar": llm.get("chiqish_tokenlar", 0) + a.get("chiqish_tokenlar", 0),
                   "narx_usd": round(llm.get("narx_usd", 0.0) + a.get("narx_usd", 0.0), 5),
                   "model": llm.get("model") or a.get("model")}
        dalil = {"sha256": digest, "fayl": path.name, "havola": havola, "olingan_vaqt": _now(), "fayl_nomi": fayl_nomi,
                 "izoh_matn": izoh_matn or ""}
        dalil.update(dalil_extra or {})
        if rewrapped:
            dalil["qayta_oralgan"] = rewrapped
        report = self.build_report(result, "video", dalil, llm or None)
        if native:
            t = time.perf_counter()
            self.native_check(report, kanal, egasi, full)
            (report.get("video") or {}).setdefault("bosqichlar_ms", {})["native_ms"] = round(
                (time.perf_counter() - t) * 1000, 1)
        self.save(report)
        return report

    def native_check(self, report: dict, kanal: str | None, egasi: list[str] | None, use_llm: bool = True) -> dict:
        """The native-integration signals of a video report (app/native_ad.py), stored in the report. The LLM (c, d)
        when a provider is configured; the cost is added to the report's LLM stats."""
        from .native_ad import apply_to_report, history_texts, native_check
        from .video_ads import LLM_MODES

        backend = None
        if use_llm and self.llm_mode in LLM_MODES:
            try:
                backend = self.claude_backend()
            except Exception:  # noqa: BLE001 - no key: the rules decide c and d
                backend = None
        d = report.get("dalil") or {}
        hint = (d.get("post_tasnifi") or {}).get("reklama_beruvchi")
        history = history_texts(self.data_dir, kanal, {report["id"], d.get("havola") or ""}) if kanal else None
        fdir = self.frames_dir(d["sha256"]) if d.get("sha256") else None
        frames = [(k["vaqt_s"], str(fdir / f"{k['indeks']}.jpg")) for k in (report.get("video") or {}).get("kadrlar") or []
                  ] if fdir else []
        network = None
        if os.environ.get("TARMOQ", "0") == "1" and kanal:  # signal f from the advertiser network (aliases grouped)
            try:
                from .tarmoq import recurring_posts

                network = lambda brand: recurring_posts(self.get_monitor(), d.get("platforma"), kanal, brand,  # noqa: E731
                                                        {report["id"], d.get("havola") or ""})
            except Exception:  # noqa: BLE001 - the history texts alone
                network = None
        n = native_check(report, owner=list(egasi or []) + ([kanal] if kanal else []), hint=hint, history=history,
                         backend=backend, frames=frames, network=network)
        for stats in (n.get("llm") or {}, n.get("vision") or {}):
            if stats.get("narx_usd") is not None:
                llm = report.setdefault("llm", {})
                llm["chaqiruvlar"] = llm.get("chaqiruvlar", 0) + 1
                llm["narx_usd"] = round(llm.get("narx_usd", 0.0) + stats["narx_usd"], 5)
                for k in ("kirish_tokenlar", "chiqish_tokenlar"):
                    llm[k] = llm.get(k, 0) + stats.get(k, 0)
        return apply_to_report(report, n)

    def get_monitor(self):
        if self.monitor is None:
            from .monitoring import Monitor

            self.monitor = Monitor(self, self.data_dir / "monitoring")
        return self.monitor

    def get_complaints(self):
        with self.store_lock:
            if self._complaints is None:
                from .complaints import ComplaintDesk

                self._complaints = ComplaintDesk(self.data_dir / "complaints")
            return self._complaints

    @property
    def link_checker(self):
        """Havola tekshiruvi (sahifa yoki kanalning oxirgi N posti): app/link_check.py."""
        if getattr(self, "_link_checker", None) is None:
            from .link_check import LinkChecker

            self._link_checker = LinkChecker(self, self.data_dir / "tekshiruvlar")
        return self._link_checker

    def video_jobs_active(self) -> int:
        return sum(1 for j in list(self.jobs.values()) if j.get("tur") == "video"
                   and j.get("holat") in ("kutilmoqda", "ishlamoqda"))

    def start_video_job(self, data: bytes, ext: str, **kw) -> dict:
        """Background video analysis with stages (the same job store as the channel scan): GET /api/vazifa/{id}.
        At most MAX_VIDEO_JOBS wait or run (docs/17, X3): the next one is refused with 429, not queued."""
        with self.store_lock:
            if self.video_jobs_active() >= MAX_VIDEO_JOBS:
                raise HTTPException(429, f"Video navbati to'la ({MAX_VIDEO_JOBS} ta). Biroz kutib qayta yuboring.")
            job = {"id": uuid.uuid4().hex[:12], "tur": "video", "holat": "kutilmoqda", "bosqich": "navbatda",
                   "boshlangan": _now(), "tugagan": None, "natija": None, "xato": None, "xato_kodi": None}
            self.jobs[job["id"]] = job

        def run() -> None:
            from .video import VideoError

            job["holat"] = "ishlamoqda"
            try:
                job["natija"] = self.analyze_video(data, ext, progress=lambda s: job.__setitem__("bosqich", s), **kw)
                job["holat"], job["bosqich"] = "tayyor", "tayyor"
            except VideoError as e:
                job["holat"], job["xato"], job["xato_kodi"] = "xato", str(e), 422
            except Exception as e:  # noqa: BLE001 - the job reports its own error
                job["holat"], job["xato"], job["xato_kodi"] = "xato", f"Video tahlilida kutilmagan xato: {e}", 500
            finally:
                job["tugagan"] = _now()

        self.video_executor.submit(run)
        return job

    # channel scan ------------------------------------------------------------------------------
    def start_scan(self, req: ScanRequest) -> dict:
        from .telegram import CHANNEL_RE

        name = self.engine.channel_name(req.kanal)
        if not name or not CHANNEL_RE.match(name):
            raise HTTPException(422, f"Noto'g'ri kanal nomi: {req.kanal!r}")
        job = {"id": uuid.uuid4().hex[:12], "kanal": name, "limit": req.limit, "manba": req.manba,
               "holat": "kutilmoqda", "boshlangan": _now(), "tugagan": None, "natija": None, "xato": None}
        self.jobs[job["id"]] = job
        self.executor.submit(self._run_scan, job)
        return job

    def _cached_posts(self, name: str, limit: int) -> list[dict]:
        candidates = [self.kesh_dir / f"{name}.jsonl"] + [p for p in self.kesh_dir.glob("*.jsonl")
                                                          if p.stem.lower() == name.lower()]
        for p in candidates:
            if p.exists():
                posts = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
                posts.sort(key=lambda x: int(x.get("id") or 0), reverse=True)
                return posts[:limit]
        return []

    def _run_scan(self, job: dict) -> None:
        from .channel import channel_report
        from .telegram import fetch_recent

        job["holat"] = "ishlamoqda"
        try:
            posts, source = [], None
            if job["manba"] in ("auto", "internet"):
                try:
                    posts = fetch_recent(job["kanal"], job["limit"])
                    source = "internet" if posts else None
                except Exception as e:  # noqa: BLE001 - offline: fall back to the cache
                    job["xato"] = f"internet: {e}"
            if not posts and job["manba"] in ("auto", "kesh"):
                posts = self._cached_posts(job["kanal"], job["limit"])
                source = "kesh" if posts else None
            if not posts:
                raise RuntimeError("postlar topilmadi (kanal ochiq emas, internet yo'q yoki keshda yo'q)")
            report = channel_report(posts, self.engine)
            rows = []
            for p in posts:
                text = p.get("matn") or ""
                if not text.strip():
                    continue
                r = self.engine.analyze(text, channel=job["kanal"], reference_date=p.get("sana"),
                                        reference_source="post sanasi")
                rows.append({"havola": p.get("havola"), "sana": (p.get("sana") or "")[:10], "daraja": r.level,
                             "qoidalar": r.rule_ids, "reklama_ehtimoli": r.ad_status,
                             "matn": text[:240] + ("…" if len(text) > 240 else "")})
            _, ctype, info = self.engine.resolve_channel(job["kanal"])
            job["natija"] = {"manba": source, "kanal_turi": ctype, "kanal_nomi": info.get("nomi"), **report,
                             "postlar_royxati": rows}
            job["holat"] = "tayyor"
        except Exception as e:  # noqa: BLE001 - the job reports its own error
            job["holat"] = "xato"
            job["xato"] = str(e)
        finally:
            job["tugagan"] = _now()


# ------------------------------------------------------------------------------------------- HTML / PDF

_LEVEL_COLOR = {"QIZIL": "#c62828", "SARIQ": "#f9a825", "YASHIL": "#2e7d32"}
_LEVEL_TEXT = {"QIZIL": "QIZIL: qonunda aniq taqiq yoki majburiy element yo'q",
               "SARIQ": "SARIQ: dalil yoki kontekst kerak, inspektor tekshiradi",
               "YASHIL": "YASHIL: qoida buzilishi belgisi topilmadi"}


LONG_NUMBER_RE = re.compile(r"\+?\d(?:[\s\-()]*\d){9,}")


def mask_numbers(text: str) -> str:
    """Display only (UI and PDF): 10+ digit numbers (cards, phones, accounts) -> 5616••••7926. The analysis keeps
    the full text (a phone number is evidence)."""
    def one(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return ("+" if m.group(0).startswith("+") else "") + digits[:4] + "••••" + digits[-4:]

    return LONG_NUMBER_RE.sub(one, text or "")


def _mx(x: Any) -> str:
    """Masked and HTML-escaped."""
    return html.escape(mask_numbers("" if x is None else str(x)))


def speech_paragraphs(segments: list[dict], span_s: float = 15.0) -> list[dict]:
    """Transcript segments -> paragraphs of about span_s seconds: [{boshlanish, tugash, matn}]."""
    out: list[dict] = []
    for s in segments or []:
        text = (s.get("matn") or "").strip()
        if not text:
            continue
        if out and s["boshlanish"] - out[-1]["boshlanish"] < span_s:
            out[-1]["matn"] += " " + text
            out[-1]["tugash"] = s["tugash"]
        else:
            out.append({"boshlanish": s["boshlanish"], "tugash": s["tugash"], "matn": text})
    return out


_OCR_NOISE_RE = re.compile(r"^[\W_]+$", re.U)


def ocr_groups(video: dict) -> list[dict]:
    """On-screen text grouped by frame time, duplicates removed, noise (shorter than 2 characters, symbols only)
    filtered: [{vaqt_s, satrlar}]."""
    from .normalize import fold_key

    seen, groups = set(), {}
    for ln in video.get("satrlar") or []:
        t = (ln.get("matn") or "").strip()
        if len(t.replace(" ", "")) < 2 or _OCR_NOISE_RE.match(t):
            continue
        k = fold_key(t)
        if k in seen:
            continue
        seen.add(k)
        groups.setdefault(round(float(ln.get("birinchi_vaqt_s") or 0.0), 1), []).append(t)
    return [{"vaqt_s": k, "satrlar": v} for k, v in sorted(groups.items())]


def evidence_quotes(report: dict) -> list[str]:
    """Quotes to highlight in the speech: finding excerpts, ad-segment claims, the post classification's evidence."""
    q = [p["matn"] for f in report.get("topilmalar", []) for p in f.get("parchalar", []) if p.get("matn")]
    q += [c["iqtibos"] for s in (report.get("video") or {}).get("reklama_qismlari") or []
          for c in s.get("davolar", []) if c.get("tasdiqlandi")]
    q += list(((report.get("dalil") or {}).get("tasnif") or {}).get("dalil") or [])
    return sorted({x.strip() for x in q if x and len(x.strip()) >= 3}, key=len, reverse=True)


def _mark_quotes(text: str, quotes: list[str]) -> str:
    """Escaped, masked text with every quote (case-insensitive) in <mark class="dalil">."""
    low, spans = text.lower(), []
    for qt in quotes:
        i = low.find(qt.lower())
        while i >= 0:
            if not any(a < i + len(qt) and i < b for a, b in spans):
                spans.append((i, i + len(qt)))
            i = low.find(qt.lower(), i + len(qt))
    out, pos = [], 0
    for a, b in sorted(spans):
        out.append(_mx(text[pos:a]))
        out.append(f'<mark class="dalil">{_mx(text[a:b])}</mark>')
        pos = b
    out.append(_mx(text[pos:]))
    return "".join(out)


def _highlight(text: str, findings: list[dict]) -> str:
    spans = sorted({(p["start"], p["end"], f["daraja"]) for f in findings for p in f.get("parchalar", [])
                    if 0 <= p["start"] < p["end"] <= len(text)})
    out, pos = [], 0
    for a, b, level in spans:
        if a < pos:
            continue
        out.append(_mx(text[pos:a]))
        out.append(f'<mark class="{level.lower()}">{_mx(text[a:b])}</mark>')
        pos = b
    out.append(_mx(text[pos:]))
    return "".join(out).replace("\n", "<br>")


def _mode_label(report: dict) -> str:
    from .monitoring import mode_label

    return mode_label(report)


def _text_sections(report: dict) -> str:
    """The ad text in three parts (as in the UI): post text (caption), speech by ~15 s paragraphs with the evidence
    highlighted, on-screen text grouped by frame time. A text/photo report: the highlighted text as before."""
    v = report.get("video")
    d = report.get("dalil") or {}
    if not v:
        return f'<div class="ad">{_highlight(report.get("matn", ""), report.get("topilmalar", []))}</div>'

    def mm(t: Any) -> str:
        return f"{int(float(t) // 60)}:{int(float(t) % 60):02d}"

    caption = (d.get("izoh_matn") or "").strip()
    parts = ['<h3 class="bolim">Post matni</h3>'
             + (f'<div class="ad">{_mx(caption).replace(chr(10), "<br>")}</div>' if caption
                else '<p class="meta">Post matni yo\'q</p>')]
    quotes = evidence_quotes(report)
    paras = speech_paragraphs(((v.get("nutq") or {}).get("segmentlar")) or [])
    parts.append('<h3 class="bolim">Nutq</h3>' + ("".join(
        f'<p class="para"><b>{mm(p["boshlanish"])}</b> {_mark_quotes(p["matn"], quotes)}</p>' for p in paras)
        or '<p class="meta">Nutq yo\'q</p>'))
    groups = ocr_groups(v)
    parts.append('<h3 class="bolim">Ekrandagi matn (OCR)</h3>' + (
        '<ul class="ocr">' + "".join(f"<li><b>{mm(g['vaqt_s'])}</b> {' · '.join(_mx(x) for x in g['satrlar'])}</li>"
                                    for g in groups) + "</ul>" if groups else '<p class="meta">Ekranda matn yo\'q</p>'))
    return "".join(parts)


def _logo_svg() -> str:
    """The AdNazorat logo (app/assets/logo.svg) inline, for the report header."""
    try:
        svg = (Path(__file__).resolve().parent / "assets" / "logo.svg").read_text(encoding="utf-8")
        return svg.replace('width="640" height="640"', 'width="40" height="40"', 1)
    except OSError:
        return ""


def _mmss(t: Any) -> str:
    return "—" if t is None else f"{int(float(t) // 60):02d}:{int(float(t) % 60):02d}"


def checked_text(report: dict) -> str:
    """What the system actually read (the same line as in the bot)."""
    v = report.get("video") or {}
    if report.get("kirish_turi") == "video" and v:
        return (f"video {v.get('davomiylik_s', 0):g} s: nutq va {v.get('olingan_kadrlar', 0)} ta kadrdagi yozuv"
                f" (OCR)")
    n = len(" ".join((report.get("matn") or "").split()))
    if report.get("ocr") is not None or report.get("kirish_turi") == "rasm":
        return f"rasm (OCR) va matn, {n} belgi"
    return f"matn, {n} belgi"


def render_html(report: dict, image_png: bytes | None = None,
                frames: list[tuple] | None = None, alert_holat: str | None = None) -> str:
    """The report for an inspector (UI preview and PDF): verdict first, then the findings in short, the suspicious
    frames, every finding in detail, the material (text, speech, on-screen text, timeline) and an appendix (LLM
    guesses, notes, decisions, evidence hashes). Nothing of the old report is dropped, only ordered.
    frames: (index, seconds, png[, caption]) of the suspicious video frames.
    alert_holat: the monitor alert's state for this report. Not "tasdiqlangan" -> the fine is small and grey
    ("Tasdiqlansa: ~X"); None (a manual check, no alert) -> the fine as before."""
    def e(x: Any) -> str:
        return "" if x is None else _mx(x)

    level = report.get("daraja", "YASHIL")
    found = report.get("topilmalar", [])
    s = report.get("sanksiya")
    sanction = ""
    if s:
        bhm = s["bhm"][0] if s["bhm"][0] == s["bhm"][1] else f"{s['bhm'][0]}–{s['bhm'][1]}"
        som = f"{s['som'][0] / 1e6:g}" if s["som"][0] == s["som"][1] else f"{s['som'][0] / 1e6:g}–{s['som'][1] / 1e6:g}"
        if alert_holat is not None and alert_holat != "tasdiqlangan":  # not confirmed: no big fine in the report
            sanction = (f'<p class="jarima-kichik">Tasdiqlansa: ~{som} mln so\'m ({bhm} BHM, 47-m.). Jarima '
                        "inspektor qoidabuzarlikni tasdiqlagandan keyin hisoblanadi.</p>")
        else:
            sanction = (f"<p class=\"jarima\"><b>{'Jarima' if alert_holat == 'tasdiqlangan' else 'Taxminiy sanksiya'}"
                        f" (47-m.):</b> {bhm} BHM ≈ {som} mln so'm"
                        f"{'' if alert_holat == 'tasdiqlangan' else ' (inspektor tasdiqlaydi)'}"
                        + (f"<br><small>{e(s['izoh'])}</small>" if s.get("izoh") else "") + "</p>")
    counts = {lv: sum(1 for f in found if f.get("daraja") == lv) for lv in ("QIZIL", "SARIQ")}
    count_txt = (f"{len(found)} ta (QIZIL {counts['QIZIL']} · SARIQ {counts['SARIQ']})" if found
                 else "topilmadi")

    # ---- findings: one line each, then in detail
    def arts(f: dict) -> str:
        return ", ".join(f"{m}-m." for m in f.get("moddalar") or [])

    def when(f: dict) -> str:
        return _mmss(f["vaqt_s"]) if f.get("vaqt_s") is not None else ""

    short_rows = "".join(
        f"<tr><td class=\"num\">{e(f.get('id') or i)}</td><td><span class=\"badge {f['daraja'].lower()}\">"
        f"{e(f['daraja'])}</span></td><td><b>{e(f['nomi'])}</b><br><small>{e(f['qoida_id'])}</small></td>"
        f"<td>{arts(f)}</td><td class=\"num\">{when(f) or '—'}</td></tr>"
        for i, f in enumerate(found, 1))
    short_html = (f"<h2>Topilmalar qisqacha</h2><table class=\"grid\"><tr><th>№</th><th>Daraja</th><th>Nima topildi"
                  f"</th><th>Modda</th><th>Vaqt</th></tr>{short_rows}</table>") if found else ""
    rows = []
    for f in found:
        cites = "".join(f"<blockquote><b>{e(c['modda'])}-modda</b> ({e(c.get('modda_nomi', ''))}): {e(c['iqtibos'])}"
                        f"</blockquote>" for c in f.get("iqtiboslar", []))
        parts = " | ".join(f"«{e(p['matn'])}»" for p in f.get("parchalar", [])[:5])
        prec = "".join(f"<li>{e(p.get('holat', ''))}: {e(p.get('natija', ''))} ({e(p.get('manba', ''))})</li>"
                       for p in f.get("oxshash_qarorlar", [])[:2])
        src = f' ({e(", ".join(f.get("manba") or []))})' if f.get("vaqt_s") is not None and f.get("manba") else ""
        rows.append(
            f'<div class="finding {f["daraja"].lower()}"><div class="fhead"><span class="badge {f["daraja"].lower()}">'
            f'{e(f["daraja"])}</span> <b>{e(f.get("id", ""))} · {e(f["nomi"])}</b>'
            f'<span class="fmeta">{e(f["qoida_id"])} · {arts(f)}'
            + (f" · <b>{when(f)}</b>{src}" if when(f) else "") + "</span></div>"
            f'<div class="lbl">Nima topildi</div><p>{e(f["izoh"])}</p>'
            + (f'<div class="lbl">Reklamadan dalil</div><p class="parcha">{parts}</p>' if parts else "")
            + (f'<div class="lbl">Qonun matni</div>{cites}' if cites else "")
            + (f'<div class="lbl">Inspektor uchun savol</div><p>{e(f["savol"])}</p>'
               if f.get("savol") else "")
            + (f'<div class="lbl">Tavsiya</div><p>{e(f["tavsiya"])}</p>' if f.get("tavsiya") else "")
            + (f"<div class=\"lbl\">O'xshash qo'mita qarorlari</div><ul>{prec}</ul>" if prec else "") + "</div>")
    guesses = "".join(
        f"<li><b>{e(t.get('qoida_id'))}</b>{(': ' + e(t['nomi'])) if t.get('nomi') else ''}"
        f"{(' · LLM: ' + e(t['modda']) + '-m.') if t.get('modda') else ''}"
        f"{(' · ' + e(t['provayder'])) if t.get('provayder') else ''}"
        f"{('<br>«' + e(t['parcha']) + '»') if t.get('parcha') else ''}"
        f"{('<br>' + e(t['izoh'])) if t.get('izoh') else ''}"
        f"<br><small>Nega tasdiqlanmadi: {e('; '.join(t.get('muammolar') or []))}</small></li>"
        for t in report.get("taxminlar") or [])
    guesses_html = (f"<h3>Tekshirilmagan taxminlar (xavf bahosiga ta'sir qilmaydi)</h3><p class=\"meta\">LLM taklif "
                    f"qildi, lekin qoida, modda yoki iqtibos qonun matnida tasdiqlanmadi. Daraja, topilmalar va "
                    f"jarimaga kirmaydi; inspektor xohlasa tekshiradi.</p><ul class=\"guess\">{guesses}</ul>"
                    ) if guesses else ""
    notes = "".join(f"<li><b>{e(n['nomi'])}:</b> {e(n['matn'])}</li>" for n in report.get("eslatmalar", []))
    reviews = "".join(f"<li>{e(r['topilma'])}: {e(r['qaror'])} {e(r.get('izoh') or '')} ({e(r['vaqt'])})</li>"
                      for r in report.get("korib_chiqish", []))
    d = report.get("dalil", {})
    evidence = " · ".join(e(x) for x in (f"sha256 {d.get('sha256')}" if d.get("sha256") else None,
                                         d.get("havola"), d.get("fayl"),
                                         f"olingan {d.get('olingan_vaqt')}" if d.get("olingan_vaqt") else None,
                                         f"post sanasi {d.get('post_sanasi')}" if d.get("post_sanasi") else None)
                          if x)
    warn = "".join(f'<p class="warn">⚠️ {e(d[k])}</p>' for k in ("video_qolda", "video_xato", "yuklash_xatosi")
                   if d.get(k))

    # ---- the material: the photo, the suspicious frames, the timeline
    img = ""
    if image_png:
        img = f'<img class="ad" src="data:image/png;base64,{base64.b64encode(image_png).decode()}" alt="reklama">'
    figs = []
    for fr in frames or []:
        idx, t, png = fr[0], fr[1], fr[2]
        cap = fr[3] if len(fr) > 3 else ""
        figs.append(f'<figure><img src="data:image/png;base64,{base64.b64encode(png).decode()}" alt="kadr {idx}">'
                    f'<figcaption><span class="tbadge">{_mmss(t)}</span> Kadr {idx}, {t:.1f} s'
                    + (f"<br>{e(cap)}" if cap else "") + "</figcaption></figure>")
    frames_html = (f"<h2>Shubhali kadrlar ({len(figs)})</h2><p class=\"meta\">Topilmalar, kadrdagi da'volar va dalil "
                   f"yozuvlari ko'rsatgan kadrlar; ramka bilan belgilangan joy topilmaning o'zi.</p>"
                   f"<div class=\"frames\">{''.join(figs)}</div>") if figs else ""
    timeline = ""
    v = report.get("video") or {}
    if v.get("reklama_qismlari") is not None:  # video: advertising segments on a timeline
        ids = [f.get("id", "") for f in found]
        trs = []
        for q in v["reklama_qismlari"]:
            mark = q.get("reklama_belgisi") or {}
            mark_txt = ("bor: «" + e(mark.get("iqtibos") or "") + "»") if mark.get("bor") else (
                "yo'q" if mark.get("bor") is False else "—")
            claims = "".join(f"<li>{_mmss(c.get('vaqt_s'))} ({e(c.get('manba'))}, {e(c.get('turi'))}): "
                             f"«{e(c['iqtibos'])}»"
                             + ("" if c.get("tasdiqlandi") else " <small>(matnda tasdiqlanmadi)</small>") + "</li>"
                             for c in q.get("davolar", []))
            trs.append(f"<tr><td class=\"num\">{_mmss(q['boshlanish_s'])}–{_mmss(q['tugash_s'])}</td>"
                       f"<td><span class=\"badge {str(q.get('daraja', 'YASHIL')).lower()}\">{e(q.get('daraja'))}</span>"
                       f"</td><td>{e(q.get('reklama_beruvchi') or '—')}</td><td>{mark_txt}</td>"
                       f"<td>{e(', '.join(ids[i] for i in q.get('topilmalar', []) if i < len(ids)) or '—')}</td>"
                       f"<td>{e(q.get('izoh'))}{'<ul>' + claims + '</ul>' if claims else ''}</td></tr>")
        src = {"claude": "Claude (kadrlar + nutq), kodda tekshirilgan", "butun_video": "butun video bitta qism"}
        speech = v.get("nutq") or {}
        timeline = (f"<h3>Reklama qismlari (vaqt chizig'i)</h3><p class=\"meta\">Video {_mmss(v.get('davomiylik_s'))}"
                    f" · qismlar: {e(src.get(v.get('qismlar_manbasi'), v.get('qismlar_manbasi')))} · nutq: "
                    f"{e(v.get('nutq_holati'))}{' (' + e(speech.get('til')) + ')' if speech.get('til') else ''}</p>"
                    "<table class=\"grid tl\"><tr><th>Vaqt</th><th>Daraja</th><th>Reklama beruvchi</th>"
                    "<th>Reklama belgisi</th><th>Topilmalar</th><th>Izoh va da'volar</th></tr>"
                    + ("".join(trs) or "<tr><td colspan=6>Reklama qismi topilmadi</td></tr>") + "</table>")

    kv = [("Hisobot ID", e(report.get("id", ""))), ("Tekshirilgan vaqt", html.escape(report.get("yaratilgan") or "")),
          ("Kirish turi", e(report.get("kirish_turi", ""))),
          ("Manba", f"{e(report.get('kanal') or '—')} ({e(report.get('kanal_turi') or 'turi nomalum')})"),
          ("Havola", e(d.get("havola") or "—")),
          ("Sana", f"{e(report.get('sana') or '')} ({e(report.get('sana_manbasi') or '')})"),
          ("Til", e(report.get("til", ""))), ("Kategoriya", e((report.get("kategoriya") or "").replace("_", " "))),
          ("Reklama ehtimoli", e(report.get("reklama_ehtimoli") or "—"))]
    kv_html = "".join(f"<tr><th>{k}</th><td>{val}</td></tr>" for k, val in kv)
    color = _LEVEL_COLOR.get(level, "#555")
    return f"""<!doctype html>
<html lang="uz"><head><meta charset="utf-8"><title>Reklama tekshiruvi {e(report.get('id', ''))}</title>
<style>
 @page {{ size: A4; margin: 14mm 12mm 16mm; }}
 * {{ box-sizing: border-box; }}
 body {{ font-family: "Segoe UI", Arial, sans-serif; margin: 0; color: #1f2937; font-size: 12.5px; line-height: 1.45; }}
 h1 {{ font-size: 19px; margin: 0; }} h2 {{ font-size: 15px; margin: 22px 0 8px; padding-bottom: 4px;
      border-bottom: 2px solid #1d4ed8; color: #1e3a8a; }} h3 {{ font-size: 13px; margin: 14px 0 6px; color: #1e3a8a; }}
 .top {{ display: flex; align-items: center; gap: 10px; padding-bottom: 10px; border-bottom: 1px solid #e5e7eb; }}
 .top .brand {{ flex: 1; }} .top .brand small {{ color: #6b7280; }} .top .rid {{ text-align: right; color: #6b7280;
      font-size: 11px; }}
 .verdict {{ margin: 14px 0; border: 1px solid #e5e7eb; border-left: 8px solid {color}; border-radius: 8px;
      padding: 12px 14px; background: #f9fafb; page-break-inside: avoid; }}
 .level {{ display: inline-block; padding: 5px 12px; color: #fff; font-weight: 700; border-radius: 6px;
      background: {color}; font-size: 14px; }}
 .verdict ul {{ margin: 8px 0 0; padding-left: 18px; }} .verdict li {{ margin: 2px 0; }}
 .badge {{ padding: 1px 7px; border-radius: 4px; color: #fff; font-size: 10.5px; font-weight: 700; }}
 .badge.qizil, mark.qizil {{ background: #c62828; color: #fff; }}
 .badge.sariq, mark.sariq {{ background: #f9a825; color: #000; }} .badge.yashil {{ background: #2e7d32; }}
 table.grid, table.kv {{ border-collapse: collapse; width: 100%; font-size: 11.5px; }}
 table.grid th, table.grid td, table.kv th, table.kv td {{ border: 1px solid #e5e7eb; padding: 5px 7px;
      vertical-align: top; text-align: left; }}
 table.grid th, table.kv th {{ background: #eff6ff; color: #1e3a8a; font-weight: 600; }}
 table.kv th {{ width: 28%; }} td.num {{ white-space: nowrap; font-family: Consolas, monospace; }}
 .ad {{ border: 1px solid #e5e7eb; border-radius: 6px; padding: 10px; background: #fafafa; white-space: normal; }}
 img.ad {{ max-width: 100%; max-height: 480px; display: block; margin: 8px auto; padding: 0; }}
 .frames {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
 figure {{ margin: 0; border: 1px solid #e5e7eb; border-radius: 6px; overflow: hidden; page-break-inside: avoid;
      background: #fff; }}
 figure img {{ width: 100%; max-height: 300px; object-fit: contain; background: #111; display: block; }}
 figcaption {{ padding: 6px 8px; font-size: 11px; color: #374151; }}
 .tbadge {{ background: #1d4ed8; color: #fff; border-radius: 4px; padding: 1px 6px; font-family: Consolas, monospace;
      font-weight: 700; }}
 .finding {{ border: 1px solid #e5e7eb; border-left: 5px solid #9ca3af; border-radius: 6px; padding: 8px 12px;
      margin: 10px 0; page-break-inside: avoid; }}
 .finding.qizil {{ border-left-color: #c62828; }} .finding.sariq {{ border-left-color: #f9a825; }}
 .fhead {{ font-size: 13px; }} .fmeta {{ display: block; color: #6b7280; font-size: 11px; margin-top: 2px; }}
 .lbl {{ margin-top: 7px; font-size: 10.5px; text-transform: uppercase; letter-spacing: .4px; color: #6b7280;
      font-weight: 700; }}
 .finding p {{ margin: 2px 0; }}
 p.parcha {{ background: #fff7d6; border-radius: 4px; padding: 3px 6px; }}
 blockquote {{ margin: 4px 0; padding: 6px 10px; background: #f1f5f9; border-left: 3px solid #1d4ed8;
      font-size: 11.5px; }}
 small, .meta {{ color: #6b7280; }} .disclaimer {{ margin-top: 18px; font-size: 10.5px; color: #6b7280;
      border-top: 1px solid #e5e7eb; padding-top: 8px; }}
 .warn {{ background: #fff7ed; border: 1px solid #fdba74; border-radius: 6px; padding: 6px 10px; }}
 ul.guess {{ color: #4b5563; }} ul.guess li {{ margin: 6px 0; }}
 .demo {{ background: #6a1b9a; color: #fff; font-weight: bold; padding: 6px 10px; border-radius: 6px; margin: 8px 0;
      letter-spacing: 0.5px; }}
 mark.dalil {{ background: #fde59a; color: #000; }}
 .jarima-kichik {{ color: #777; font-size: 11px; }} .jarima {{ font-size: 14px; margin: 8px 0 0; }}
 h3.bolim {{ font-size: 12.5px; margin: 12px 0 4px; color: #374151; }}
 p.para {{ margin: 3px 0; }} p.para b {{ color: #1d4ed8; font-family: Consolas, monospace; }}
 ul.ocr {{ font-size: 11px; color: #374151; margin: 4px 0; padding-left: 18px; }}
 .appendix {{ font-size: 11.5px; }}
</style></head><body>
<div class="top">{_logo_svg()}<div class="brand"><h1>Reklama tekshiruvi hisoboti</h1>
<small>AdNazorat · "Reklama to'g'risida"gi Qonun (O'RQ-776) bo'yicha</small></div>
<div class="rid">ID {e(report.get('id', ''))}<br>{html.escape((report.get('yaratilgan') or '')[:16].replace('T', ' '))} UTC</div></div>
{'<div class="demo">DEMO: namunaviy manbadan olingan material (to&#39;qima brendlar), haqiqiy qoidabuzarlik emas</div>' if d.get('demo') else ''}
<div class="verdict"><span class="level">{e(_LEVEL_TEXT.get(level, level))}</span>
<ul><li><b>Topilmalar:</b> {count_txt}</li>
<li><b>Kategoriya:</b> {e((report.get('kategoriya') or 'boshqa').replace('_', ' '))}</li>
<li><b>Tekshirildi:</b> {e(checked_text(report))}</li>
<li class="meta">tahlil rejimi: <b>{e(_mode_label(report))}</b></li></ul>
{sanction}</div>
{warn}
{short_html}
{f'<h2>Reklama</h2>{img}' if img else ''}
{frames_html}
<h2>Topilmalar batafsil ({len(found)})</h2>{''.join(rows) or "<p>Topilma yo'q.</p>"}
<h2>Reklama materiali</h2>{_text_sections(report)}
{timeline}
<h2>Asosiy ma'lumotlar</h2><table class="kv">{kv_html}</table>
<div class="appendix">{guesses_html}
{f'<h3>Eslatmalar</h3><ul>{notes}</ul>' if notes else ''}
{f'<h3>Inspektor qarorlari</h3><ul>{reviews}</ul>' if reviews else ''}
<h3>Dalil izlari</h3><p class="meta">Dalil: {evidence}</p></div>
<p class="disclaimer">{e(report.get('ogohlantirish', ''))} Qonun iqtiboslari "Reklama to'g'risida"gi Qonun
 (O'RQ-776) rasmiy matnidan so'zma-so'z olingan.</p>
</body></html>"""


def find_browser() -> str | None:
    env = os.environ.get("AI17_BROWSER")
    for p in ([env] if env else []) + BROWSERS:
        if p and Path(p).exists():
            return p
    for name in ("msedge", "chrome", "chromium", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


PDF_SLOTS = threading.BoundedSemaphore(2)  # browsers printing at the same time (docs/17, X9)
PDF_WAIT_S = 60.0


def html_to_pdf(html_text: str, timeout: float = 90.0) -> bytes:
    """Print HTML to PDF with a headless Chromium browser (Edge or Chrome), no extra Python package. At most two
    browsers at once; the next request waits PDF_WAIT_S, then 429."""
    browser = find_browser()
    if browser is None:
        raise HTTPException(501, "PDF uchun Edge yoki Chrome topilmadi (AI17_BROWSER). HTML hisobotni brauzerda chop eting.")
    if not PDF_SLOTS.acquire(timeout=PDF_WAIT_S):
        raise HTTPException(429, "PDF navbati band: birozdan keyin qayta urinib ko'ring")
    try:
        return _print_pdf(browser, html_text, timeout)
    finally:
        PDF_SLOTS.release()


def _print_pdf(browser: str, html_text: str, timeout: float) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "hisobot.html", Path(d) / "hisobot.pdf"
        src.write_text(html_text, encoding="utf-8")
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer",
               f"--user-data-dir={Path(d) / 'profil'}", f"--print-to-pdf={out}", src.as_uri()]
        try:
            subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as e:
            raise HTTPException(504, "PDF tayyorlash vaqti tugadi") from e
        if not out.exists() or out.stat().st_size == 0:
            raise HTTPException(500, "PDF tayyorlanmadi")
        return out.read_bytes()


def warm_up(app: FastAPI) -> threading.Thread:
    """Demo warm-up (scripts/serve.py): load the OCR models and print one tiny PDF in a background thread, so the
    first real image and the first PDF are fast. Chrome's very first headless start after boot took ~7 s on the
    demo Mac; the OCR models load on the first image. Errors are only printed: the server works without warm-up."""
    svc = app.state.svc

    def run() -> None:
        import time

        t0 = time.perf_counter()
        try:
            from PIL import Image

            img = Image.new("RGB", (320, 80), "white")
            with svc.ocr_lock:
                svc.ocr(img)
            print(f"[isitish] OCR tayyor: {time.perf_counter() - t0:.1f} s", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"[isitish] OCR yuklanmadi: {e}", flush=True)
        t2 = time.perf_counter()
        try:  # ASR models from .env (uz -> rubaiSTT, ru -> Whisper); missing ones are only reported
            from .video_ads import asr_config, get_hf_asr, get_whisper

            cfg = asr_config()
            for name in dict.fromkeys([cfg["uz"], cfg["ru"]]):
                t3 = time.perf_counter()
                try:
                    get_whisper() if name == "whisper" else get_hf_asr(name)
                    print(f"[isitish] ASR {name} tayyor: {time.perf_counter() - t3:.1f} s", flush=True)
                except Exception as e:  # noqa: BLE001 - not in the local cache: video works without speech
                    print(f"[isitish] ASR {name} yuklanmadi: {type(e).__name__}: {str(e)[:160]}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"[isitish] ASR: {e}", flush=True)
        t1 = time.perf_counter()
        try:
            if find_browser() is not None:
                html_to_pdf("<!doctype html><meta charset='utf-8'><p>isitish</p>", timeout=120.0)
                print(f"[isitish] PDF tayyor: {time.perf_counter() - t1:.1f} s", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"[isitish] PDF ishlamadi: {e}", flush=True)

    t = threading.Thread(target=run, name="isitish", daemon=True)
    t.start()
    return t


# ------------------------------------------------------------------------------------------- web UI

NO_UI_HTML = """<!doctype html><html lang="uz"><head><meta charset="utf-8"><title>Reklama nazorati</title></head>
<body style="font-family:Segoe UI,Arial,sans-serif;margin:40px;max-width:720px">
<h1>Interfeys hali qurilmagan</h1>
<p>Server ishlayapti: API <a href="/docs">/docs</a> sahifasida.</p>
<p>Interfeysni shu manzilda ochish uchun frontendni quring (bir marta), sahifani yangilang:</p>
<pre>cd web
npm install
npm run build</pre>
<p>Serverni qayta ishga tushirish shart emas: <code>web/dist</code> paydo bo'lishi bilan interfeys shu yerda ochiladi.</p>
</body></html>"""


class SpaStaticFiles(StaticFiles):
    """The built single-page UI (web/dist). It is checked on every request, so building the UI after the server
    started works without a restart. Unknown page paths get index.html (the UI uses a HashRouter, this is only a
    safety net); /api/... is never answered with the UI (an unknown API path stays a JSON 404 from the API)."""

    async def check_config(self) -> None:
        if Path(str(self.directory)).is_dir():  # the folder may not exist yet: no error, get_response explains
            await super().check_config()

    async def get_response(self, path: str, scope):
        root = Path(str(self.directory))
        if not (root / "index.html").is_file():
            if path in ("", ".", "index.html"):
                return HTMLResponse(NO_UI_HTML, status_code=404)
            raise StarletteHTTPException(status_code=404)
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or path.startswith("api/") or path == "api" or "." in Path(path).name:
                raise
            return await super().get_response("index.html", scope)


# ------------------------------------------------------------------------------------------- app

def create_app(data_dir: str | Path | None = None, kesh_dir: str | Path | None = None,
               model_path: str | None = None, llm_mode: str | None = None,
               models_dir: str | Path | None = None, web_dist: str | Path | None = None,
               llm_model: str | None = None) -> FastAPI:
    """llm_model: the LLM of the mode (scripts/eval.py passes --llm-model); None = the mode's standard model."""
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env", override=False)  # LLM_MODE etc. may live in .env (the key is never printed)
    except ImportError:  # pragma: no cover
        pass
    svc = Service(
        Path(data_dir or os.environ.get("AI17_DATA") or DEFAULT_DATA),
        Path(kesh_dir or os.environ.get("AI17_KESH") or DEFAULT_KESH),
        model_path if model_path is not None else os.environ.get("AI17_MODEL", str(DEFAULT_MODEL)),
        (llm_mode or os.environ.get("LLM_MODE") or "none"),
        llm_model,
    )
    app = FastAPI(title="Reklama nazorati API", version=VERSION,
                  description="\"Reklama to'g'risida\"gi Qonun (O'RQ-776) bo'yicha reklamani tekshirish. Javob formati: "
                              "models/namuna_natija.json. Bu yuridik xulosa emas, topilmalarni inspektor tasdiqlaydi.")
    origins = [o.strip() for o in os.environ.get("AI17_CORS_ORIGINS", DEFAULT_ORIGINS).split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False, allow_methods=["*"],
                       allow_headers=["*"])
    # DNS rebinding (docs/17, X7): a page in the inspector's browser must not reach this API under its own domain name.
    # Loopback names only, plus AI17_ALLOWED_HOSTS (scripts/serve.py adds the --host it listens on).
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    hosts = ["127.0.0.1", "localhost"] + [h.strip() for h in os.environ.get("AI17_ALLOWED_HOSTS", "").split(",")
                                           if h.strip()]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(dict.fromkeys(hosts)))
    app.state.svc = svc
    bench_dir = Path(models_dir or os.environ.get("AI17_MODELS_DIR") or DEFAULT_MODELS_DIR)
    web_dir = Path(web_dist or os.environ.get("AI17_WEB_DIST") or DEFAULT_WEB_DIST)

    def has_web() -> bool:
        return (web_dir / "index.html").is_file()

    def health_data() -> dict:
        return {"holat": "ok", "versiya": VERSION, "qoidalar": len(svc.engine.rules), "rejim": svc.mode_info(),
                "ocr": "yuklangan" if svc._ocr is not None else "birinchi rasmda yuklanadi",
                "pdf": find_browser() is not None}

    def health_flags() -> dict:  # env reads and one file check: cheap, always current
        # presentation mode (.env TAQDIMOT=1): the UI hides source names, @usernames and avatars
        return {"web": has_web(), "taqdimot": os.environ.get("TAQDIMOT", "0") == "1",
                # feature flags (.env KREATIV=1, TARMOQ=1; default off): the UI shows their pages only when on
                "imkoniyatlar": {"kreativ": os.environ.get("KREATIV", "0") == "1",
                                 "tarmoq": os.environ.get("TARMOQ", "0") == "1"}}

    health_cache: dict = {"t": 0.0, "data": None, "busy": False}

    def refresh_health() -> None:
        try:
            health_cache.update({"data": health_data(), "t": time.monotonic()})
        finally:
            health_cache["busy"] = False

    @app.get("/api/health", tags=["tizim"])
    async def health() -> dict:
        """On the event loop itself (not the worker threads): it answers at once even when every worker thread is busy
        with analyses or slow pages. The details are a snapshot refreshed in the background every 15 s."""
        if health_cache["data"] is None:
            from starlette.concurrency import run_in_threadpool

            health_cache["busy"] = True
            await run_in_threadpool(refresh_health)
        elif time.monotonic() - health_cache["t"] > 15 and not health_cache["busy"]:
            health_cache["busy"] = True
            threading.Thread(target=refresh_health, name="health", daemon=True).start()
        return {**health_cache["data"], **health_flags()}

    @app.get("/api/meta", tags=["tizim"])
    def meta() -> dict:
        e = svc.engine
        return {
            "qoidalar": [{"id": r.id, "nomi": r.title, "moddalar": r.articles, "daraja": r.level} for r in e.rules],
            "kategoriyalar": [{"id": c.id, "nomi": c.title} for c in e.categories],
            "kanal_turlari": {k: v.get("nomi", k) for k, v in e.channel_type_info.items()},
            "kanallar": {k: {"turi": v.get("turi"), "nomi": v.get("nomi")} for k, v in e.channels.items()},
            "manba_turlari": ["tg_uchinchi_tomon", "tg_oz_kanali", "bloger", "banner", "sayt", "instagram_skrinshot"],
            "darajalar": ["QIZIL", "SARIQ", "YASHIL"],
            "ogohlantirish": e.disclaimer,
        }

    @app.get("/api/benchmark/reels", tags=["tizim"])
    def benchmark_reels() -> dict:
        """Reels o'tkazuvchanligi: bitta reels bosqichlari vaqti va hovuz hajmi bo'yicha "1 soatda N ta reels"
        (scripts/reels_otkazuvchanlik.py o'lchovi, models/reels_otkazuvchanlik.json). O'lchanmagan bo'lsa 404."""
        p = Path(bench_dir) / "reels_otkazuvchanlik.json"
        if not p.exists():
            raise HTTPException(404, "O'tkazuvchanlik hali o'lchanmagan (scripts/reels_otkazuvchanlik.py)")
        return json.loads(p.read_text(encoding="utf-8"))

    @app.get("/api/benchmark", tags=["tizim"])
    def benchmark() -> dict:
        """4 rejim jadvali (docs/10, 5-bo'lim): yakuniy o'lchov hisobotlari (models/eval_toplamlar*.json), umumiy
        raqamlar va `toplamlar` da har bir to'plam alohida. Claude rejimlari kalit kelguncha holat "kutilmoqda" va
        raqamlar null."""
        from .benchmark import build_benchmark

        return build_benchmark(bench_dir)

    @app.post("/api/analyze/text", tags=["tahlil"])
    def analyze_text(req: TextRequest) -> dict:
        return svc.analyze_text(req.matn, kanal=req.kanal, manba_turi=req.manba_turi, sana=req.sana,
                                havola=req.havola, majburiy=req.majburiy)

    @app.post("/api/analyze/image", tags=["tahlil"])
    async def analyze_image(request: Request,
                            izoh_matn: str = Query("", max_length=MAX_TEXT, description="Post matni (rasm ostidagi)"),
                            kanal: str | None = Query(None), manba_turi: str | None = Query(None),
                            sana: str | None = Query(None), havola: str | None = Query(None),
                            majburiy: bool = Query(True)) -> dict:
        ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ctype not in IMAGE_TYPES:
            raise HTTPException(415, "Rasm so'rov tanasida yuboriladi: Content-Type image/jpeg, image/png yoki image/webp")
        data = await read_body(request, MAX_UPLOAD, "Rasm")
        from starlette.concurrency import run_in_threadpool

        return await run_in_threadpool(svc.analyze_image, data, IMAGE_TYPES[ctype], izoh_matn=izoh_matn,
                                       kanal=kanal, manba_turi=manba_turi, sana=sana, havola=havola,
                                       majburiy=majburiy)

    @app.post("/api/analyze/video", tags=["tahlil"])
    async def analyze_video(request: Request,
                            izoh_matn: str = Query("", max_length=MAX_TEXT, description="Post matni (video ostidagi)"),
                            kanal: str | None = Query(None), manba_turi: str | None = Query(None),
                            sana: str | None = Query(None), havola: str | None = Query(None),
                            majburiy: bool = Query(True),
                            fayl_nomi: str | None = Query(None, max_length=200,
                                                          description="Asl fayl nomi (zaxira transkript uchun)"),
                            fon: bool = Query(False, description="true: 202 va vazifa ID, holat GET /api/vazifa/{id}")):
        """Video so'rov tanasida (multipart emas), 3 daqiqagacha. ffmpeg: kalit kadrlar (sahna almashishi yoki har
        5 s, ko'pi bilan 12) va ovoz; nutq faster-whisper bilan matnga; Claude (LLM_MODE=claude) reklama qismlarini
        topadi; har bir qism mavjud matn tahlilidan o'tadi. Kalit bo'lmasa butun video bitta qism. Natija keshlanadi."""
        from .video import VideoError

        ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ctype not in VIDEO_TYPES:
            raise HTTPException(415, "Video so'rov tanasida yuboriladi: Content-Type video/mp4, video/quicktime yoki video/webm")
        if fon and svc.video_jobs_active() >= MAX_VIDEO_JOBS:  # before the body is read
            raise HTTPException(429, f"Video navbati to'la ({MAX_VIDEO_JOBS} ta). Biroz kutib qayta yuboring.")
        data = await read_body(request, MAX_VIDEO, "Video")
        kw = dict(izoh_matn=izoh_matn, kanal=kanal, manba_turi=manba_turi, sana=sana, havola=havola,
                  majburiy=majburiy, fayl_nomi=fayl_nomi)
        if fon:
            from fastapi.responses import JSONResponse

            return JSONResponse(svc.start_video_job(data, VIDEO_TYPES[ctype], **kw), status_code=202)
        from starlette.concurrency import run_in_threadpool

        try:
            return await run_in_threadpool(svc.analyze_video, data, VIDEO_TYPES[ctype], **kw)
        except VideoError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/api/vazifa/{job_id}", tags=["tahlil"])
    def video_job(job_id: str) -> dict:
        """Fon vazifasi holati: holat (kutilmoqda|ishlamoqda|tayyor|xato), bosqich, tayyor bo'lsa natija (hisobot)."""
        job = svc.jobs.get(job_id)
        if job is None or job.get("tur") != "video":
            raise HTTPException(404, "Vazifa topilmadi")
        return job

    def link_video(data: bytes, extra: dict, citizen: bool, **kw) -> dict | None:
        """A linked post's video -> the video pipeline (speech + frames). None, with the reason in
        extra["video_xato"], if it cannot be analysed: the caller checks the thumbnail and the caption instead.
        Citizens: one video at a time."""
        from .video import VideoError

        lock = svc.citizen_video_lock if citizen else None
        if lock is not None and not lock.acquire(blocking=False):
            raise HTTPException(429, "Hozir boshqa video tekshirilmoqda. 2-3 daqiqadan keyin qayta yuboring.")
        try:
            return svc.analyze_video(data, ".mp4", dalil_extra=extra, **kw)
        except VideoError as e:  # too long or broken
            extra["video_xato"] = str(e)
            return None
        finally:
            if lock is not None:
                lock.release()

    def fetch_ig(user: str) -> tuple:
        """(source, the account's last IG_SEARCH_LIMIT posts); HTTPException 502 for a token / not Business error."""
        from .link_check import IG_SEARCH_LIMIT, LinkError

        try:
            src = svc.link_checker.ig_source_factory(IG_SEARCH_LIMIT)
            return src, src.fetch(user)
        except LinkError as e:
            raise HTTPException(502, str(e)) from None
        except Exception as e:  # noqa: BLE001 - not Business/Creator (kod 110), token, limit, network
            text = str(e)
            private = "(kod 110)" in text or "Invalid user" in text or "kod 100)" in text
            raise HTTPException(502, IG_NOT_BUSINESS_BOT.format(u=user) if private
                                else f"Instagram postlari olinmadi: {text[:200]}") from None

    def analyze_instagram(havola: str, akkaunt: str | None, majburiy: bool, dalil_extra: dict | None,
                          llm: str, citizen: bool = False) -> dict:
        """One Instagram post or reel through the Graph API (Business Discovery, the server's IG_ACCESS_TOKEN): the
        account's last IG_SEARCH_LIMIT media are read and the post is found by its shortcode, so the account name is
        needed (from the link or `akkaunt`); without it the post is looked up among the monitored Instagram accounts.
        Video -> the video pipeline, else the image, else the caption."""
        from .link_check import IG_POST_NOT_MONITORED, IG_POST_RE, IG_RESERVED, IG_SEARCH_LIMIT, LinkError, find_ig_post
        from .monitoring import DownloadError

        m = IG_POST_RE.match(havola.strip())
        user = m.group(1) or "" if m else ""
        user = ("" if user.lower() in IG_RESERVED else user) or (akkaunt or "").strip().lstrip("@")
        user = user.removeprefix("https://").removeprefix("www.").removeprefix("instagram.com/").strip("/").lower()
        if not m or (user and not re.fullmatch(r"[a-z0-9._]{1,30}", user)):
            raise HTTPException(422, IG_NEED_ACCOUNT)
        if not user:  # no account: the monitored Instagram accounts
            try:
                src = svc.link_checker.ig_source_factory(IG_SEARCH_LIMIT)
            except LinkError as e:
                raise HTTPException(502, str(e)) from None
            found = find_ig_post(src, m.group(3), svc.link_checker.monitored_ig())
            if found is None:
                raise HTTPException(422, IG_POST_NOT_MONITORED)
            user, posts = found
        else:
            src, posts = fetch_ig(user)
        code = m.group(3)
        post = next((p for p in posts if f"/{code}" in (p.get("havola") or "")), None)
        if post is None:
            raise HTTPException(404, f"Post @{user} akkauntining oxirgi {IG_SEARCH_LIMIT} ta posti ichida topilmadi: "
                                     f"akkaunt nomini tekshiring yoki reklamaning ekran yozuvini yuboring.")
        try:
            src.load_media(post)
        except DownloadError:
            pass  # load_ig_media records the reasons in post["yuklash_xatosi"]
        extra = {"post_sanasi": post.get("sana"), "platforma": "instagram", **(dalil_extra or {})}
        if post.get("yuklash_xatosi"):
            extra["yuklash_xatosi"] = post["yuklash_xatosi"]
        kw = {"kanal": user, "sana": (post.get("sana") or "")[:10] or None, "havola": post.get("havola") or havola,
              "majburiy": majburiy, "dalil_extra": extra, "llm": llm}
        caption = post.get("matn") or ""
        if post.get("video"):
            kw_video = {k: v for k, v in kw.items() if k != "dalil_extra"}
            rep = link_video(post["video"], extra, citizen, izoh_matn=caption, fayl_nomi=f"{user}_{post['id']}.mp4",
                             egasi=[user], **kw_video)
            if rep is not None:
                return rep
        if post.get("media_turi") == "VIDEO":
            # why the video was not analysed: Instagram gave no file (music / downloads off), the download failed,
            # or the file could not be analysed; the result page shows it with "Ekrandan yozib tekshirish"
            if not post.get("media_url"):
                extra["video_sabab"], why = "api_bermadi", "Instagram API video faylini bermadi"
            elif post.get("yuklash_xatosi"):
                extra["video_sabab"], why = "yuklanmadi", "video yuklab olinmadi"
            else:
                extra["video_sabab"], why = "tahlil_xatosi", extra.get("video_xato") or "video tahlil qilinmadi"
            extra["video_qolda"] = VIDEO_NOT_CHECKED.format(sabab=why)
        if post.get("rasm"):
            return svc.analyze_image(post["rasm"], post.get("rasm_ext") or ".jpg", izoh_matn=caption,
                                     kirish_turi="havola", **kw)
        if caption.strip():
            return svc.analyze_text(caption, kirish_turi="havola", **kw)
        raise HTTPException(502, "Post media'si yuklab olinmadi va matni yo'q: reklamaning ekran yozuvini yuboring.")

    def analyze_link(havola: str, majburiy: bool, dalil_extra: dict | None = None, llm: str = "full",
                     akkaunt: str | None = None, citizen: bool = False) -> dict:
        from . import telegram
        from .complaints import CITIZEN_VIDEO_MAX_S
        from .link_check import IG_POST_RE

        if IG_POST_RE.match((havola or "").strip()):
            return analyze_instagram(havola, akkaunt, majburiy, dalil_extra, llm, citizen)
        if telegram.parse_post_link(havola) is None:
            raise HTTPException(422, "Ochiq Telegram post havolasi (https://t.me/<kanal>/<id>) yoki Instagram post "
                                     "havolasi (https://www.instagram.com/reel/<kod>/) kerak. TikTok hozircha yo'q: "
                                     "ekran yozuvini yuboring.")
        post = telegram.fetch_post(havola)
        if post is None:
            raise HTTPException(502, "Post olinmadi: kanal ochiq emas, post o'chirilgan yoki internet yo'q")
        extra = {"post_sanasi": post.get("sana"), "korishlar": post.get("korishlar"), **(dalil_extra or {})}
        sana = (post.get("sana") or "")[:10] or None
        if post.get("video"):  # the video itself (speech + frames), not only its thumbnail
            seconds = post.get("video_s") or 0
            if citizen and seconds > CITIZEN_VIDEO_MAX_S:
                extra["video_xato"] = f"video {seconds:.0f} soniya, fuqaro uchun {CITIZEN_VIDEO_MAX_S:.0f} soniyagacha"
            else:
                data = telegram.download_video(post.get("video_url")) if post.get("video_url") else None
                if data:
                    rep = link_video(data, extra, citizen, izoh_matn=post.get("matn") or "", kanal=post.get("kanal"),
                                     sana=sana, havola=post.get("havola"), majburiy=majburiy, llm=llm,
                                     fayl_nomi=f"{post.get('kanal')}_{post.get('id')}.mp4")
                    if rep is not None:
                        return rep
                else:
                    extra.setdefault("video_xato", "Telegram video faylini bermadi (katta video)")
            extra["video_qolda"] = VIDEO_NOT_CHECKED.format(sabab=extra["video_xato"])
        image = telegram.download_image(post["rasm_urllar"][0]) if post.get("rasm_urllar") else None
        if image:
            ext = ".png" if image[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"
            return svc.analyze_image(image, ext, izoh_matn=post.get("matn") or "", kanal=post.get("kanal"),
                                     sana=sana, havola=post.get("havola"), majburiy=majburiy,
                                     kirish_turi="havola", dalil_extra=extra, llm=llm)
        if not (post.get("matn") or "").strip():
            raise HTTPException(422, "Postda tekshiriladigan matn, rasm yoki video yo'q")
        return svc.analyze_text(post["matn"], kanal=post.get("kanal"), sana=sana, havola=post.get("havola"),
                                majburiy=majburiy, kirish_turi="havola", dalil_extra=extra, llm=llm)

    @app.post("/api/analyze/url", tags=["tahlil"])
    def analyze_url(req: UrlRequest) -> dict:
        return analyze_link(req.havola, req.majburiy, akkaunt=req.akkaunt)

    # ------------------------------------------------------------ link check (the "Havola" tab): last N posts
    @app.get("/api/links/detect", tags=["havola"])
    def link_detect(havola: str = Query(..., min_length=1, max_length=500)) -> dict:
        """Havola turi: tg_post | tg_kanal | ig_akkaunt | ig_post (422: tanilmadi). registr_turi: manba kuzatuv
        registrida bo'lsa uning turi (brend / bloger / ommaviy_kanal), formadagi "Akkaunt turi" shundan to'ladi."""
        from .link_check import LinkError, detect

        try:
            d = detect(havola)
        except LinkError as e:
            raise HTTPException(422, str(e)) from e
        name = d.get("kanal") or d.get("username")
        reg = svc.get_monitor().registry
        item = reg.get(f"{'tg' if d['platforma'] == 'telegram' else 'ig'}-{name.lower()}") if reg and name else None
        return {**d, "registr_turi": (item or {}).get("turi") if item else None}

    @app.get("/api/links/estimate", tags=["havola"])
    def link_estimate(platforma: str = Query("telegram", pattern="^(telegram|instagram)$"),
                      n: int = Query(10, ge=1, le=30)) -> dict:
        """Boshlashdan oldin: taxminiy vaqt (s) va narx ($), saqlangan tahlillar o'rtachasi bo'yicha."""
        return svc.link_checker.estimate(platforma, n)

    @app.post("/api/links/check", tags=["havola"], status_code=202)
    def link_check(req: LinkCheckRequest) -> dict:
        """Sahifa/kanalning oxirgi N posti yoki bitta Instagram post: fon vazifasi. Manba kuzatuvga qo'shilmaydi,
        bildirishnoma yaratilmaydi; natija Tarix'dagi "Tekshiruv" yozuvi (GET /api/links/checks/{id})."""
        from .link_check import LinkError

        try:
            return svc.link_checker.start(req.havola, req.n, req.akkaunt, req.turi)
        except LinkError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/api/links/checks", tags=["havola"])
    def link_checks(limit: int = Query(50, ge=1, le=200)) -> list[dict]:
        """Havola tekshiruvlari (Tarix), yangisi birinchi."""
        return svc.link_checker.list(limit)

    @app.get("/api/links/checks/{cid}", tags=["havola"])
    def link_check_get(cid: str) -> dict:
        """Ketayotgan vazifa (holat, bosqich "7/10: video yuklanmoqda…") yoki tayyor tekshiruv yozuvi."""
        r = svc.link_checker.get(cid)
        if r is None:
            raise HTTPException(404, "Tekshiruv topilmadi")
        return r

    # ------------------------------------------------------------ bulk checks of the monitored sources (Manbalar)
    def _bulk_mode(req: BulkCheckRequest) -> dict:
        from .link_check import LinkError, bulk_mode

        try:
            return bulk_mode(req.rejim, req.n, req.dan, req.gacha)
        except LinkError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/monitoring/bulk/estimate", tags=["kuzatuv"])
    def bulk_estimate(req: BulkCheckRequest) -> dict:
        """Boshlashdan oldin: har manba va jami postlar soni (Instagram media_count, Telegram taxmin), vaqt, narx;
        avval ko'rilganlar (qayta tahlil qilinmaydi). tasdiq_kerak: Hammasi yoki jami 100 dan ko'p."""
        from .link_check import LinkError

        try:
            return svc.link_checker.bulk_estimate(req.manbalar, _bulk_mode(req))
        except LinkError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/monitoring/bulk", tags=["kuzatuv"], status_code=202)
    def bulk_start(req: BulkCheckRequest, request: Request) -> dict:
        """Ommaviy tekshiruv (ADMIN_TOKEN): tanlangan manbalarning postlari kuzatuvchi yo'lidan o'tadi, topilmalar
        bildirishnoma navbatiga ("Ommaviy tekshiruv #id" belgisi bilan). Audit logga: kim, manbalar, postlar, narx."""
        from .link_check import LinkError

        who, ip = admin(request)
        mode = _bulk_mode(req)
        lc = svc.link_checker
        try:
            est = lc.bulk_estimate(req.manbalar, mode)
            job = lc.start_bulk(req.manbalar, mode, who)
        except LinkError as e:
            raise HTTPException(422, str(e)) from e
        reg = svc.get_monitor().registry
        if reg is not None:
            reg.audit("ommaviy_tekshiruv", job["id"], who, None,
                      {"manbalar": req.manbalar, "rejim": mode, "postlar": est["jami"]["postlar"],
                       "taxminiy_narx_usd": est["jami"]["narx_usd"]}, ip)
        return job

    @app.post("/api/links/checks/{cid}/stop", tags=["havola"])
    def check_stop(cid: str, request: Request) -> dict:
        """To'xtatish: ishlanayotgan postlar tugaydi, yangisi boshlanmaydi (havola va ommaviy tekshiruv). ADMIN_TOKEN."""
        admin(request)
        if not svc.link_checker.stop(cid):
            raise HTTPException(409, "Tekshiruv ketmayapti")
        return {"toxtatilmoqda": True}

    def _bulk_html(r: dict) -> str:
        def e(x: Any) -> str:
            return "" if x is None else _mx(x)

        cols = ("tekshirildi", "reklama", "noaniq", "oddiy", "QIZIL", "SARIQ", "bildirishnoma", "xato", "avval_korilgan")
        head = "".join(f"<th>{c.replace('_', ' ')}</th>" for c in cols)
        rows = "".join(f"<tr><td>{e(m['nomi'])} ({e(m['platforma'])})</td><td>{e(m['holat'])}</td>"
                       + "".join(f"<td>{e(m['sanoqlar'].get(c, 0))}</td>" for c in cols)
                       + f"<td>{e(m.get('xato') or m.get('izoh') or '')}</td></tr>" for m in r.get("manbalar", []))
        t = r.get("sanoqlar") or {}
        total = "<tr><td><b>Jami</b></td><td></td>" + "".join(f"<td><b>{e(t.get(c, 0))}</b></td>" for c in cols) + "<td></td></tr>"
        mode = r.get("rejim") or {}
        desc = {"n": f"oxirgi {mode.get('n')} ta", "hammasi": "hammasi",
                "oraliq": f"{mode.get('dan')} – {mode.get('gacha')}"}.get(mode.get("rejim"), "")
        return (f"<!doctype html><html lang=\"uz\"><head><meta charset=\"utf-8\"><title>Ommaviy tekshiruv {e(r.get('id'))}</title>"
                "<style>body{font-family:Arial,sans-serif;margin:24px;font-size:12px;color:#1a1a1a}"
                "table{border-collapse:collapse;width:100%;margin:10px 0}td,th{border:1px solid #ccc;padding:4px 6px;"
                "text-align:left;vertical-align:top}small{color:#555}</style></head><body>"
                f"<h1 style=\"font-size:18px\">Ommaviy tekshiruv #{e(r.get('id'))}</h1>"
                f"<p><small>{len(r.get('manbalar', []))} ta manba · {desc} · {e(r.get('kim'))} · {e(r.get('tugagan'))} · "
                f"{e(r.get('vaqt_s'))} s{' · TO‘XTATILDI' if r.get('toxtatildi') else ''}</small></p>"
                f"<table><tr><th>Manba</th><th>Holat</th>{head}<th>Izoh</th></tr>{rows}{total}</table>"
                "<p><small>QIZIL/SARIQ: tahlil natijasi. Bildirishnoma faqat reklama deb tasniflangan post uchun "
                "(«Ommaviy tekshiruv» belgisi bilan); noaniq postning SARIQ natijasi Tarix'da. Bu yuridik xulosa "
                "emas.</small></p></body></html>")

    def _link_check_html(r: dict) -> str:
        if r.get("tur") == "ommaviy_tekshiruv":
            return _bulk_html(r)
        def e(x: Any) -> str:
            return "" if x is None else _mx(x)

        c = r.get("sanoqlar") or {}
        names = {"tekshirildi": "Tekshirildi", "reklama": "Reklama", "noaniq": "Noaniq", "oddiy": "Oddiy",
                 "QIZIL": "QIZIL", "SARIQ": "SARIQ", "xato": "Xato"}
        counts = "".join(f"<td><b>{e(c.get(k, 0))}</b><br><small>{v}</small></td>" for k, v in names.items())
        rows = "".join(
            f"<tr><td>{e(x.get('daraja') or '—')}</td><td>{e(x.get('tur') or x.get('holat'))}</td>"
            f"<td>{e((x.get('sana') or '')[:10])}</td><td>{e(x.get('sarlavha') or x.get('sabab') or x.get('xato') or '')}</td>"
            f"<td>{e(x.get('havola') or x.get('post_id'))}</td></tr>" for x in r.get("postlar", []))
        return (f"<!doctype html><html lang=\"uz\"><head><meta charset=\"utf-8\"><title>Tekshiruv {e(r.get('id'))}</title>"
                "<style>body{font-family:Arial,sans-serif;margin:24px;font-size:12px;color:#1a1a1a}"
                "table{border-collapse:collapse;width:100%;margin:10px 0}td,th{border:1px solid #ccc;padding:4px 6px;"
                "text-align:left;vertical-align:top}.c td{text-align:center;font-size:13px}small{color:#555}</style>"
                f"</head><body><h1 style=\"font-size:18px\">Havola tekshiruvi: {e(r.get('manba'))} ({e(r.get('platforma'))})</h1>"
                f"<p><small>{e(r.get('havola'))} · oxirgi {e(r.get('n'))} ta post · {e(r.get('tugagan'))} · "
                f"{e(r.get('vaqt_s'))} s</small></p><table class=\"c\"><tr>{counts}</tr></table>"
                "<table><tr><th>Daraja</th><th>Turi</th><th>Sana</th><th>Topilma / sabab</th><th>Post</th></tr>"
                f"{rows}</table><p><small>Bu yuridik xulosa emas. Topilmalarni inspektor tasdiqlaydi.</small></p>"
                "</body></html>")

    @app.get("/api/links/checks/{cid}/html", tags=["havola"], response_class=HTMLResponse)
    def link_check_html(cid: str) -> HTMLResponse:
        r = svc.link_checker.get(cid)
        if r is None or r.get("tur") not in ("tekshiruv", "ommaviy_tekshiruv"):
            raise HTTPException(404, "Tayyor tekshiruv topilmadi")
        return HTMLResponse(_link_check_html(r))

    @app.get("/api/links/checks/{cid}/pdf", tags=["havola"])
    def link_check_pdf(cid: str) -> Response:
        """Umumiy PDF: faqat sanoqlar va ro'yxat (oddiy shablon)."""
        r = svc.link_checker.get(cid)
        if r is None or r.get("tur") not in ("tekshiruv", "ommaviy_tekshiruv"):
            raise HTTPException(404, "Tayyor tekshiruv topilmadi")
        return Response(html_to_pdf(_link_check_html(r)), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="tekshiruv_{cid}.pdf"'})

    @app.post("/api/channels/scan", tags=["kanal"], status_code=202)
    def scan(req: ScanRequest) -> dict:
        return svc.start_scan(req)

    @app.get("/api/channels/{job_id}", tags=["kanal"])
    def scan_status(job_id: str) -> dict:
        job = svc.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "Skaner topilmadi")
        return job

    @app.get("/api/reports", tags=["hisobot"])
    def list_reports(daraja: str | None = Query(None, pattern="^(QIZIL|SARIQ|YASHIL)$"),
                     kirish_turi: str | None = Query(None, pattern="^(matn|rasm|havola|video)$"),
                     dan: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD"),
                     gacha: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD"),
                     qaror: str | None = Query(None, pattern="^(korilmagan|tasdiqlangan|rad_etilgan)$"),
                     manba: str | None = Query(None, pattern="^(fuqaro|hammasi)$",
                                               description="fuqaro: fuqarolar shikoyati materiali; hammasi: ikkalasi"),
                     limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
        """Tahlillar tarixi, eng yangisi birinchi. Qaror: korilmagan, tasdiqlangan (kamida bitta topilma
        tasdiqlangan), rad_etilgan (ko'rilgan topilmalarning hammasi rad etilgan). Fuqarolar yuborgan material
        (shikoyat darvozasi) sukut bo'yicha kirmaydi: inspektor tarixi chiqindi bilan to'lmasin."""
        return svc.history(daraja=daraja, kirish_turi=kirish_turi, dan=dan, gacha=gacha, qaror=qaror, manba=manba,
                           limit=limit, offset=offset)

    @app.get("/api/reports/{rid}", tags=["hisobot"])
    def get_report(rid: str) -> dict:
        return svc.load(rid)

    def _annotated_png(report: dict) -> bytes | None:
        name = (report.get("dalil") or {}).get("fayl")
        if not name or "ocr" not in report or report.get("kirish_turi") == "video":
            return None
        path = svc.data_dir / "uploads" / name
        if not path.exists():
            return None
        from PIL import ImageDraw

        from .ocr import open_upright

        colors = {"QIZIL": (220, 30, 30), "SARIQ": (240, 180, 0)}
        img = open_upright(path).convert("RGB")  # boxes are in upright (EXIF-applied) coordinates
        d = ImageDraw.Draw(img)
        w = max(2, img.width // 400)
        for f in sorted(report.get("topilmalar", []), key=lambda f: f["daraja"] == "QIZIL"):
            for box in f.get("rasmdagi_joylar", []):
                d.polygon([tuple(p) for p in box], outline=colors.get(f["daraja"], (120, 120, 120)), width=w)
        import io

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    @app.get("/api/reports/{rid}/rasm", tags=["hisobot"])
    def report_image(rid: str, belgilangan: bool = Query(False), asl: bool = Query(False)) -> Response:
        """Image for display: upright (EXIF orientation applied, same coordinates as rasmdagi_joylar).
        belgilangan=1: with finding boxes. asl=1: the uploaded bytes unchanged (their sha256 is in dalil)."""
        report = svc.load(rid)
        name = (report.get("dalil") or {}).get("fayl")
        if not name:
            raise HTTPException(404, "Bu hisobotda rasm yo'q")
        if belgilangan:
            png = _annotated_png(report)
            if png is None:
                raise HTTPException(404, "Rasm topilmadi")
            return Response(png, media_type="image/png")
        path = svc.data_dir / "uploads" / Path(name).name
        if not path.exists():
            raise HTTPException(404, "Rasm topilmadi")
        media = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(path.suffix, "application/octet-stream")
        from .ocr import exif_orientation, open_upright

        if not asl and exif_orientation(path) != 1:
            import io

            buf = io.BytesIO()
            open_upright(path).convert("RGB").save(buf, format="JPEG", quality=92)
            return Response(buf.getvalue(), media_type="image/jpeg")
        return Response(path.read_bytes(), media_type=media)

    @app.get("/api/reports/{rid}/kadr/{indeks}", tags=["hisobot"])
    def report_frame(rid: str, indeks: int, belgilangan: bool = Query(False)) -> Response:
        """Videoning olingan kadri (dalil). belgilangan=1: shu kadrdagi topilmalar ramkalari bilan."""
        report = svc.load(rid)
        digest = (report.get("dalil") or {}).get("sha256", "")
        if report.get("kirish_turi") != "video" or not re.fullmatch(r"[0-9a-f]{64}", digest or ""):
            raise HTTPException(404, "Bu hisobotda video yo'q")
        path = svc.frames_dir(digest) / f"{int(indeks)}.jpg"
        if not path.exists():
            raise HTTPException(404, "Kadr topilmadi")
        if not belgilangan:
            return Response(path.read_bytes(), media_type="image/jpeg")
        import io

        from PIL import Image, ImageDraw

        colors = {"QIZIL": (220, 30, 30), "SARIQ": (240, 180, 0)}
        img = Image.open(path).convert("RGB")
        d = ImageDraw.Draw(img)
        w = max(2, img.width // 400)
        for f in sorted(report.get("topilmalar", []), key=lambda f: f["daraja"] == "QIZIL"):
            for k in f.get("kadrlar", []):
                if k.get("indeks") == indeks:
                    for box in k.get("joylar", []):
                        d.polygon([tuple(pt) for pt in box], outline=colors.get(f["daraja"], (120, 120, 120)), width=w)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return Response(buf.getvalue(), media_type="image/png")

    def _video_frames(report: dict, limit: int = 6) -> list[tuple[int, float, bytes, str]]:
        """The suspicious frames for the report: the frames the findings point to, the frames of on-screen claims
        in the ad segments ("MAKSUS AKSIYA!") and the frames where a finding's excerpt was read on screen. Each with
        why it was picked; the frames with most reasons first, at most `limit`, shown in time order."""
        if report.get("kirish_turi") != "video":
            return []
        v = report.get("video") or {}
        taken = sorted(v.get("kadrlar") or [], key=lambda k: float(k.get("vaqt_s") or 0))

        def nearest(t: Any) -> dict | None:  # the last frame taken at (or just before) t
            best = None
            for k in taken:
                if float(k.get("vaqt_s") or 0) <= float(t or 0) + 0.6:
                    best = k
            return best or (taken[0] if taken else None)

        picks: dict[int, dict] = {}

        def add(idx: Any, t: Any, why: str) -> None:
            item = picks.setdefault(int(idx), {"t": float(t or 0), "why": []})
            if why and why not in item["why"]:
                item["why"].append(why)

        found = report.get("topilmalar", [])
        for f in found:
            for k in f.get("kadrlar", []):
                add(k["indeks"], k.get("vaqt_s"), f"{f.get('id', '')}: {f.get('nomi', '')}")
        for q in v.get("reklama_qismlari") or []:
            for c in q.get("davolar", []):
                if c.get("manba") == "kadr" and c.get("vaqt_s") is not None and (k := nearest(c["vaqt_s"])):
                    add(k["indeks"], k.get("vaqt_s"), f"kadrdagi da'vo: «{c.get('iqtibos', '')}»")
        quotes = [p["matn"].lower() for f in found for p in f.get("parchalar", []) if len(p.get("matn") or "") >= 3]
        for ln in v.get("satrlar") or []:
            t = (ln.get("matn") or "").strip().lower()
            if len(t) >= 3 and any(q in t or t in q for q in quotes) and (k := nearest(ln.get("birinchi_vaqt_s"))):
                add(k["indeks"], k.get("vaqt_s"), f"ekrandagi yozuv: «{ln.get('matn')}»")
        chosen = sorted(sorted(picks, key=lambda i: (-len(picks[i]["why"]), i))[:limit])
        out = []
        for idx in chosen:
            try:
                r = report_frame(report["id"], idx, belgilangan=True)
            except HTTPException:  # the frame file is gone (old report): skip it
                continue
            out.append((idx, picks[idx]["t"], r.body, " · ".join(picks[idx]["why"])[:400]))
        return out

    def _alert_holat(rid: str) -> str | None:
        try:
            return svc.get_monitor().alert_status_for_report(rid)
        except Exception:  # noqa: BLE001 - no monitor: a manual check
            return None

    @app.get("/api/reports/{rid}/video", tags=["hisobot"])
    def report_video(rid: str):
        """Yuklangan video (dalil): bildirishnoma sahifasidagi pleyer uchun, Range so'rovlari bilan."""
        from fastapi.responses import FileResponse

        report = svc.load(rid)
        name = (report.get("dalil") or {}).get("fayl")
        if report.get("kirish_turi") != "video" or not name:
            raise HTTPException(404, "Bu hisobotda video yo'q")
        path = svc.data_dir / "uploads" / Path(name).name
        if not path.exists():
            raise HTTPException(404, "Video topilmadi")
        media = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}.get(path.suffix, "video/mp4")
        return FileResponse(path, media_type=media)

    @app.get("/api/reports/{rid}/html", tags=["hisobot"], response_class=HTMLResponse)
    def report_html(rid: str) -> HTMLResponse:
        report = svc.load(rid)
        return HTMLResponse(render_html(report, _annotated_png(report), _video_frames(report), _alert_holat(rid)))

    @app.get("/api/reports/{rid}/pdf", tags=["hisobot"])
    def report_pdf(rid: str) -> Response:
        report = svc.load(rid)
        pdf = html_to_pdf(render_html(report, _annotated_png(report), _video_frames(report), _alert_holat(rid)))
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="hisobot_{rid}.pdf"'})

    @app.post("/api/reports/{rid}/review", tags=["hisobot"])
    def review(rid: str, req: ReviewRequest, request: Request) -> dict:
        """Inspektor qarori (ADMIN_TOKEN bo'lsa kalit bilan): o'qitish to'plamiga yoziladi, `kim` audit uchun."""
        who, _ = admin(request)
        verdict = {"tasdiqlash": "tasdiqlash", "confirm": "tasdiqlash", "rad_etish": "rad_etish",
                   "reject": "rad_etish"}.get(req.qaror.strip().lower())
        if verdict is None:
            raise HTTPException(422, "qaror: tasdiqlash | rad_etish (confirm | reject)")
        report = svc.load(rid)
        ids = {f.get("id") for f in report.get("topilmalar", [])} | {f["qoida_id"] for f in report.get("topilmalar", [])}
        if req.topilma not in ids:
            raise HTTPException(404, f"Topilma topilmadi: {req.topilma}")
        item = {"topilma": req.topilma, "qaror": verdict, "izoh": req.izoh, "vaqt": _now(), "kim": who}
        report.setdefault("korib_chiqish", []).append(item)
        svc.save(report)
        with svc.store_lock, (svc.data_dir / "reviews.jsonl").open("a", encoding="utf-8") as f:
            # inspector feedback becomes a dataset later (docs/04): report id, finding, verdict
            f.write(json.dumps({"hisobot": rid, **item}, ensure_ascii=False) + "\n")
        return {"hisobot": rid, "korib_chiqish": report["korib_chiqish"]}

    # ---------------------------------------------------------------- monitoring (web/src/lib/kuzatuv.ts)
    @app.get("/api/monitoring/sources", tags=["kuzatuv"])
    def monitoring_sources() -> list[dict]:
        """Kuzatilayotgan Telegram kanallari va Instagram akkauntlari (30 kunlik tekshirilgan va qoidabuzarlik soni)."""
        return svc.get_monitor().sources()

    def admin(request: Request) -> tuple[str, str | None]:
        """ADMIN_TOKEN set (.env): changes need it, header "Authorization: Bearer <token>" or "X-Admin-Token".
        Not set (demo, one computer): changes are open; the audit log still records who (X-Admin-Ism) and the IP.
        -> (who, ip)"""
        import hmac

        want = os.environ.get("ADMIN_TOKEN", "")
        if want:
            auth = request.headers.get("authorization", "")
            got = auth[7:].strip() if auth.lower().startswith("bearer ") else request.headers.get("x-admin-token", "")
            if not got or not hmac.compare_digest(got.encode(), want.encode()):
                raise HTTPException(401, "Admin kaliti noto'g'ri yoki berilmagan")
        from urllib.parse import unquote

        who = unquote(request.headers.get("x-admin-ism") or "").strip() or "admin"
        return who[:100], request.client.host if request.client else None

    def registry():
        mon = svc.get_monitor()
        if mon.registry is None:
            raise HTTPException(409, "Kuzatuvchi qat'iy ro'yxat rejimida: manbalarni boshqarib bo'lmaydi")
        return mon

    @app.post("/api/monitoring/sources", tags=["kuzatuv"], status_code=201)
    def monitoring_source_add(req: SourceAdd, request: Request) -> dict:
        """Manba qo'shish (ADMIN_TOKEN). Telegram: @kanal, kanal yoki https://t.me/kanal bir xil. Instagram: Business
        Discovery bilan tekshiriladi; token bo'lmasa ogohlantirish bilan saqlanadi. Takroriy manba qo'shilmaydi."""
        from .monitoring import IgNotBusiness

        who, ip = admin(request)
        mon = registry()
        try:
            item, warning = mon.registry.add(req.platforma, req.username, req.izoh, req.qoshgan or who, ip,
                                             verify=mon.verify_source, til=req.til, turi=req.turi)
        except IgNotBusiness as e:
            raise HTTPException(422, str(e)) from e
        except ValueError as e:
            raise HTTPException(409 if "allaqachon" in str(e) else 422, str(e)) from e
        return {"manba": mon._registry_row(item), "ogohlantirish": warning}

    @app.get("/api/monitoring/sources/{sid}/profil", tags=["kuzatuv"])
    def monitoring_source_profile(sid: str, yangilash: bool = Query(False, description="Keshni chetlab o'tish")) -> dict:
        """Manba profili: Business Discovery / t.me ma'lumoti (6 soat keshlanadi), postlar to'ri holati bilan, ochiq
        ishlar, aniqlangan brendlar, audit tarixi va bizning ko'rsatkichlar."""
        from .profile import build

        out = build(svc.get_monitor(), sid, yangilash)
        if out is None:
            raise HTTPException(404, "Manba topilmadi")
        return out

    # ------------------------------------------------ advertiser network (app/tarmoq.py) and creatives (app/kreativ.py)
    def need(flag: str) -> None:
        if os.environ.get(flag, "0") != "1":
            raise HTTPException(404, f"Bu imkoniyat o'chiq (.env {flag}=1)")

    @app.get("/api/tarmoq", tags=["tarmoq"])
    def network() -> dict:
        """Reklama beruvchilar jadvali va reklama beruvchi <-> manba bog'lanishlari (graf uchun). TARMOQ=1."""
        need("TARMOQ")
        from . import tarmoq

        net = tarmoq.build(svc.get_monitor())
        net.pop("postlar", None)
        return net

    @app.get("/api/tarmoq/beruvchi/{bid}", tags=["tarmoq"])
    def network_advertiser(bid: str) -> dict:
        """Reklama beruvchi profili: blogerlar, kreativlar, barcha postlar, vaqt chizig'i. TARMOQ=1."""
        need("TARMOQ")
        from . import tarmoq

        out = tarmoq.profile(svc.get_monitor(), bid)
        if out is None:
            raise HTTPException(404, "Reklama beruvchi topilmadi")
        return out

    @app.post("/api/tarmoq/birlashtirish", tags=["tarmoq"])
    def network_merge(req: AdvertiserMerge, request: Request) -> dict:
        """Ikki reklama beruvchi bitta (barcha aliaslari ko'chadi). Audit logga yoziladi. ADMIN_TOKEN, TARMOQ=1."""
        need("TARMOQ")
        who, ip = admin(request)
        from . import tarmoq

        try:
            return tarmoq.merge(svc.get_monitor(), req.manba, req.ichiga, who, ip)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/tarmoq/ajratish", tags=["tarmoq"])
    def network_split(req: AdvertiserSplit, request: Request) -> dict:
        """Aliaslarni alohida reklama beruvchiga ajratish. Audit logga yoziladi. ADMIN_TOKEN, TARMOQ=1."""
        need("TARMOQ")
        who, ip = admin(request)
        from . import tarmoq

        try:
            return tarmoq.split(svc.get_monitor(), req.beruvchi, req.aliaslar, who, ip)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/tarmoq/emas", tags=["tarmoq"])
    def network_reject(req: AdvertiserReject, request: Request) -> dict:
        """"Bu reklama beruvchi emas" (umumiy so'z, interfeys nomi...): uning nomlari postlardan olib tashlanadi;
        emas=false qayta tiklaydi. Audit logga yoziladi. ADMIN_TOKEN, TARMOQ=1."""
        need("TARMOQ")
        who, ip = admin(request)
        from . import tarmoq

        try:
            return tarmoq.reject(svc.get_monitor(), req.beruvchi, req.emas, who, ip)
        except ValueError as e:
            raise HTTPException(404, str(e)) from e

    @app.post("/api/tarmoq/ish-ochish", tags=["tarmoq"])
    def network_open_case(req: OpenCase, request: Request) -> dict:
        """Inspektor ishni qo'lda ochadi (ish ochilmagan tahlil qilingan post: masalan belgisiz, tijoriy dalil
        topilmagan). QIZIL/SARIQ topilma -> oddiy ish, aks holda "yashirin reklama ehtimoli". Hisobot
        o'zgarmaydi. Audit logga yoziladi. ADMIN_TOKEN, TARMOQ=1."""
        need("TARMOQ")
        who, ip = admin(request)
        from . import tarmoq

        try:
            return tarmoq.open_case(svc.get_monitor(), req.hisobot, who, ip, req.sabab)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    def creative_state(mon):
        alerts = {a["id"]: a for a in mon._alerts_raw()}

        def state(pl: dict) -> str | None:
            a = alerts.get(pl.get("bildirishnoma") or "")
            return a.get("holat") if a else pl.get("turi")
        return state

    @app.get("/api/kreativlar", tags=["kreativ"])
    def creatives(limit: int = Query(100, ge=1, le=1000)) -> dict:
        """Kreativlar (bir xil reklama): joylashuvlar, reklama beruvchi, qamrov. KREATIV=1."""
        need("KREATIV")
        from .kreativ import KreativStore

        mon = svc.get_monitor()
        rows = KreativStore(svc.data_dir).all_views(creative_state(mon))
        return {"jami": len(rows), "takrorlangan": sum(r["soni"] > 1 for r in rows), "kreativlar": rows[:limit]}

    @app.get("/api/kreativlar/{cid}", tags=["kreativ"])
    def creative(cid: str) -> dict:
        need("KREATIV")
        from .kreativ import KreativStore

        out = KreativStore(svc.data_dir).view(cid, creative_state(svc.get_monitor()))
        if out is None:
            raise HTTPException(404, "Kreativ topilmadi")
        return out

    @app.get("/api/monitoring/sources/{sid}/avatar", tags=["kuzatuv"])
    def monitoring_source_avatar(sid: str):
        from fastapi.responses import FileResponse

        from .profile import avatar_path

        p = avatar_path(svc.get_monitor(), sid) if re.fullmatch(r"(ig|tg)-[\w.]{1,64}", sid) else None
        if p is None or not p.exists():
            raise HTTPException(404, "Rasm yo'q")
        return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    @app.patch("/api/monitoring/sources/{sid}", tags=["kuzatuv"])
    def monitoring_source_patch(sid: str, req: SourcePatch, request: Request) -> dict:
        """faol, izoh, nom yoki til (ADMIN_TOKEN). Har o'zgarish audit logga yoziladi."""
        who, ip = admin(request)
        mon = registry()
        try:
            item = mon.registry.update(sid, req.qoshgan or who, ip, faol=req.faol, izoh=req.izoh, nom=req.nom,
                                       til=req.til, turi=req.turi)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        if item is None:
            raise HTTPException(404, "Manba topilmadi")
        if req.faol is False:  # taken off the monitoring: its caches go (as DELETE)
            return {"manba": mon._registry_row(item),
                    "kesh_tozalandi": mon.clear_source_cache(item["platforma"], item["username"], req.qoshgan or who, ip)}
        return {"manba": mon._registry_row(item)}

    @app.delete("/api/monitoring/sources/{sid}", tags=["kuzatuv"])
    def monitoring_source_delete(sid: str, request: Request) -> dict:
        """Faolsizlantirish (ADMIN_TOKEN): manba butunlay o'chirilmaydi, eski bildirishnomalar va dalillar qoladi.
        Keshlari tozalanadi (ko'rilgan postlar, havola keshi, profil keshi): qayta qo'shilsa hammasi yangidan
        tekshiriladi, eski natijalar qayta ishlatilmaydi. Audit logga yoziladi."""
        who, ip = admin(request)
        mon = registry()
        item = mon.registry.update(sid, who, ip, faol=False)
        if item is None:
            raise HTTPException(404, "Manba topilmadi")
        cleared = mon.clear_source_cache(item["platforma"], item["username"], who, ip)  # history stays, caches go
        return {"manba": mon._registry_row(item), "kesh_tozalandi": cleared}

    @app.get("/api/monitoring/audit", tags=["kuzatuv"])
    def monitoring_audit(request: Request, limit: int = Query(200, ge=1, le=2000)) -> list[dict]:
        """Kim, qachon, qaysi manbani qo'shdi, o'zgartirdi yoki faolsizlantirdi (yangisi birinchi). ADMIN_TOKEN."""
        admin(request)
        mon = svc.get_monitor()
        return mon.registry.audit_rows(limit) if mon.registry is not None else []

    @app.get("/api/monitoring/alerts", tags=["kuzatuv"])
    def monitoring_alerts(holat: str | None = Query(None), platforma: str | None = Query(None),
                          daraja: str | None = Query(None), limit: int = Query(200, ge=1, le=1000)) -> dict:
        """Inspektor navbati: QIZIL birinchi, keyin SARIQ; daraja ichida yangisi birinchi."""
        return svc.get_monitor().alerts(holat=holat, daraja=daraja, limit=limit, platforma=platforma)

    @app.get("/api/monitoring/alerts/{aid}", tags=["kuzatuv"])
    def monitoring_alert(aid: str) -> dict:
        a = svc.get_monitor().alert(aid)
        if a is None:
            raise HTTPException(404, "Bildirishnoma topilmadi")
        return a

    @app.post("/api/monitoring/alerts/{aid}", tags=["kuzatuv"])
    def monitoring_alert_update(aid: str, req: AlertUpdate, request: Request) -> dict:
        """Holat: yangi | korilmoqda (ko'rildi) | tasdiqlangan | rad_etilgan; oqilgan; izoh. ADMIN_TOKEN."""
        who, ip = admin(request)
        try:
            a = svc.get_monitor().update(aid, holat=req.holat, oqilgan=req.oqilgan, izoh=req.izoh, who=who, ip=ip)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        if a is None:
            raise HTTPException(404, "Bildirishnoma topilmadi")
        return a

    @app.post("/api/monitoring/alerts/{aid}/qayta-tahlil", tags=["kuzatuv"])
    def monitoring_alert_reanalyze(aid: str, request: Request,
                                   sabab: str | None = Query(None, max_length=300, description="Audit uchun sabab")) -> dict:
        """Postni joriy qoidalar bilan qayta tahlil qilish (saqlangan video / rasm / matndan). Yangi hisobot keyingi
        versiya bo'ladi, eskisi o'chirilmaydi va ochiladi (hisobot_tarixi). Audit logga yoziladi. ADMIN_TOKEN."""
        who, ip = admin(request)
        try:
            return svc.get_monitor().reanalyze_alert(aid, who=who, ip=ip, sabab=sabab)
        except ValueError as e:
            raise HTTPException(404 if "topilmadi" in str(e) and "fayl" not in str(e) else 422, str(e)) from e

    @app.post("/api/monitoring/alerts/{aid}/video", tags=["kuzatuv"])
    def monitoring_alert_attach_video(aid: str, req: AttachVideo, request: Request) -> dict:
        """"Video qo'lda yuklansin": inspektor ekrandan yozib (yoki faylni) tahlil qilgan video hisobotini
        bildirishnomaga keyingi versiya sifatida biriktiradi; dalil paketi shu videodan yaratiladi. ADMIN_TOKEN."""
        who, ip = admin(request)
        try:
            return svc.get_monitor().attach_video_report(aid, req.hisobot_id, who=who, ip=ip)
        except ValueError as e:
            raise HTTPException(404 if "topilmadi" in str(e) else 422, str(e)) from e

    @app.get("/api/monitoring/alerts/{aid}/dalil.zip", tags=["kuzatuv"])
    def monitoring_alert_evidence(aid: str, request: Request):
        """Dalil paketi (ZIP): klip (qoidabuzarlik oralig'i +-3 s), asl video, kalit kadrlar, transkript bo'lagi,
        caption, manifest.json (asl havola, olingan vaqt UTC, har faylning SHA-256). Yuklashdan oldin xeshlar
        tekshiriladi; mos kelmasa 409. Audit logga yoziladi."""
        from urllib.parse import unquote

        from fastapi.responses import Response

        from . import evidence

        mon = svc.get_monitor()
        p = mon.dir / "alerts" / f"{aid}.json" if re.fullmatch(r"[0-9a-f]{12}", aid) else None
        if p is None or not p.exists():
            raise HTTPException(404, "Bildirishnoma topilmadi")
        a = json.loads(p.read_text(encoding="utf-8"))
        if evidence.manifest_of(mon.evidence_dir, aid) is None:
            note = mon.ensure_evidence(a)
            if not note or note.get("xato"):
                raise HTTPException(422, (note or {}).get("xato") or "Dalil paketi faqat video bildirishnoma uchun")
        problems = evidence.verify(mon.evidence_dir, aid)
        if problems:
            raise HTTPException(409, "Dalil paketi butun emas: " + "; ".join(problems))
        who = unquote(request.headers.get("X-Admin-Ism") or "") or "admin"
        mon._audit_alert("dalil_paketi_yuklab_olindi", aid, who[:80], request.client.host if request.client else None,
                         None, {"manifest_sha256": (a.get("dalil_paketi") or {}).get("manifest_sha256")})
        return Response(evidence.zip_bytes(mon.evidence_dir, aid), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="dalil_{aid}.zip"'})

    @app.post("/api/monitoring/alerts/{aid}/dalil", tags=["kuzatuv"])
    def monitoring_alert_evidence_rebuild(aid: str, request: Request) -> dict:
        """Dalil paketini joriy hisobotdan qayta yaratish (ADMIN_TOKEN). Audit logga yoziladi."""
        who, _ = admin(request)
        mon = svc.get_monitor()
        p = mon.dir / "alerts" / f"{aid}.json" if re.fullmatch(r"[0-9a-f]{12}", aid) else None
        if p is None or not p.exists():
            raise HTTPException(404, "Bildirishnoma topilmadi")
        note = mon.ensure_evidence(json.loads(p.read_text(encoding="utf-8")), who=who)
        if not note or note.get("xato"):
            raise HTTPException(422, (note or {}).get("xato") or "Dalil paketi faqat video bildirishnoma uchun")
        return note

    @app.post("/api/monitoring/asl-postlar/tekshir", tags=["kuzatuv"])
    def monitoring_check_originals(request: Request, kun: int = Query(7, ge=1, le=60)) -> list[dict]:
        """Oxirgi `kun` kundagi bildirishnomalar postlari hali bormi (ADMIN_TOKEN). O'chirilgani kartada belgilanadi
        va audit logga yoziladi. Kuzatuvchi buni har 6 soatda o'zi qiladi."""
        who, _ = admin(request)
        return svc.get_monitor().check_originals(kun, who)

    @app.post("/api/monitoring/posts/qayta-tahlil", tags=["kuzatuv"])
    def monitoring_post_reanalyze(request: Request, platforma: str = Query(..., pattern="^(telegram|instagram)$"),
                                  kanal: str = Query(..., max_length=64), post_id: str = Query(..., max_length=64),
                                  sabab: str | None = Query(None, max_length=300)) -> dict:
        """Noaniq ro'yxatidagi postni joriy qoidalar bilan qayta tahlil qilish (hisobot versiyalanadi). Native
        integratsiya aniqlansa — "Yashirin reklama ehtimoli" bildirishnomasi. Audit logga yoziladi. ADMIN_TOKEN."""
        who, ip = admin(request)
        try:
            return svc.get_monitor().reanalyze_post(platforma, kanal, post_id, who=who, ip=ip, sabab=sabab)
        except ValueError as e:
            raise HTTPException(404 if "topilmadi" in str(e) else 422, str(e)) from e

    @app.post("/api/monitoring/alerts/{aid}/tolov", tags=["kuzatuv"])
    def monitoring_alert_payment(aid: str, req: PaymentDecision, request: Request) -> dict:
        """"Yashirin reklama ehtimoli": inspektor to'lov (reklama shartnomasi) faktini aniqladi. tasdiqlandi=true ->
        18-modda bo'yicha SARIQ topilma (jarima bilan), hisobotning yangi versiyasi; false -> bildirishnoma yopiladi.
        Audit logga yoziladi. ADMIN_TOKEN."""
        who, ip = admin(request)
        try:
            return svc.get_monitor().payment_decision(aid, req.tasdiqlandi, who=who, ip=ip, izoh=req.izoh)
        except ValueError as e:
            raise HTTPException(404 if "topilmadi" in str(e) else 422, str(e)) from e

    @app.get("/api/monitoring/status", tags=["kuzatuv"])
    def monitoring_status() -> dict:
        """Manba (telethon | web | demo), kanallar, oxirgi va keyingi tekshiruv, xatolar."""
        from .monitoring import IG_LIMITER

        mon = svc.get_monitor()
        mon._refresh_status()
        return {**mon.status, "instagram_api": IG_LIMITER.status()}

    @app.post("/api/monitoring/ig-cheklov/tiklash", tags=["kuzatuv"])
    def monitoring_ig_limit_reset(request: Request) -> dict:
        """Admin: Instagram API cheklovini (backoff) tiklash: keyingi tekshiruv darhol so'rov yuboradi. Meta haqiqatan
        cheklagan bo'lsa, birinchi javob yana backoff qo'yadi. Audit logga yoziladi. ADMIN_TOKEN."""
        who, ip = admin(request)
        from .monitoring import IG_LIMITER

        before = IG_LIMITER.reset()
        mon = svc.get_monitor()
        until = before.get("blocked_until") or 0
        mon._audit_alert_like("ig_cheklov_tiklandi", who, ip, {
            "keyingi_urinish": dt.datetime.fromtimestamp(until, dt.timezone.utc).isoformat(timespec="seconds")
            if until else None, "urinishlar": before.get("strikes"), "sabab": before.get("last_error")},
            {"cheklangan": False})
        return IG_LIMITER.status()

    @app.post("/api/monitoring/ig-token/tekshir", tags=["kuzatuv"])
    def monitoring_check_token(request: Request) -> dict:
        """Instagram tokenining muddati (Graph API /debug_token). Server ishga tushganda va har kuni o'zi ham
        tekshiradi. ADMIN_TOKEN."""
        admin(request)
        row = svc.get_monitor().check_token()
        if row is None:
            raise HTTPException(422, "Instagram API sozlanmagan (IG_ACCESS_TOKEN)")
        return row

    @app.post("/api/monitoring/poll", tags=["kuzatuv"])
    def monitoring_poll(request: Request,
                        limit: int | None = Query(None, ge=1, le=50, description="Har manbadan nechta so'nggi post"),
                        fon: bool = Query(False, description="true: fonda boshlanadi (202), jarayon GET /status da")):
        """Hozir tekshirish: yangi postlar, saralash, tahlil. Har post faqat bir marta tekshiriladi (seen.json).
        Dashboard tugmasi: ?limit=1&fon=true, har manbadan eng so'nggi bitta post. ADMIN_TOKEN."""
        from fastapi.responses import JSONResponse

        admin(request)

        mon = svc.get_monitor()
        if not fon:
            return mon.poll_once(limit)
        if not mon.start_poll(limit):
            raise HTTPException(409, "Tekshiruv allaqachon ketmoqda: tugashini kuting")
        return JSONResponse({"boshlandi": True, "har_manbadan": limit}, status_code=202)

    @app.get("/api/statistika/postlar", tags=["kuzatuv"])
    def post_stats() -> dict:
        """Tekshirilgan postlar: bugun (Toshkent vaqti) / 7 kun / jami, manba (kuzatuv, ommaviy, havola, qo'lda) va
        tasnif (reklama, noaniq, oddiy, tasnifsiz) bo'yicha. Faqat saqlangan yozuvlardan (app/stats.py)."""
        from .stats import summary

        return summary(svc.data_dir)

    @app.get("/api/monitoring/posts", tags=["kuzatuv"])
    def monitoring_posts(turi: str = Query("oddiy", pattern="^(oddiy|noaniq)$"),
                         limit: int = Query(200, ge=1, le=1000)) -> list[dict]:
        """Bildirishnomasiz postlar, yangisi birinchi: oddiy (tahlil qilinmagan, sababi bilan) yoki noaniq (tahlil
        qilingan, tijoriy dalil yo'q: bildirishnoma yaratilmagan)."""
        return svc.get_monitor().ordinary_posts(limit, turi)

    @app.post("/api/monitoring/posts/turi", tags=["kuzatuv"])
    def monitoring_post_type(req: PostTuri, request: Request) -> dict:
        """Inspektor: "Bu reklama" / "Bu oddiy post". tur_tuzatishlar.jsonl (baholash to'plami) va audit logga
        yoziladi. Oddiy post reklama deb belgilansa, saqlangan matni bilan fonda tahlil qilinadi."""
        who, ip = admin(request)
        try:
            return svc.get_monitor().set_post_type(req.platforma, req.kanal, req.post_id, req.turi, who, ip, req.izoh)
        except ValueError as e:
            raise HTTPException(404 if "topilmadi" in str(e) else 422, str(e)) from e

    @app.post("/api/monitoring/rejim", tags=["kuzatuv"])
    def monitoring_mode(req: MonitorMode, request: Request) -> dict:
        """Kuzatuv rejimi: "qolda" (standart: hech qanday fon tekshiruvi yo'q, faqat tugmalar) yoki "avtomatik"
        (har N daqiqada). Serverda saqlanadi (qayta ishga tushganda o'zgarmaydi), audit logga yoziladi. ADMIN_TOKEN."""
        who, ip = admin(request)
        try:
            return svc.get_monitor().set_mode(req.rejim, req.daqiqa, who=who, ip=ip)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/monitoring/poll/stop", tags=["kuzatuv"])
    def monitoring_poll_stop(request: Request) -> dict:
        """Ketayotgan tekshiruvni to'xtatish: hozir tahlil qilinayotgan post tugaydi, qolganlari keyingi tekshiruvda
        (shu aylanishdagi asl post tekshiruvi ham o'tkazib yuboriladi). Avtomatik rejim o'chmaydi. ADMIN_TOKEN."""
        admin(request)
        if not svc.get_monitor().stop_poll():
            raise HTTPException(409, "Hozir tekshiruv ketmayapti")
        return {"toxtatilmoqda": True}

    # ---------------------------------------------------------------- consumer complaints (app/complaints.py)
    from .complaints import CITIZEN_VIDEO_MAX_S, ComplaintError, summary_findings

    citizen_mark = {"manba": "fuqaro"}  # in the report's dalil: kept out of the inspector's history

    def citizen_llm() -> str:
        """Citizens' material: the LLM only for ambiguous cases, while the shared daily limit lasts."""
        return "noaniq" if svc.get_complaints().llm_allowed() else "none"

    def counted(report: dict) -> dict:
        svc.get_complaints().count_llm(int((report.get("llm") or {}).get("chaqiruvlar") or 0))
        return report

    def citizen_answer(draft: dict) -> dict:
        titles = {c.id: c.title for c in svc.engine.categories}
        return svc.get_complaints().citizen_view(draft, titles)

    def gate_call(fn, *args):
        try:
            return fn(*args)
        except ComplaintError as e:
            raise HTTPException(e.status, str(e)) from e

    def citizen(telegram_id: int, username: str | None) -> dict:
        return {"telegram_id": telegram_id, "username": (username or "").lstrip("@") or None}

    def media_ext(request: Request, types: dict[str, str], what: str) -> str:
        ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ctype not in types:
            raise HTTPException(415, f"{what} so'rov tanasida yuboriladi: Content-Type {', '.join(sorted(types))}")
        return types[ctype]

    async def body_of(request: Request, types: dict[str, str], max_size: int, what: str) -> tuple[bytes, str]:
        ext = media_ext(request, types, what)
        return await read_body(request, max_size, what), ext

    @app.post("/api/complaints/submit/text", tags=["shikoyat"])
    def complaint_text(req: ComplaintText, request: Request) -> dict:
        """Fuqaro materiali (reklama matni yoki ochiq Telegram post havolasi) darvozadan o'tadi: tahlil
        (`majburiy=true`: fuqaro uni reklama deb yuborgan), keyin darvoza bosqichlari (app/complaints.py).
        Javob faqat fuqaro uchun: holat, sabab,
        xabar. To'liq hisobot, modda va sanksiya berilmaydi."""
        admin(request)  # ADMIN_TOKEN (if set): only the bot may speak for a citizen
        text = (req.matn or "").strip()
        if bool(text) == bool(req.havola):
            raise HTTPException(422, "Reklama matnini yoki post havolasini yuboring (bittasini)")
        gate_call(svc.get_complaints().admit, req.telegram_id)  # per-citizen limits, before any analysis
        if req.havola:  # a video in the post: one citizen video at a time (link_video)
            report = analyze_link(req.havola, True, citizen_mark, llm=citizen_llm(), akkaunt=req.akkaunt, citizen=True)
        else:
            report = svc.analyze_text(text, majburiy=True, dalil_extra=citizen_mark, llm=citizen_llm())
        draft = svc.get_complaints().submit(counted(report), citizen(req.telegram_id, req.username),
                                            {"matn": req.dalil_matn} if req.dalil_matn else None)
        return citizen_answer(draft)

    @app.post("/api/complaints/submit/image", tags=["shikoyat"])
    async def complaint_image(request: Request, telegram_id: int = Query(...),
                              username: str | None = Query(None, max_length=64),
                              izoh_matn: str = Query("", max_length=MAX_TEXT,
                                                     description="Reklamaning o'z matni (forward qilingan post izohi)"),
                              dalil_matn: str | None = Query(None, max_length=2000,
                                                             description="Fuqaroning dalili: qayerda ko'rdi va hokazo")
                              ) -> dict:
        """Reklama rasmi yoki skrinshoti so'rov tanasida. Rasm ochilmasa yoki OCR matn bermasa: "o'qilmadi"."""
        from starlette.concurrency import run_in_threadpool

        admin(request)
        ext = media_ext(request, IMAGE_TYPES, "Rasm")
        gate_call(svc.get_complaints().admit, telegram_id)  # limits first: nothing is read or stored before
        data = await read_body(request, MAX_UPLOAD, "Rasm")
        try:
            report = counted(await run_in_threadpool(svc.analyze_image, data, ext, izoh_matn=izoh_matn,
                                                     majburiy=True, dalil_extra=citizen_mark, llm=citizen_llm()))
        except (OSError, ValueError):  # not an image after all (PIL cannot open it): the material was not read
            report = {"kirish_turi": "rasm"}
        draft = svc.get_complaints().submit(report, citizen(telegram_id, username),
                                            {"matn": dalil_matn} if dalil_matn else None)
        return citizen_answer(draft)

    @app.post("/api/complaints/submit/video", tags=["shikoyat"])
    async def complaint_video(request: Request, telegram_id: int = Query(...),
                              username: str | None = Query(None, max_length=64),
                              izoh_matn: str = Query("", max_length=MAX_TEXT),
                              dalil_matn: str | None = Query(None, max_length=2000)) -> dict:
        """Reklama videosi so'rov tanasida: 60 soniyagacha, bir vaqtda bitta fuqaro videosi (keyingisi kutmaydi,
        "keyinroq yuboring" deyiladi). Nutq ham, kadrdagi yozuv ham matn bermasa: "o'qilmadi"."""
        from starlette.concurrency import run_in_threadpool

        from .video import VideoError
        from .video_ads import probe

        admin(request)
        ext = media_ext(request, VIDEO_TYPES, "Video")
        if not svc.citizen_video_lock.acquire(blocking=False):
            raise HTTPException(429, "Hozir boshqa video tekshirilmoqda. 2-3 daqiqadan keyin qayta yuboring.")
        try:
            gate_call(svc.get_complaints().admit, telegram_id)  # before the video is read or stored (docs/17, X5)
            data = await read_body(request, MAX_VIDEO, "Video")
            path, _ = svc.save_upload(data, ext)
            try:
                seconds = float((await run_in_threadpool(probe, path))["davomiylik_s"])
            except VideoError as e:
                raise HTTPException(422, str(e)) from e
            if seconds > CITIZEN_VIDEO_MAX_S + 0.5:
                raise HTTPException(422, f"Video {seconds:.0f} soniya: {CITIZEN_VIDEO_MAX_S:.0f} soniyagacha video "
                                         f"yuboring (reklama qismini qirqib oling).")
            try:
                report = counted(await run_in_threadpool(svc.analyze_video, data, ext, izoh_matn=izoh_matn,
                                                         majburiy=True, dalil_extra=citizen_mark,
                                                         llm=citizen_llm()))
            except VideoError as e:
                raise HTTPException(422, str(e)) from e
        finally:
            svc.citizen_video_lock.release()
        draft = svc.get_complaints().submit(report, citizen(telegram_id, username),
                                            {"matn": dalil_matn} if dalil_matn else None)
        return citizen_answer(draft)

    @app.post("/api/complaints/drafts/{did}/evidence", tags=["shikoyat"])
    def complaint_evidence(did: str, req: ComplaintEvidence, request: Request) -> dict:
        """SARIQ murojaatga fuqaroning dalili (qayerda ko'rdi, eski narx). Keyin darvozaning 4 va 5-bosqichlari."""
        admin(request)
        return citizen_answer(gate_call(svc.get_complaints().add_evidence, did, req.telegram_id, {"matn": req.matn}))

    @app.post("/api/complaints/drafts/{did}/evidence/image", tags=["shikoyat"])
    async def complaint_evidence_image(did: str, request: Request, telegram_id: int = Query(...)) -> dict:
        """Dalil skrinshoti (eski narx yoki chek) so'rov tanasida."""
        admin(request)
        gate_call(svc.get_complaints().owned, did, telegram_id)  # before the file is stored
        data, ext = await body_of(request, IMAGE_TYPES, MAX_UPLOAD, "Rasm")
        path, digest = svc.save_upload(data, ext)
        draft = gate_call(svc.get_complaints().add_evidence, did, telegram_id,
                          {"rasm": {"sha256": digest, "fayl": path.name}})
        return citizen_answer(draft)

    @app.post("/api/complaints/drafts/{did}/consent", tags=["shikoyat"])
    def complaint_consent(did: str, req: ComplaintConsent, request: Request) -> dict:
        """Fuqaroning roziligi: shikoyat uning nomidan xodimga yuborilsinmi (Ha/Yo'q)."""
        admin(request)
        draft, _ = gate_call(svc.get_complaints().consent, did, req.telegram_id, req.rozi)
        return citizen_answer(draft)

    @app.get("/api/complaints", tags=["shikoyat"])
    def complaints_queue(holat: str | None = Query(None, pattern="^(yangi|tasdiqlangan|rad_etilgan)$"),
                         daraja: str | None = Query(None, pattern="^(QIZIL|SARIQ)$"),
                         limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)) -> dict:
        """Xodim navbati: QIZIL birinchi, keyin ko'p fuqaro shikoyat qilgani, keyin yangisi."""
        return svc.get_complaints().queue(holat=holat, daraja=daraja, limit=limit, offset=offset)

    @app.get("/api/complaints/stats", tags=["shikoyat"])
    def complaints_stats() -> dict:
        """Kelgan, darvozada to'xtagan (sabab bo'yicha), xodimga yetgan, tasdiqlangan, rad etilgan."""
        return svc.get_complaints().stats()

    @app.get("/api/complaints/outbox", tags=["shikoyat"])
    def complaints_outbox(request: Request, limit: int = Query(50, ge=1, le=200)) -> dict:
        """Telegram bot uchun yuborilmagan xabarlar: yangi shikoyat (inspektorlarga), qaror (fuqaroga)."""
        admin(request)
        return {"xabarlar": svc.get_complaints().pending(limit)}

    @app.post("/api/complaints/outbox/{mid}/ack", tags=["shikoyat"])
    def complaints_outbox_ack(mid: str, request: Request) -> dict:
        admin(request)
        if not svc.get_complaints().ack(mid):
            raise HTTPException(404, "Xabar topilmadi")
        return {"id": mid, "yuborildi": True}

    @app.get("/api/complaints/{cid}", tags=["shikoyat"])
    def complaint_get(cid: str, request: Request) -> dict:
        """Bitta shikoyat: rozilik bergan fuqarolar (Telegram ID, username: shaxsiy ma'lumot, ADMIN_TOKEN), dalillar,
        hisobot ID'si va topilmalar nomi."""
        admin(request)
        c = svc.get_complaints().get(cid)
        if c is None:
            raise HTTPException(404, "Shikoyat topilmadi")
        try:
            report = svc.load(c["hisobot"]) if c.get("hisobot") else None
        except HTTPException:
            report = None
        c["topilmalar"] = summary_findings(report)
        return c

    @app.post("/api/complaints/{cid}", tags=["shikoyat"])
    def complaint_decide(cid: str, req: ComplaintDecision, request: Request) -> dict:
        """Xodim qarori: tasdiqlash | rad_etish. Rozilik bergan fuqarolarga bot orqali holat xabari boradi."""
        who, _ = admin(request)
        return gate_call(svc.get_complaints().decide, cid, req.qaror, req.izoh, who)

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"], include_in_schema=False)
    def api_not_found(rest: str) -> None:
        raise HTTPException(404, f"Bunday API yo'li yo'q: /api/{rest}")

    # mounted last: every /api route above wins; the UI (web/dist) answers everything else, one address for the demo.
    # check_dir=False: the folder may appear later (npm run build), it is looked up on every request.
    app.mount("/", SpaStaticFiles(directory=web_dir, html=True, check_dir=False), name="web")

    return app


app = create_app()
