"""Live TV monitoring (leader decision, docs/18): the inspector does not upload videos, the system watches channels.

  * A channel = {id, nom, manba}. manba: an HLS/HTTP stream URL, a YouTube live link (stream URL via yt-dlp, if
    installed) or a local file under data/demo (played in a loop at real speed: "simulyatsiya", for the demo).
  * Per channel one ffmpeg process cuts the stream into 60 s pieces without re-encoding
    (`-f segment -strftime 1`, file name = local air time). When a newer piece appears, the older one is complete.
  * A complete piece goes through the existing video pipeline (frames + OCR + speech + rules) with
    manba_turi = tv_kunduz (07-22) | tv_kechqurun (22-23) | tv_tun (23-07), so the time rules of articles 37 and 39
    (knowledge/rules.yaml: R-TV-ENERGETIK, R-TV-PIVO) know the air time. LLM only for ambiguous cases.
  * QIZIL (or SARIQ in material judged an ad): the piece is kept as a clip (mp4, sha256, channel, air start/end,
    report id), a monitoring alert is opened (platforma "tv": the existing queue, confirm/reject) and the inspectors
    get a bot message. Anything else is deleted (the last few stay for context).
  * The inspector may delete a clip ("xotiradan tozalash"): the file goes, an audit line stays.
Storage: <data>/tv/{kanallar.json, kliplar.json, audit.jsonl, <kanal>/*.ts, kliplar/*.mp4}; nothing goes to git.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

log = logging.getLogger("tv")

SEGMENT_S = int(os.environ.get("TV_BOLAK_S", "60"))
MAX_PENDING = 3  # complete pieces waiting for analysis; older ones are dropped (and logged) when analysis lags
KEEP_GREEN = 5  # clean pieces kept for context
RECONNECT_S = 10
UZ = dt.timezone(dt.timedelta(hours=5))  # Uzbekistan: UTC+5, no daylight saving
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,40}$")
_CLIP = re.compile(r"^[0-9a-f]{12}$")
_SEG = re.compile(r"^(\d{8}_\d{6})\.ts$")
ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT / "data" / "demo"


def air_slot(t: dt.datetime) -> str:
    """Local air time -> the source type the time rules use (articles 37 and 39)."""
    h = t.hour
    if 7 <= h < 22:
        return "tv_kunduz"
    if h == 22:
        return "tv_kechqurun"
    return "tv_tun"


def segment_time(name: str) -> dt.datetime | None:
    m = _SEG.match(name)
    return dt.datetime.strptime(m.group(1), "%Y%m%d_%H%M%S").replace(tzinfo=UZ) if m else None


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        bad = path.with_name(f"{path.name}.buzuq.{int(time.time())}")
        try:
            path.rename(bad)  # kept aside, not silently replaced by an empty list
        except OSError:
            pass
        return default


def resolve_source(manba: str) -> tuple[list[str], str]:
    """-> (ffmpeg input arguments, kind). kind: oqim | youtube | simulyatsiya. ValueError if not allowed."""
    manba = (manba or "").strip()
    if re.match(r"^https?://", manba, re.I):
        if re.search(r"(?:youtube\.com|youtu\.be)/", manba, re.I):
            try:
                import yt_dlp  # noqa: F401 - Unlicense, docs/11 3-bo'lim
            except ImportError as e:
                raise ValueError("YouTube havolasi uchun yt-dlp o'rnatilmagan; HLS (m3u8) manzil bering") from e
            out = subprocess.run(["yt-dlp", "-g", "-f", "best[height<=720]/best", manba], capture_output=True,
                                 text=True, timeout=60)
            urls = [u for u in out.stdout.split() if u.startswith("http")]
            if out.returncode or not urls:
                raise ValueError(f"YouTube oqimi topilmadi: {out.stderr.strip()[-200:]}")
            return ["-i", urls[0]], "youtube"
        return ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5", "-i", manba], "oqim"
    p = Path(manba)
    if not p.is_absolute():
        p = ROOT / p
    p = p.resolve()
    if DEMO_DIR.resolve() not in p.parents or not p.is_file():
        raise ValueError("Lokal manba faqat data/demo ichidagi fayl bo'lishi mumkin (simulyatsiya)")
    return ["-re", "-stream_loop", "-1", "-i", str(p)], "simulyatsiya"


class TvMonitor:
    def __init__(self, svc, root: Path):
        self.svc = svc
        self.root = Path(root)
        (self.root / "kliplar").mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.channels: dict[str, dict] = {c["id"]: c for c in _read_json(self.root / "kanallar.json", [])}
        self.clips: dict[str, dict] = {c["id"]: c for c in _read_json(self.root / "kliplar.json", [])}
        self.state: dict[str, dict] = {}
        self._threads: dict[str, list[threading.Thread]] = {}
        self._procs: dict[str, subprocess.Popen] = {}
        self._stop: dict[str, threading.Event] = {}

    # -- storage --
    def _save(self) -> None:
        with self.lock:
            _write_json(self.root / "kanallar.json", list(self.channels.values()))
            _write_json(self.root / "kliplar.json", list(self.clips.values()))

    def _audit(self, **row) -> None:
        with self.lock, (self.root / "audit.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"vaqt": _now(), **row}, ensure_ascii=False) + "\n")

    # -- channels --
    def add(self, nom: str, manba: str, who: str = "admin") -> dict:
        nom = (nom or "").strip()[:80]
        cid = re.sub(r"[^a-z0-9]+", "-", nom.lower()).strip("-")[:40] or uuid.uuid4().hex[:8]
        if not _ID.match(cid):
            raise ValueError("Kanal nomi noto'g'ri")
        resolve_source(manba)  # validates before saving
        with self.lock:
            if cid in self.channels:
                raise ValueError(f"Kanal allaqachon bor: {cid}")
            ch = {"id": cid, "nom": nom, "manba": manba.strip(), "faol": True, "qoshilgan": _now(), "qoshgan": who}
            self.channels[cid] = ch
            self._save()
        self._audit(amal="kanal_qoshildi", kanal=cid, kim=who)
        self.start(cid)
        return self.row(cid)

    def remove(self, cid: str, who: str = "admin") -> bool:
        with self.lock:
            ch = self.channels.get(cid)
            if ch is None:
                return False
            ch["faol"] = False
            self._save()
        self.stop(cid)
        self._audit(amal="kanal_toxtatildi", kanal=cid, kim=who)
        return True

    def enable(self, cid: str, who: str = "admin") -> bool:
        """Turn a stopped channel back on (the demo starts it right before showing it)."""
        with self.lock:
            ch = self.channels.get(cid)
            if ch is None:
                return False
            ch["faol"] = True
            self._save()
        self._audit(amal="kanal_yoqildi", kanal=cid, kim=who)
        self.start(cid)
        return True

    def row(self, cid: str) -> dict:
        ch = self.channels[cid]
        st = self.state.get(cid, {})
        return {**ch, "ishlayapti": bool(self._procs.get(cid) and self._procs[cid].poll() is None),
                "turi": st.get("turi"), "oxirgi_bolak": st.get("oxirgi_bolak"), "tahlil_qilingan": st.get("tahlil", 0),
                "qoidabuzarlik": st.get("qoidabuzarlik", 0), "tashlab_ketilgan": st.get("tashlandi", 0),
                "navbatda": st.get("navbatda", 0), "xatolar": st.get("xatolar", [])[-5:],
                "bolak_s": SEGMENT_S}

    def channels_list(self) -> list[dict]:
        with self.lock:
            return [self.row(c) for c in self.channels]

    def resume(self) -> None:
        for cid, ch in list(self.channels.items()):
            if ch.get("faol"):
                self.start(cid)

    # -- workers --
    def start(self, cid: str) -> None:
        with self.lock:
            if any(t.is_alive() for t in self._threads.get(cid, [])):
                return
            stop = threading.Event()
            self._stop[cid] = stop
            self.state.setdefault(cid, {"tahlil": 0, "qoidabuzarlik": 0, "tashlandi": 0, "xatolar": []})
            ts = [threading.Thread(target=self._record_loop, args=(cid, stop), name=f"tv-yoz-{cid}", daemon=True),
                  threading.Thread(target=self._analyze_loop, args=(cid, stop), name=f"tv-tahlil-{cid}", daemon=True)]
            self._threads[cid] = ts
        for t in ts:
            t.start()

    def stop(self, cid: str) -> None:
        ev = self._stop.get(cid)
        if ev:
            ev.set()
        p = self._procs.get(cid)
        if p and p.poll() is None:
            p.terminate()

    def stop_all(self) -> None:
        for cid in list(self._stop):
            self.stop(cid)

    def _error(self, cid: str, msg: str) -> None:
        log.warning("tv %s: %s", cid, msg)
        errs = self.state.setdefault(cid, {}).setdefault("xatolar", [])
        errs.append({"vaqt": _now(), "xato": msg[:300]})
        del errs[:-20]

    def _seg_dir(self, cid: str) -> Path:
        d = self.root / cid
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _record_loop(self, cid: str, stop: threading.Event) -> None:
        while not stop.is_set():
            ch = self.channels.get(cid)
            if not ch or not ch.get("faol"):
                return
            try:
                inp, kind = resolve_source(ch["manba"])
                self.state[cid]["turi"] = kind
                out = str(self._seg_dir(cid) / "%Y%m%d_%H%M%S.ts")
                cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", *inp,
                       "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-f", "segment",
                       "-segment_time", str(SEGMENT_S), "-reset_timestamps", "1", "-strftime", "1", out]
                _kill_stale(self._seg_dir(cid))  # an ffmpeg left by a server that was killed (it keeps the file busy)
                for old in self._seg_dir(cid).glob("*.ts"):  # pieces it wrote nobody will analyze
                    old.unlink(missing_ok=True)
                p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
                self._procs[cid] = p
                (self._seg_dir(cid) / "ffmpeg.pid").write_text(str(p.pid), encoding="ascii")
                while p.poll() is None and not stop.is_set():
                    time.sleep(1)
                if stop.is_set():
                    if p.poll() is None:
                        p.terminate()
                    return
                err = (p.stderr.read() if p.stderr else "").strip()
                self._error(cid, f"ffmpeg to'xtadi (kod {p.returncode}): {err[-200:]}")
            except Exception as e:  # noqa: BLE001 - reconnect after a pause
                self._error(cid, f"{type(e).__name__}: {e}")
            stop.wait(RECONNECT_S)

    def _analyze_loop(self, cid: str, stop: threading.Event) -> None:
        d = self._seg_dir(cid)
        done: set[str] = set()
        green: list[Path] = []
        while not stop.is_set():
            segs = sorted(p for p in d.glob("*.ts") if _SEG.match(p.name))
            recording = bool(self._procs.get(cid) and self._procs[cid].poll() is None)
            ready = [p for p in (segs[:-1] if recording else segs) if p.name not in done]
            if len(ready) > MAX_PENDING:  # analysis lags: drop the oldest, keep the newest
                for p in ready[:-MAX_PENDING]:
                    done.add(p.name)
                    p.unlink(missing_ok=True)
                    self.state[cid]["tashlandi"] = self.state[cid].get("tashlandi", 0) + 1
                self._error(cid, f"tahlil kechikdi: {len(ready) - MAX_PENDING} ta bo'lak tashlab ketildi")
                ready = ready[-MAX_PENDING:]
            self.state[cid]["navbatda"] = len(ready)
            if not ready:
                stop.wait(2)
                continue
            seg = ready[0]
            done.add(seg.name)
            try:
                kept = self.process_segment(cid, seg)
            except Exception as e:  # noqa: BLE001 - one bad piece must not stop the channel
                self._error(cid, f"{seg.name}: {type(e).__name__}: {e}")
                kept = False
            if not kept and seg.exists():
                green.append(seg)
                while len(green) > KEEP_GREEN:
                    green.pop(0).unlink(missing_ok=True)

    # -- one piece --
    def process_segment(self, cid: str, seg: Path) -> bool:
        """Analyze one complete piece. -> True if it was kept as a clip (a violation)."""
        ch = self.channels.get(cid) or {"id": cid, "nom": cid}
        start = segment_time(seg.name) or dt.datetime.now(UZ)
        if seg.stat().st_size < 10_000:
            return False
        mp4 = _remux_mp4(seg)  # browsers do not play MPEG-TS: the report's video (the player) and the clip are mp4
        data = mp4.read_bytes() if mp4 else seg.read_bytes()
        dur = _duration(mp4 or seg) or SEGMENT_S
        end = start + dt.timedelta(seconds=dur)
        slot = air_slot(start)
        efir = {"kanal": ch["id"], "kanal_nomi": ch.get("nom"), "boshlanish": start.isoformat(timespec="seconds"),
                "tugash": end.isoformat(timespec="seconds"), "vaqt_oraligi": slot,
                "manba_turi": self.state.get(cid, {}).get("turi")}
        rep = self.svc.analyze_video(data, ".mp4" if mp4 else ".ts", kanal=ch.get("nom") or cid, manba_turi=slot,
                                     sana=start.date().isoformat(), majburiy=False, fayl_nomi=seg.name,
                                     dalil_extra={"tv": efir, "demo": efir["manba_turi"] == "simulyatsiya"},
                                     llm="noaniq", ident=False)
        st = self.state[cid]
        st["tahlil"] = st.get("tahlil", 0) + 1
        st["oxirgi_bolak"] = {"fayl": seg.name, "boshlanish": efir["boshlanish"], "daraja": rep.get("daraja"),
                              "hisobot_id": rep.get("id")}
        level = rep.get("daraja")
        if not (level == "QIZIL" or (level == "SARIQ" and rep.get("reklama_ehtimoli") == "reklama")):
            if mp4:
                mp4.unlink(missing_ok=True)
            return False
        clip = self._keep_clip(cid, seg, rep, efir, mp4)
        st["qoidabuzarlik"] = st.get("qoidabuzarlik", 0) + 1
        self._notify(ch, rep, efir, clip)
        return True

    def _keep_clip(self, cid: str, seg: Path, rep: dict, efir: dict, remuxed: Path | None = None) -> dict:
        clip_id = uuid.uuid4().hex[:12]
        mp4 = self.root / "kliplar" / f"{clip_id}.mp4"
        if remuxed and remuxed.exists():
            shutil.move(str(remuxed), mp4)
            seg.unlink(missing_ok=True)
        else:  # remux failed: keep the transport stream itself
            mp4 = mp4.with_suffix(".ts")
            shutil.move(str(seg), mp4)
        tops = [f for f in rep.get("topilmalar", []) if f.get("daraja") == rep.get("daraja")] or rep.get("topilmalar", [])
        clip = {"id": clip_id, "kanal": cid, "fayl": mp4.name, "sha256": hashlib.sha256(mp4.read_bytes()).hexdigest(),
                "efir": efir, "daraja": rep.get("daraja"), "hisobot_id": rep.get("id"),
                "qoidalar": sorted({f.get("qoida_id") for f in tops if f.get("qoida_id")}),
                "moddalar": sorted({m for f in tops for m in f.get("moddalar", [])}),
                "sarlavha": tops[0].get("nomi") if tops else None, "yaratilgan": _now(), "ochirildi": None}
        with self.lock:
            self.clips[clip_id] = clip
            self._save()
        try:  # the existing queue: dashboard "Kuzatuv" and confirm / reject
            mon = self.svc.get_monitor()
            post = {"platforma": "tv", "kanal": cid, "id": clip_id, "sana": efir["boshlanish"],
                    "material_turi": "efir", "havola": f"/api/tv/clips/{clip_id}",
                    "demo": efir.get("manba_turi") == "simulyatsiya"}
            aid = mon._alert(post, rep, [f"TV efiri {efir['boshlanish'][11:16]}–{efir['tugash'][11:16]}"])
            clip["bildirishnoma"] = aid
            ap = mon.dir / "alerts" / f"{aid}.json"  # the card shows the air time ("Efir 14:05")
            a = json.loads(ap.read_text(encoding="utf-8"))
            a["material"]["efir"] = efir["boshlanish"][11:16]
            a["material"]["tv_klip"] = f"/api/tv/clips/{clip_id}"
            mon._save(f"alerts/{aid}.json", a)
            with self.lock:
                self._save()
        except Exception as e:  # noqa: BLE001 - the clip and the report stay even if the queue fails
            self._error(cid, f"bildirishnoma ochilmadi: {type(e).__name__}: {e}")
        self._audit(amal="klip_saqlandi", kanal=cid, klip=clip_id, hisobot=rep.get("id"), daraja=rep.get("daraja"))
        return clip

    def _notify(self, ch: dict, rep: dict, efir: dict, clip: dict) -> None:
        """A bot message to every inspector (the complaints outbox the bot already reads)."""
        try:
            desk = self.svc.get_complaints()
            sign = {"QIZIL": "🔴 QIZIL", "SARIQ": "🟡 SARIQ"}.get(rep.get("daraja"), rep.get("daraja"))
            mod = ", ".join(f"{m}-modda" for m in clip.get("moddalar", [])) or "-"
            text = "\n".join([f"📺 TV efiri: {ch.get('nom') or ch['id']}",
                              f"{efir['boshlanish'][:10]} {efir['boshlanish'][11:19]}–{efir['tugash'][11:19]}",
                              f"{sign} · {clip.get('sarlavha') or 'Qoidabuzarlik ehtimoli'}", f"Modda: {mod}",
                              "Klip kesildi, dashboard: Kuzatuv → bildirishnomalar"
                              + (" (simulyatsiya)" if efir.get("manba_turi") == "simulyatsiya" else "")])
            with desk.lock:
                desk._message("inspektor", None, text, {"id": "", "hisobot": rep.get("id")}, "tv")
                desk._save("xabarlar")
        except Exception as e:  # noqa: BLE001
            self._error(ch["id"], f"bot xabari yuborilmadi: {type(e).__name__}: {e}")

    # -- clips --
    def clips_list(self, kanal: str | None = None, limit: int = 100) -> list[dict]:
        with self.lock:
            rows = [c for c in self.clips.values() if not kanal or c["kanal"] == kanal]
        return sorted(rows, key=lambda c: c["yaratilgan"], reverse=True)[:limit]

    def clip_path(self, clip_id: str) -> Path | None:
        c = self.clips.get(clip_id) if _CLIP.match(clip_id or "") else None
        if not c or c.get("ochirildi"):
            return None
        p = self.root / "kliplar" / Path(c["fayl"]).name
        return p if p.exists() else None

    def delete_clip(self, clip_id: str, who: str = "admin") -> bool:
        with self.lock:
            c = self.clips.get(clip_id) if _CLIP.match(clip_id or "") else None
            if not c or c.get("ochirildi"):
                return False
            (self.root / "kliplar" / Path(c["fayl"]).name).unlink(missing_ok=True)
            c["ochirildi"] = {"vaqt": _now(), "kim": who}
            self._save()
        self._audit(amal="klip_ochirildi", klip=clip_id, kim=who)
        return True


def _kill_stale(folder: Path) -> None:
    """The ffmpeg of a previous server run (pid file) is stopped if it is still alive and still an ffmpeg."""
    pid_file = folder / "ffmpeg.pid"
    try:
        pid = int(pid_file.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return
    try:
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                                 text=True, timeout=10).stdout.lower()
            if "ffmpeg" in out:
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=10)
        else:
            cmdline = Path(f"/proc/{pid}/cmdline")
            if cmdline.exists() and b"ffmpeg" in cmdline.read_bytes():
                os.kill(pid, 9)
    except (OSError, subprocess.SubprocessError):
        pass
    pid_file.unlink(missing_ok=True)


def _remux_mp4(seg: Path) -> Path | None:
    """MPEG-TS piece -> mp4 next to it (no re-encoding, +faststart for the browser player). None if ffmpeg fails."""
    out = seg.with_suffix(".mp4")
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(seg),
                            "-c", "copy", "-movflags", "+faststart", str(out)], capture_output=True, text=True,
                           timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return out if r.returncode == 0 and out.exists() and out.stat().st_size > 0 else None


def _duration(p: Path) -> float | None:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                             capture_output=True, text=True, timeout=30)
        return float(out.stdout.strip())
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def admin_check(request) -> tuple[str, str | None]:
    """The same ADMIN_TOKEN rule as app/api.py admin(): with a token set, changes need it."""
    import hmac
    from urllib.parse import unquote

    from fastapi import HTTPException

    want = os.environ.get("ADMIN_TOKEN", "")
    if want:
        auth = request.headers.get("authorization", "")
        got = auth[7:].strip() if auth.lower().startswith("bearer ") else request.headers.get("x-admin-token", "")
        if not got or not hmac.compare_digest(got.encode(), want.encode()):
            raise HTTPException(401, "Admin kaliti noto'g'ri yoki berilmagan")
    who = unquote(request.headers.get("x-admin-ism") or "").strip() or "admin"
    return who[:100], request.client.host if request.client else None


def get_tv(svc) -> TvMonitor:
    tv = getattr(svc, "_tv", None)
    if tv is None:
        tv = TvMonitor(svc, Path(svc.data_dir) / "tv")
        svc._tv = tv
    return tv


def attach(app, resume: bool = True) -> TvMonitor:
    """Adds /api/tv/* to an app made by app.api.create_app (before its /api/* "not found" route) and resumes the
    active channels. scripts/serve.py calls it; TV_KUZATUV=0 disables the resume."""
    svc = app.state.svc
    router = build_router(svc, admin_check)
    routes = app.router.routes
    idx = next((i for i, r in enumerate(routes) if getattr(r, "path", "") == "/api/{rest:path}"), len(routes))
    routes[idx:idx] = router.routes
    tv = get_tv(svc)
    if resume and os.environ.get("TV_KUZATUV", "1") != "0":
        tv.resume()
    return tv


from fastapi import Request  # noqa: E402 - module level: FastAPI resolves the string annotations
from pydantic import BaseModel, Field  # noqa: E402


class ChannelAdd(BaseModel):
    nom: str = Field(min_length=2, max_length=80)
    manba: str = Field(min_length=3, max_length=1000)


def build_router(svc, admin):
    """FastAPI routes /api/tv/* (admin: the ADMIN_TOKEN check)."""
    from fastapi import APIRouter, HTTPException, Request
    from fastapi.responses import FileResponse

    router = APIRouter(prefix="/api/tv", tags=["tv"])

    def tv() -> TvMonitor:
        return get_tv(svc)

    @router.get("/channels")
    def tv_channels() -> dict:
        """Kuzatilayotgan telekanallar: holat, oxirgi bo'lak, tahlil va qoidabuzarlik soni, xatolar."""
        return {"kanallar": tv().channels_list(), "bolak_s": SEGMENT_S}

    @router.post("/channels", status_code=201)
    def tv_channel_add(req: ChannelAdd, request: Request) -> dict:
        """Kanal qo'shish (ADMIN_TOKEN): manba = HLS/HTTP oqim, YouTube jonli havola yoki data/demo ichidagi fayl."""
        who, _ = admin(request)
        try:
            return tv().add(req.nom, req.manba, who)
        except ValueError as e:
            raise HTTPException(409 if "allaqachon" in str(e) else 422, str(e)) from e

    @router.delete("/channels/{cid}")
    def tv_channel_stop(cid: str, request: Request) -> dict:
        who, _ = admin(request)
        if not tv().remove(cid, who):
            raise HTTPException(404, "Kanal topilmadi")
        return {"ok": True}

    @router.post("/channels/{cid}/start")
    def tv_channel_start(cid: str, request: Request) -> dict:
        """To'xtatilgan kanalni qayta yoqish (ADMIN_TOKEN)."""
        who, _ = admin(request)
        if not tv().enable(cid, who):
            raise HTTPException(404, "Kanal topilmadi")
        return tv().row(cid)

    @router.get("/clips")
    def tv_clips(kanal: str | None = None, limit: int = 100) -> dict:
        return {"kliplar": tv().clips_list(kanal, max(1, min(limit, 500)))}

    @router.get("/clips/{clip_id}")
    def tv_clip(clip_id: str):
        p = tv().clip_path(clip_id)
        if p is None:
            raise HTTPException(404, "Klip topilmadi yoki o'chirilgan")
        return FileResponse(p, media_type="video/mp4" if p.suffix == ".mp4" else "video/mp2t", filename=p.name)

    @router.delete("/clips/{clip_id}")
    def tv_clip_delete(clip_id: str, request: Request) -> dict:
        """Klipni xotiradan tozalash (ADMIN_TOKEN): fayl o'chadi, audit yozuvi va hisobot qoladi."""
        who, _ = admin(request)
        if not tv().delete_clip(clip_id, who):
            raise HTTPException(404, "Klip topilmadi")
        return {"ok": True}

    return router
