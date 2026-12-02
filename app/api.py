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
                                     qaror (korilmagan|tasdiqlangan|rad_etilgan), limit, offset
    GET  /api/reports/{id}           the report again
    GET  /api/reports/{id}/html      printable report;  /pdf: the same as PDF (headless Edge or Chrome)
    GET  /api/reports/{id}/rasm      uploaded image; ?belgilangan=1 with finding boxes (red QIZIL, yellow SARIQ)
    GET  /api/reports/{id}/kadr/{i}  a video frame (evidence); ?belgilangan=1 with the boxes of its findings
    POST /api/reports/{id}/review    JSON {topilma: "T1", qaror: tasdiqlash|rad_etish, izoh?}
    GET  /api/benchmark              4-mode benchmark table (docs/14 `Benchmark`): the final measurement
                                     models/eval_toplamlar*.json, total and per set
    GET  /api/health, /api/meta      status; rules, categories, channel types (for UI filters)
    GET  /                           the built web UI (web/dist, Lochinbek) if it exists: one command, one address
                                     for the demo (docs/11 request 5). Without web/dist the server is API only.

Inspector material is checked with force=True (leader): a "not an ad" estimate is only a note.
The channel scanner keeps the filter. Request field names are Uzbek; English aliases from docs/04 also work
(text, source_url, channel, source_type, url, finding_id, verdict, comment).

Run (uploads and downloaded pages are untrusted data, so isolated mode; the launcher adds the project root):
    .venv\\Scripts\\python -I scripts\\serve.py          ->  http://127.0.0.1:8000/docs
Environment: AI17_CORS_ORIGINS (comma separated), LLM_MODE (none|local|claude), LLM_MODEL, AI17_MODEL
(classifier .joblib, "" = off), AI17_DATA (runtime data: reports, uploads, reviews), AI17_KESH (cached posts),
AI17_WEB_DIST (built UI folder, default web/dist).
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import html
import json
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
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
VIDEO_TYPES = {"video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm"}
MAX_VIDEO = 100 * 1024 * 1024
_ID_RE = re.compile(r"^[0-9a-f]{12}$")
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome",
]


def _now() -> str:
    # milliseconds: the history is ordered by creation time, reports can come in the same second
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


class UrlRequest(BaseModel):
    havola: str = Field(..., min_length=8, max_length=500, validation_alias=AliasChoices("havola", "url"),
                        description="Ochiq Telegram post havolasi: https://t.me/<kanal>/<id>")
    majburiy: bool = True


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
        self.llm_mode = llm_mode if llm_mode in MODES else "none"
        self.llm_model = llm_model or None  # None: the mode's standard model (app/llm.py, LLM_MODEL)
        self._resolver = None
        self._llm_error: str | None = None
        self._image_reader = None  # Claude reads hard camera photos (LLM_MODE=claude only)
        self._reader_error: str | None = None
        self._ocr = None
        self.ocr_lock = threading.Lock()
        self.store_lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="kanal")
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
        if self.llm_mode == "none" or self._llm_error is not None:
            return None
        if self._resolver is None:
            try:
                from .llm import make_resolver

                self._resolver = make_resolver(self.llm_mode, self.llm_model)
            except Exception as e:  # noqa: BLE001 - no key / no Ollama: rules only
                self._llm_error = str(e)
                return None
        return self._resolver

    @property
    def image_reader(self):
        if self._image_reader is not None:
            return self._image_reader
        if self.llm_mode != "claude" or self._reader_error is not None:
            return None  # LLM-less and local modes: no change (leader)
        try:
            from .llm import make_image_reader

            self._image_reader = make_image_reader(self.llm_model)
        except Exception as e:  # noqa: BLE001 - no key: OCR only
            self._reader_error = str(e)
            return None
        return self._image_reader

    @property
    def ocr(self):
        if self._ocr is None:
            from .ocr import get_ocr

            self._ocr = get_ocr()
        return self._ocr

    def mode_info(self) -> dict:
        return {"llm": self.llm_mode if self.resolver is not None else "none",
                "llm_xato": self._llm_error,
                "model": Path(self.model_path).name if self.model is not None else None,
                "foto_oqish": "claude" if self.image_reader is not None else None}

    # storage -----------------------------------------------------------------------------------
    def _report_path(self, rid: str) -> Path:
        if not _ID_RE.match(rid or ""):
            raise HTTPException(404, "Hisobot topilmadi")
        return self.data_dir / "reports" / f"{rid}.json"

    def save(self, report: dict) -> None:
        with self.store_lock:
            self._report_path(report["id"]).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                                       encoding="utf-8")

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
               "kanal": r.get("kanal")}
        self._summaries[path.name] = (mtime, row)
        return row

    def history(self, *, daraja=None, kirish_turi=None, dan=None, gacha=None, qaror=None,
                limit=20, offset=0) -> dict:
        rows = []
        for path in (self.data_dir / "reports").glob("*.json"):
            row = self.summary(path)
            if row is None:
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
        rejim["chetga_chiqdi"] = bool((llm or {}).get("chaqiruvlar")) and self.llm_mode in ("claude", "claude_only") \
            or result.get("matn_manbasi") == "claude"
        report = {"id": uuid.uuid4().hex[:12], "kirish_turi": kirish_turi, "yaratilgan": _now(), "dalil": dalil,
                  "ogohlantirish": self.engine.disclaimer, "rejim": rejim}
        if llm:
            report["llm"] = llm
        report.update(result)
        report["korib_chiqish"] = []
        return report

    def _extra(self, text: str):
        m = self.model
        return m.predict_proba_dict(text) if m is not None else None

    def analyze_text(self, text: str, *, kanal=None, manba_turi=None, sana=None, havola=None, majburiy=True,
                     kirish_turi="matn", dalil_extra: dict | None = None) -> dict:
        res = self.engine.analyze(text, source_type=manba_turi, channel=kanal or havola,
                                  extra_categories=self._extra(text), force=majburiy, reference_date=sana,
                                  reference_source="post sanasi" if sana else None)
        stats = {}
        if self.resolver is not None:
            res, stats = self.resolver(text, res, {"source_type": manba_turi, "channel": res.channel})
        dalil = {"sha256": _sha256(text.encode("utf-8")), "havola": havola, "olingan_vaqt": _now()}
        dalil.update(dalil_extra or {})
        report = self.build_report(res.to_dict(), kirish_turi, dalil, stats)
        self.save(report)
        return report

    def analyze_image(self, data: bytes, ext: str, *, izoh_matn="", kanal=None, manba_turi=None, sana=None,
                      havola=None, majburiy=True, kirish_turi="rasm", dalil_extra: dict | None = None) -> dict:
        from .ocr import analyze_image

        path, digest = self.save_upload(data, ext)
        model = self.model
        with self.ocr_lock:
            a = analyze_image(path, source_type=manba_turi, channel=kanal or havola, caption=izoh_matn or "",
                              reference_date=sana, reference_source="post sanasi" if sana else None,
                              model=model, force=majburiy, ocr=self.ocr, engine=self.engine,
                              resolver=self.resolver, reader=self.image_reader)
        dalil = {"sha256": digest, "fayl": path.name, "havola": havola, "olingan_vaqt": _now()}
        dalil.update(dalil_extra or {})
        report = self.build_report(a.to_dict(), kirish_turi, dalil, a.llm)
        self.save(report)
        return report

    def frames_dir(self, digest: str) -> Path:
        return self.data_dir / "uploads" / f"{digest}_kadrlar"

    def analyze_video(self, data: bytes, ext: str, *, izoh_matn="", kanal=None, manba_turi=None, sana=None,
                      havola=None, majburiy=True) -> dict:
        import cv2

        from .video import analyze_video, read_frames

        path, digest = self.save_upload(data, ext)
        frames, info = read_frames(path)  # VideoError -> 422 in the endpoint
        fdir = self.frames_dir(digest)
        fdir.mkdir(exist_ok=True)
        for fr in frames:  # evidence: the frames the findings point to
            out = fdir / f"{fr.index}.jpg"
            if not out.exists():
                cv2.imwrite(str(out), fr.image, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        with self.ocr_lock:
            v = analyze_video(path, source_type=manba_turi, channel=kanal or havola, caption=izoh_matn or "",
                              reference_date=sana, reference_source="post sanasi" if sana else None,
                              model=self.model, force=majburiy, ocr=self.ocr, engine=self.engine,
                              resolver=self.resolver, frames=frames, info=info)
        dalil = {"sha256": digest, "fayl": path.name, "havola": havola, "olingan_vaqt": _now()}
        report = self.build_report(v.to_dict(), "video", dalil, v.llm)
        self.save(report)
        return report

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


def _highlight(text: str, findings: list[dict]) -> str:
    spans = sorted({(p["start"], p["end"], f["daraja"]) for f in findings for p in f.get("parchalar", [])
                    if 0 <= p["start"] < p["end"] <= len(text)})
    out, pos = [], 0
    for a, b, level in spans:
        if a < pos:
            continue
        out.append(html.escape(text[pos:a]))
        out.append(f'<mark class="{level.lower()}">{html.escape(text[a:b])}</mark>')
        pos = b
    out.append(html.escape(text[pos:]))
    return "".join(out).replace("\n", "<br>")


def render_html(report: dict, image_png: bytes | None = None,
                frames: list[tuple[int, float, bytes]] | None = None) -> str:
    def e(x: Any) -> str:
        return "" if x is None else html.escape(str(x))

    level = report.get("daraja", "YASHIL")
    s = report.get("sanksiya")
    sanction = ""
    if s:
        bhm = s["bhm"][0] if s["bhm"][0] == s["bhm"][1] else f"{s['bhm'][0]}–{s['bhm'][1]}"
        som = f"{s['som'][0] / 1e6:g}" if s["som"][0] == s["som"][1] else f"{s['som'][0] / 1e6:g}–{s['som'][1] / 1e6:g}"
        sanction = (f"<p><b>Taxminiy sanksiya (47-m.):</b> {bhm} BHM ≈ {som} mln so'm (inspektor tasdiqlaydi)"
                    + (f"<br><small>{e(s['izoh'])}</small>" if s.get("izoh") else "") + "</p>")
    rows = []
    for f in report.get("topilmalar", []):
        cites = "".join(f"<blockquote><b>{e(c['modda'])}-modda</b> ({e(c.get('modda_nomi', ''))}): {e(c['iqtibos'])}"
                        f"</blockquote>" for c in f.get("iqtiboslar", []))
        parts = " | ".join(f"«{e(p['matn'])}»" for p in f.get("parchalar", [])[:5])
        prec = "".join(f"<li>{e(p.get('holat', ''))}: {e(p.get('natija', ''))} ({e(p.get('manba', ''))})</li>"
                       for p in f.get("oxshash_qarorlar", [])[:2])
        rows.append(
            f'<div class="finding"><h3><span class="badge {f["daraja"].lower()}">{e(f["daraja"])}</span> '
            f'{e(f.get("id", ""))} · {e(f["qoida_id"])}: {e(f["nomi"])} '
            f'({", ".join(str(m) + "-m." for m in f["moddalar"])})</h3>'
            f'<p>{e(f["izoh"])}</p>' + (f"<p><b>Parcha:</b> {parts}</p>" if parts else "") + cites
            + (f'<p><b>Inspektor uchun savol:</b> {e(f["savol"])}</p>' if f.get("savol") else "")
            + (f'<p><b>Tavsiya:</b> {e(f["tavsiya"])}</p>' if f.get("tavsiya") else "")
            + (f"<p><b>O'xshash qo'mita qarorlari:</b></p><ul>{prec}</ul>" if prec else "") + "</div>")
    notes = "".join(f"<li><b>{e(n['nomi'])}:</b> {e(n['matn'])}</li>" for n in report.get("eslatmalar", []))
    reviews = "".join(f"<li>{e(r['topilma'])}: {e(r['qaror'])} {e(r.get('izoh') or '')} ({e(r['vaqt'])})</li>"
                      for r in report.get("korib_chiqish", []))
    d = report.get("dalil", {})
    evidence = " · ".join(e(x) for x in (f"sha256 {d.get('sha256')}" if d.get("sha256") else None,
                                         d.get("havola"), d.get("fayl"),
                                         f"olingan {d.get('olingan_vaqt')}" if d.get("olingan_vaqt") else None,
                                         f"post sanasi {d.get('post_sanasi')}" if d.get("post_sanasi") else None)
                          if x)
    img = ""
    if image_png:
        img = f'<img class="ad" src="data:image/png;base64,{base64.b64encode(image_png).decode()}" alt="reklama">'
    for idx, t, png in frames or []:  # video: the frames the findings point to
        img += (f'<figure><img class="ad" src="data:image/png;base64,{base64.b64encode(png).decode()}" '
                f'alt="kadr {idx}"><figcaption>Kadr {idx}, {t:.1f} s</figcaption></figure>')
    return f"""<!doctype html>
<html lang="uz"><head><meta charset="utf-8"><title>Reklama tekshiruvi {e(report.get('id', ''))}</title>
<style>
 body {{ font-family: "Segoe UI", Arial, sans-serif; margin: 24px; color: #1a1a1a; font-size: 13px; }}
 h1 {{ font-size: 20px; margin: 0 0 4px; }} h3 {{ font-size: 14px; margin: 6px 0; }}
 .level {{ padding: 8px 12px; color: #fff; font-weight: bold; border-radius: 4px; display: inline-block;
           background: {_LEVEL_COLOR.get(level, '#555')}; }}
 .badge {{ padding: 1px 6px; border-radius: 3px; color: #fff; font-size: 11px; }}
 .badge.qizil, mark.qizil {{ background: #c62828; color: #fff; }} .badge.sariq, mark.sariq {{ background: #f9a825; color: #000; }}
 .badge.yashil {{ background: #2e7d32; }}
 .ad {{ border: 1px solid #ccc; padding: 10px; background: #fafafa; white-space: normal; }}
 img.ad {{ max-width: 100%; max-height: 520px; display: block; margin: 8px 0; }}
 .finding {{ border-left: 4px solid #999; padding: 4px 10px; margin: 10px 0; page-break-inside: avoid; }}
 blockquote {{ margin: 6px 0; padding: 6px 10px; background: #f1f3f8; border-left: 3px solid #4a5d8c; }}
 small, .meta {{ color: #555; }} .disclaimer {{ margin-top: 18px; font-size: 11px; color: #555; }}
</style></head><body>
<h1>Reklama tekshiruvi hisoboti</h1>
<p class="meta">ID {e(report.get('id', ''))} · {e(report.get('yaratilgan', ''))} · kirish: {e(report.get('kirish_turi', ''))}
 · til: {e(report.get('til', ''))} · kategoriya: {e(report.get('kategoriya', ''))}
 · kanal: {e(report.get('kanal') or '—')} ({e(report.get('kanal_turi') or "turi noma'lum")})
 · sana: {e(report.get('sana') or '')} ({e(report.get('sana_manbasi') or '')})</p>
<p><span class="level">{e(_LEVEL_TEXT.get(level, level))}</span></p>
{sanction}
<h2>Reklama</h2>{img}<div class="ad">{_highlight(report.get('matn', ''), report.get('topilmalar', []))}</div>
<h2>Topilmalar ({len(report.get('topilmalar', []))})</h2>{''.join(rows) or "<p>Topilma yo'q.</p>"}
{f'<h2>Eslatmalar</h2><ul>{notes}</ul>' if notes else ''}
{f'<h2>Inspektor qarorlari</h2><ul>{reviews}</ul>' if reviews else ''}
<p class="meta">Dalil: {evidence}</p>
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


def html_to_pdf(html_text: str, timeout: float = 90.0) -> bytes:
    """Print HTML to PDF with a headless Chromium browser (Edge or Chrome), no extra Python package."""
    browser = find_browser()
    if browser is None:
        raise HTTPException(501, "PDF uchun Edge yoki Chrome topilmadi (AI17_BROWSER). HTML hisobotni brauzerda chop eting.")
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
        (llm_mode or os.environ.get("LLM_MODE") or "none").strip().lower(),
        llm_model,
    )
    app = FastAPI(title="Reklama nazorati API", version=VERSION,
                  description="\"Reklama to'g'risida\"gi Qonun (O'RQ-776) bo'yicha reklamani tekshirish. Javob formati: "
                              "models/namuna_natija.json. Bu yuridik xulosa emas, topilmalarni inspektor tasdiqlaydi.")
    origins = [o.strip() for o in os.environ.get("AI17_CORS_ORIGINS", DEFAULT_ORIGINS).split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False, allow_methods=["*"],
                       allow_headers=["*"])
    app.state.svc = svc
    bench_dir = Path(models_dir or os.environ.get("AI17_MODELS_DIR") or DEFAULT_MODELS_DIR)
    web_dir = Path(web_dist or os.environ.get("AI17_WEB_DIST") or DEFAULT_WEB_DIST)

    def has_web() -> bool:
        return (web_dir / "index.html").is_file()

    @app.get("/api/health", tags=["tizim"])
    def health() -> dict:
        return {"holat": "ok", "versiya": VERSION, "qoidalar": len(svc.engine.rules), "rejim": svc.mode_info(),
                "ocr": "yuklangan" if svc._ocr is not None else "birinchi rasmda yuklanadi",
                "pdf": find_browser() is not None, "web": has_web()}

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
        data = await request.body()
        if not data:
            raise HTTPException(422, "Rasm bo'sh")
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Rasm 15 MB dan katta")
        from starlette.concurrency import run_in_threadpool

        return await run_in_threadpool(svc.analyze_image, data, IMAGE_TYPES[ctype], izoh_matn=izoh_matn,
                                       kanal=kanal, manba_turi=manba_turi, sana=sana, havola=havola,
                                       majburiy=majburiy)

    @app.post("/api/analyze/video", tags=["tahlil"])
    async def analyze_video(request: Request,
                            izoh_matn: str = Query("", max_length=MAX_TEXT, description="Post matni (video ostidagi)"),
                            kanal: str | None = Query(None), manba_turi: str | None = Query(None),
                            sana: str | None = Query(None), havola: str | None = Query(None),
                            majburiy: bool = Query(True)) -> dict:
        """Video so'rov tanasida (multipart emas). Har ~2 s da yoki sahna o'zgarganda bitta kadr (ko'pi bilan 60),
        kadrlar OCR'dan o'tadi, takroriy matn birlashtiriladi, keyin qoidalar. Nutq (STT) hali yo'q."""
        from .video import VideoError

        ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ctype not in VIDEO_TYPES:
            raise HTTPException(415, "Video so'rov tanasida yuboriladi: Content-Type video/mp4, video/quicktime yoki video/webm")
        data = await request.body()
        if not data:
            raise HTTPException(422, "Video bo'sh")
        if len(data) > MAX_VIDEO:
            raise HTTPException(413, "Video 100 MB dan katta")
        from starlette.concurrency import run_in_threadpool

        try:
            return await run_in_threadpool(svc.analyze_video, data, VIDEO_TYPES[ctype], izoh_matn=izoh_matn,
                                           kanal=kanal, manba_turi=manba_turi, sana=sana, havola=havola,
                                           majburiy=majburiy)
        except VideoError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/analyze/url", tags=["tahlil"])
    def analyze_url(req: UrlRequest) -> dict:
        from . import telegram

        if telegram.parse_post_link(req.havola) is None:
            raise HTTPException(422, "Hozircha faqat ochiq Telegram post havolasi (https://t.me/<kanal>/<id>). "
                                     "Instagram va TikTok video bosqichida (yt-dlp) qo'shiladi.")
        post = telegram.fetch_post(req.havola)
        if post is None:
            raise HTTPException(502, "Post olinmadi: kanal ochiq emas, post o'chirilgan yoki internet yo'q")
        extra = {"post_sanasi": post.get("sana"), "korishlar": post.get("korishlar")}
        image = telegram.download_image(post["rasm_urllar"][0]) if post.get("rasm_urllar") else None
        sana = (post.get("sana") or "")[:10] or None
        if image:
            ext = ".png" if image[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"
            return svc.analyze_image(image, ext, izoh_matn=post.get("matn") or "", kanal=post.get("kanal"),
                                     sana=sana, havola=post.get("havola"), majburiy=req.majburiy,
                                     kirish_turi="havola", dalil_extra=extra)
        if not (post.get("matn") or "").strip():
            raise HTTPException(422, "Postda matn ham, rasm ham yo'q (video: keyingi bosqich)")
        return svc.analyze_text(post["matn"], kanal=post.get("kanal"), sana=sana, havola=post.get("havola"),
                                majburiy=req.majburiy, kirish_turi="havola", dalil_extra=extra)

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
                     limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict:
        """Tahlillar tarixi, eng yangisi birinchi. Qaror: korilmagan, tasdiqlangan (kamida bitta topilma
        tasdiqlangan), rad_etilgan (ko'rilgan topilmalarning hammasi rad etilgan)."""
        return svc.history(daraja=daraja, kirish_turi=kirish_turi, dan=dan, gacha=gacha, qaror=qaror,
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

    def _video_frames(report: dict, limit: int = 4) -> list[tuple[int, float, bytes]]:
        if report.get("kirish_turi") != "video":
            return []
        seen: dict[int, float] = {}
        for f in report.get("topilmalar", []):
            for k in f.get("kadrlar", [])[:1]:  # the first frame of each finding
                seen.setdefault(int(k["indeks"]), float(k["vaqt_s"]))
        out = []
        for idx in sorted(seen)[:limit]:
            r = report_frame(report["id"], idx, belgilangan=True)
            out.append((idx, seen[idx], r.body))
        return out

    @app.get("/api/reports/{rid}/html", tags=["hisobot"], response_class=HTMLResponse)
    def report_html(rid: str) -> HTMLResponse:
        report = svc.load(rid)
        return HTMLResponse(render_html(report, _annotated_png(report), _video_frames(report)))

    @app.get("/api/reports/{rid}/pdf", tags=["hisobot"])
    def report_pdf(rid: str) -> Response:
        report = svc.load(rid)
        pdf = html_to_pdf(render_html(report, _annotated_png(report), _video_frames(report)))
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="hisobot_{rid}.pdf"'})

    @app.post("/api/reports/{rid}/review", tags=["hisobot"])
    def review(rid: str, req: ReviewRequest) -> dict:
        verdict = {"tasdiqlash": "tasdiqlash", "confirm": "tasdiqlash", "rad_etish": "rad_etish",
                   "reject": "rad_etish"}.get(req.qaror.strip().lower())
        if verdict is None:
            raise HTTPException(422, "qaror: tasdiqlash | rad_etish (confirm | reject)")
        report = svc.load(rid)
        ids = {f.get("id") for f in report.get("topilmalar", [])} | {f["qoida_id"] for f in report.get("topilmalar", [])}
        if req.topilma not in ids:
            raise HTTPException(404, f"Topilma topilmadi: {req.topilma}")
        item = {"topilma": req.topilma, "qaror": verdict, "izoh": req.izoh, "vaqt": _now()}
        report.setdefault("korib_chiqish", []).append(item)
        svc.save(report)
        with svc.store_lock, (svc.data_dir / "reviews.jsonl").open("a", encoding="utf-8") as f:
            # inspector feedback becomes a dataset later (docs/04): report id, finding, verdict
            f.write(json.dumps({"hisobot": rid, **item}, ensure_ascii=False) + "\n")
        return {"hisobot": rid, "korib_chiqish": report["korib_chiqish"]}

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"], include_in_schema=False)
    def api_not_found(rest: str) -> None:
        raise HTTPException(404, f"Bunday API yo'li yo'q: /api/{rest}")

    # mounted last: every /api route above wins; the UI (web/dist) answers everything else, one address for the demo.
    # check_dir=False: the folder may appear later (npm run build), it is looked up on every request.
    app.mount("/", SpaStaticFiles(directory=web_dir, html=True, check_dir=False), name="web")

    return app


app = create_app()
