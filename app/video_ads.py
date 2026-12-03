"""Video ads: find the advertising segments first, then check each with the existing text analysis (mentor advice).

Pipeline (one path for a full ad roll and for a long video with an embedded ad):
  1. ffprobe: duration (more than 3 minutes -> VideoError, 422).
  2. ffmpeg (subprocess only, no Python bindings, the binary is not in the repo: LGPL): 16 kHz mono wav and key
     frames (scene > 0.3 or every 5 s, at most 12, long side 1024 px), each with its timestamp.
  3. Speech -> text: the source's language (uz | ru) or, for "aralash" and uploads, Whisper's language id (ru only
     if >= 0.8, else uz) -> rubaiSTT (uz) or faster-whisper (ru), segments with timestamps. A prepared
     transcript in data/demo/*.transcript.json (matched by sha256 or file name) is used instead of ASR.
  4. Claude, prompt A (LLM_MODE claude / claude_only): frames + timestamped transcript -> advertising segments,
     verbatim claims, ad marker. Checked in code: times inside the video, quotes in the transcript or in a
     frame's OCR text, ad marker. No key / error / invalid answer -> the whole video is one segment.
  5. Law: the rule engine links articles (knowledge/rules.yaml -> data/law JSON). An unmarked segment adds
     R-IDENT (18-m., "reklama boshqa axborotdan ajratilmagan") if it is in the base, else "modda bazada yo'q";
     not on the advertiser's own page (advertiser = account owner, or a shop/bank channel type).
  6. Each segment's transcript + on-screen text goes through the existing analysis (rules, our classifier and,
     in mode claude, the existing LLM prompt + citation guard), forced to the LLM for ad segments.
  7. Report: segments on a timeline; every finding has a time, the nearest frame and the citation.

Cache (by the video's sha256): probe, frames, transcript, prompt A answer and the final result.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .law import ROOT
from .video import VIDEO_NOTE, VideoError

PIPELINE_VERSION = "va3"  # the ad-segment search (prompt A) cache
RESULT_VERSION = "va7"  # the final result cache: va4 = claim check per finding + per-finding time ranges;
# va5 = frames OCR'd also flipped (mirror / selfie text), native-integration signals; va6 = R-SHAXS-ROZILIK not for the account owner;
# va7 = per-quote time intervals (oraliqlar_s)
LLM_MODES = ("claude", "claude_only", "local", "deepseek")
MAX_SECONDS = 180.0  # inspector videos (docs/17, X9); a citizen's video: 60 s (app/complaints.py)
MAX_FRAMES = 12
EVERY_S = 5.0
SCENE = 0.3
FRAME_SIDE = 1024
MERGE_RATIO = 88.0
QUOTE_RATIO = 85.0
DEMO_DIR = ROOT / "data" / "demo"
WHISPER_MODEL = os.environ.get("AI17_WHISPER", "small")
HIDDEN_AD_RULE = "R-IDENT"

Progress = Callable[[str], None]


def _noop(_: str) -> None:
    pass


# --------------------------------------------------------------------------------------------
# ffmpeg / ffprobe (subprocess)
# --------------------------------------------------------------------------------------------

def _bin(name: str) -> str:
    env = os.environ.get(f"AI17_{name.upper()}")
    for p in ([env] if env else []) + [shutil.which(name), f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}",
                                       f"/usr/bin/{name}"]:
        if p and Path(p).exists():
            return p
    raise VideoError(f"{name} topilmadi: serverda FFmpeg o'rnatilmagan")


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as e:
        raise VideoError("Video ishlov berish vaqti tugadi") from e


def mmss(t: float) -> str:
    t = max(0.0, float(t))
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


def parse_time(s: Any) -> float | None:
    """'mm:ss', 'h:mm:ss', 'ss' or a number -> seconds; None if unreadable."""
    if isinstance(s, (int, float)):
        return float(s)
    m = re.fullmatch(r"\s*(?:(\d+):)?(\d{1,3}):(\d{1,2}(?:\.\d+)?)\s*", str(s or ""))
    if m:
        return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    try:
        return float(str(s).strip())
    except ValueError:
        return None


def remux_webm(data: bytes) -> tuple[bytes, bool]:
    """A browser recording (MediaRecorder) is a WebM without the duration in its header: rewrap it with FFmpeg
    (-c copy: no re-encoding) so that the duration is written. -> (the fixed bytes, changed?). FFmpeg failing or the
    result still without a duration: the original bytes."""
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "in.webm", Path(d) / "out.webm"
        src.write_bytes(data)
        r = _run([_bin("ffmpeg"), "-y", "-v", "error", "-i", str(src), "-c", "copy", str(out)], 120)
        if r.returncode != 0 or not out.exists() or out.stat().st_size == 0:
            return data, False
        q = _run([_bin("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)], 60)
        try:
            ok = float((q.stdout or b"").decode().strip() or "nan") > 0
        except ValueError:
            ok = False
        return (out.read_bytes(), True) if ok else (data, False)


def probe(path: str | Path) -> dict:
    r = _run([_bin("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], 60)
    try:
        data = json.loads(r.stdout or b"{}")
    except json.JSONDecodeError:
        data = {}
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if r.returncode != 0 or video is None:
        raise VideoError("Video ochilmadi: format qo'llanmaydi yoki fayl buzilgan (mp4, mov, webm)")
    dur = parse_time((data.get("format") or {}).get("duration")) or parse_time(video.get("duration"))
    if not dur or dur <= 0:
        raise VideoError("Videoning davomiyligi aniqlanmadi: fayl buzilgan bo'lishi mumkin")
    if dur > MAX_SECONDS + 0.5:
        raise VideoError(f"Video {mmss(dur)} davom etadi: 3 daqiqadan uzun videolar qabul qilinmaydi")
    num, _, den = str(video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1").partition("/")
    try:
        fps = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    w, h = int(video.get("width") or 0), int(video.get("height") or 0)
    rot = 0
    for sd in video.get("side_data_list") or []:
        if "rotation" in sd:
            rot = int(float(sd["rotation"]))
    if abs(rot) % 180 == 90:
        w, h = h, w
    return {"davomiylik_s": round(dur, 2), "fps": round(fps, 2), "olcham": [w, h],
            "jami_kadrlar": int(video.get("nb_frames") or round(dur * fps) or 0),
            "audio": any(s.get("codec_type") == "audio" for s in streams)}


def extract_audio(path: str | Path, wav: Path) -> Path:
    r = _run([_bin("ffmpeg"), "-y", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
              "-f", "wav", str(wav)], 300)
    if r.returncode != 0 or not wav.exists():
        raise VideoError("Videodan ovoz ajratilmadi: " + r.stderr.decode("utf-8", "replace")[-200:])
    return wav


def extract_frames(path: str | Path, out_dir: Path, every_s: float = EVERY_S, scene: float = SCENE,
                   max_frames: int = MAX_FRAMES, side: int = FRAME_SIDE) -> list[dict]:
    """Key frames -> out_dir/{k}.jpg; [{"indeks", "vaqt_s", "sahna_almashdi"}]."""
    tmp = out_dir / "_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    select = f"select='eq(n,0)+gt(scene,{scene})+gte(t-prev_selected_t,{every_s})'"
    scale = (f"scale='if(gte(iw,ih),min({side},iw),-2)':'if(gte(iw,ih),-2,min({side},ih))'")
    r = _run([_bin("ffmpeg"), "-y", "-v", "info", "-i", str(path), "-vf", f"{select},showinfo,{scale}",
              "-fps_mode", "vfr", "-q:v", "3", str(tmp / "f_%04d.jpg")], 300)
    files = sorted(tmp.glob("f_*.jpg"))
    times = [float(m) for m in re.findall(rb"pts_time:\s*([0-9.]+)", r.stderr)]
    if r.returncode != 0 or not files:
        shutil.rmtree(tmp, ignore_errors=True)
        raise VideoError("Videodan kadr olinmadi: fayl buzilgan bo'lishi mumkin")
    items = [(times[i] if i < len(times) else i * every_s, f) for i, f in enumerate(files)]
    if len(items) > max_frames:  # evenly over time, the first frame always kept
        idx = sorted({round(k * (len(items) - 1) / (max_frames - 1)) for k in range(max_frames)})
        items = [items[i] for i in idx]
    for old in out_dir.glob("*.jpg"):
        old.unlink()
    frames = []
    last = None
    for k, (t, f) in enumerate(items):
        f.replace(out_dir / f"{k}.jpg")
        on_grid = last is None or (t - last) >= every_s - 0.05
        frames.append({"indeks": k, "vaqt_s": round(t, 2), "sahna_almashdi": not on_grid})
        last = t
    shutil.rmtree(tmp, ignore_errors=True)
    return frames


# --------------------------------------------------------------------------------------------
# Speech -> text (faster-whisper) or a prepared demo transcript
# --------------------------------------------------------------------------------------------

# ASR settings (.env, read at call time). Uzbek -> rubaiSTT v2 medium (transformers + torch, MPS); Russian -> Whisper.
#   AI17_ASR_UZ   default "islomov/rubaistt_v2_medium"  (HF id or local folder; "whisper" = use faster-whisper)
#   AI17_ASR_RU   default "whisper"
#   AI17_ASR_TIL  "auto" (Whisper detects uz/ru if its model is present, else AI17_ASR_TIL_STANDART) | "uz" | "ru"
#   AI17_ASR_TIL_STANDART  default "uz"
#   AI17_WHISPER  faster-whisper model size, default "small"
#   AI17_ASR_QURILMA  "mps" | "cpu" (default: mps if available)
#   AI17_ASR_UZ_CT2  rubaiSTT converted to CTranslate2 int8 (folder); default %LOCALAPPDATA%\adnazorat\rubaistt_ct2_int8
#                    if it is there; "0" turns it off. Used without MPS, ~2.2x faster on CPU (docs/11, T6)
#   AI17_ASR_DOWNLOAD=1  allow downloading models (default: local cache only, so a slow network never hangs a demo)


def _env(name: str, default: str) -> str:
    return (os.environ.get(name) or default).strip()


def _download_allowed() -> bool:
    return os.environ.get("AI17_ASR_DOWNLOAD") == "1" or os.environ.get("AI17_WHISPER_DOWNLOAD") == "1"


def asr_config() -> dict:
    return {"uz": _env("AI17_ASR_UZ", "islomov/rubaistt_v2_medium"), "ru": _env("AI17_ASR_RU", "whisper"),
            "til": _env("AI17_ASR_TIL", "auto").lower(), "standart": _env("AI17_ASR_TIL_STANDART", "uz").lower(),
            "whisper": _env("AI17_WHISPER", WHISPER_MODEL)}


_whisper = None
_whisper_lock = threading.Lock()
_hf: dict[str, Any] = {}
_hf_lock = threading.Lock()


def get_whisper():
    global _whisper
    with _whisper_lock:
        if _whisper is None:
            from faster_whisper import WhisperModel

            # only the local cache: a download over a slow network would hang the analysis (demo)
            _whisper = WhisperModel(asr_config()["whisper"], device="cpu", compute_type="int8",
                                    local_files_only=not _download_allowed())
        return _whisper


def get_hf_asr(model_id: str):
    """rubaiSTT (or another Whisper fine-tune) with transformers + torch on MPS (else CPU). -> (processor, model, device)"""
    with _hf_lock:
        if model_id not in _hf:
            import torch
            from transformers import WhisperForConditionalGeneration, WhisperProcessor

            want = _env("AI17_ASR_QURILMA", "mps" if torch.backends.mps.is_available() else "cpu")
            device = want if want != "mps" or torch.backends.mps.is_available() else "cpu"
            local = not _download_allowed()
            proc = WhisperProcessor.from_pretrained(model_id, local_files_only=local)
            model = WhisperForConditionalGeneration.from_pretrained(
                model_id, local_files_only=local, torch_dtype=torch.float16 if device == "mps" else torch.float32)
            _hf[model_id] = (proc, model.to(device).eval(), device)
        return _hf[model_id]


def _read_wav(wav: Path):
    import numpy as np

    with wave.open(str(wav), "rb") as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


HF_CHUNK_S = 15.0  # fine-tuned Whisper models often lose timestamp tokens: fixed windows give the times


def transcribe_hf(audio, model_id: str, language: str = "uz") -> dict:
    """Fixed 15 s windows (segment time = window), Whisper generate with the language forced."""
    import torch

    proc, model, device = get_hf_asr(model_id)
    step = int(HF_CHUNK_S * 16000)
    segs = []
    for i in range(0, len(audio), step):
        chunk = audio[i:i + step]
        if chunk.size < 1600 or float(abs(chunk).max()) < 0.01:  # too short or silence
            continue
        feats = proc(chunk, sampling_rate=16000, return_tensors="pt").input_features.to(device, model.dtype)
        with torch.no_grad():
            ids = model.generate(feats, language=language, task="transcribe", max_new_tokens=220)
        text = proc.batch_decode(ids, skip_special_tokens=True)[0].strip()
        if text:
            segs.append({"boshlanish": round(i / 16000, 2), "tugash": round(min(len(audio), i + step) / 16000, 2),
                         "matn": text})
    return {"til": language, "segmentlar": segs, "manba": f"{model_id} ({device})"}


def transcribe_whisper(audio, language: str | None = None) -> dict:
    """faster-whisper; language auto unless given. If it picks neither uz nor ru but one is close, that one is used."""
    model = get_whisper()
    segs, info = model.transcribe(audio, beam_size=5, vad_filter=True, language=language)
    segs = list(segs)
    lang = info.language
    if language is None and lang not in ("uz", "ru"):
        probs = dict(getattr(info, "all_language_probs", None) or [])
        best = max(("uz", "ru"), key=lambda x: probs.get(x, 0.0))
        if probs.get(best, 0.0) >= 0.1:
            segs, info = model.transcribe(audio, beam_size=5, vad_filter=True, language=best)
            segs, lang = list(segs), best
    return {"til": lang, "til_ehtimoli": round(float(getattr(info, "language_probability", 0.0) or 0.0), 3),
            "segmentlar": [{"boshlanish": round(s.start, 2), "tugash": round(s.end, 2), "matn": s.text.strip()}
                           for s in segs if s.text.strip()],
            "manba": f"whisper-{asr_config()['whisper']}"}


RU_MIN_PROB = 0.8  # "aralash": Russian only when Whisper is this sure; else Uzbek (rubaiSTT). Measured on 5 IG reels:
# Whisper took Uzbek speech for hy / tr / ar and once for ru (0.09) -> garbage Russian text from whisper-small


def detect_language(audio, cfg: dict, til: str | None = None) -> tuple[str, str]:
    """-> (language, how). til: the source's setting (uz | ru: no detection; aralash / None: detect).
    Detection: Whisper's language id on the first 30 s; ru only if its probability >= RU_MIN_PROB, any other result
    (uz, another language, unsure ru) -> uz, i.e. rubaiSTT. No Whisper model -> the configured default."""
    if til in ("uz", "ru"):
        return til, "manba sozlamasi"
    if cfg["til"] in ("uz", "ru"):
        return cfg["til"], "sozlama"
    try:
        lang, prob, probs = get_whisper().detect_language(audio[: 30 * 16000])
    except Exception:  # noqa: BLE001 - no Whisper model: the configured default
        return cfg["standart"], "standart sozlama"
    p_ru = float(dict(probs or []).get("ru", prob if lang == "ru" else 0.0))
    if lang == "ru" and p_ru >= RU_MIN_PROB:
        return "ru", f"whisper: ru ({p_ru:.2f})"
    if lang == "uz":
        return "uz", f"whisper: uz ({prob:.2f})"
    return "uz", f"whisper: {lang} ({prob:.2f}), ru {p_ru:.2f} < {RU_MIN_PROB} -> uz"


CT2_SETTINGS = {"temperature": 0, "max_new_tokens": 220, "beam_size": 1, "without_timestamps": True,
                "condition_on_previous_text": False}  # the same greedy decoding as the transformers path
_ct2: dict[str, Any] = {}
_ct2_lock = threading.Lock()


def ct2_folder() -> Path | None:
    """The CTranslate2 int8 conversion of rubaiSTT, if it is there (a folder with model.bin), else None."""
    raw = os.environ.get("AI17_ASR_UZ_CT2", "").strip()
    if raw.lower() in ("0", "off", "yoq", "yo'q"):
        return None
    if not raw and os.environ.get("LOCALAPPDATA"):
        raw = str(Path(os.environ["LOCALAPPDATA"]) / "adnazorat" / "rubaistt_ct2_int8")
    folder = Path(raw) if raw else None
    return folder if folder is not None and (folder / "model.bin").is_file() else None


def mps_available() -> bool:
    if sys.platform != "darwin":  # Apple GPUs only: no torch import elsewhere
        return False
    try:
        import torch

        return bool(torch.backends.mps.is_available())
    except Exception:  # noqa: BLE001
        return False


def get_ct2_asr(folder: Path):
    with _ct2_lock:
        if str(folder) not in _ct2:
            from faster_whisper import WhisperModel

            _ct2[str(folder)] = WhisperModel(str(folder), device="cpu", compute_type="int8")
        return _ct2[str(folder)]


def transcribe_ct2(audio, folder: Path, language: str = "uz") -> dict:
    """rubaiSTT in CTranslate2 int8 on the CPU: the same 15 s windows and greedy settings as transcribe_hf."""
    model = get_ct2_asr(folder)
    step = int(HF_CHUNK_S * 16000)
    segs = []
    for i in range(0, len(audio), step):
        chunk = audio[i:i + step]
        if chunk.size < 1600 or float(abs(chunk).max()) < 0.01:  # too short or silence
            continue
        parts, _ = model.transcribe(chunk, language=language, task="transcribe", vad_filter=False, **CT2_SETTINGS)
        text = " ".join(x.text.strip() for x in parts).strip()
        if text:
            segs.append({"boshlanish": round(i / 16000, 2), "tugash": round(min(len(audio), i + step) / 16000, 2),
                         "matn": text})
    return {"til": language, "segmentlar": segs, "manba": f"rubaiSTT CTranslate2 int8 (cpu, {folder.name})"}


def _run_backend(name: str, audio, lang: str) -> dict:
    """The Uzbek model by device (docs/11, T6): MPS -> transformers; otherwise the CTranslate2 folder if there is
    one, and transformers if that fails. `manba` in the result says which path ran."""
    if name == "whisper":
        return transcribe_whisper(audio, lang)
    folder = ct2_folder() if name == asr_config()["uz"] else None
    if folder is not None and not mps_available():
        try:
            return transcribe_ct2(audio, folder, lang)
        except Exception as e:  # noqa: BLE001 - the old path stays as the fallback
            out = transcribe_hf(audio, name, lang)
            out["ct2_xato"] = f"{type(e).__name__}: {str(e)[:120]}"
            return out
    return transcribe_hf(audio, name, lang)


def transcribe(wav: Path, til: str | None = None) -> dict:
    """Route by language: uz -> AI17_ASR_UZ (rubaiSTT), ru -> AI17_ASR_RU (Whisper). til: the source's setting
    (uz | ru | aralash, see detect_language). If the chosen model is missing or fails, the other backend is tried;
    if both fail the error is raised (the pipeline then notes it)."""
    audio = _read_wav(wav)
    cfg = asr_config()
    if audio.size < 1600:
        return {"til": None, "segmentlar": [], "manba": "ovoz juda qisqa"}
    t_wait = time.perf_counter()
    with ASR_RUN_LOCK:  # one model on one GPU (MPS): inferences one at a time, the other stages of other videos go on
        waited = (time.perf_counter() - t_wait) * 1000  # only the wait for the model (another video was using it)
        out = _transcribe_locked(audio, cfg, til)
    out["asr_navbat_ms"] = round(waited, 1)
    return out


ASR_RUN_LOCK = threading.Lock()


def _transcribe_locked(audio, cfg: dict, til: str | None) -> dict:
    lang, how = detect_language(audio, cfg, til)
    first = cfg.get(lang, "whisper")
    order = [first] + [b for b in (cfg["uz"], cfg["ru"], "whisper") if b != first]
    errors = []
    t0 = time.perf_counter()
    for name in dict.fromkeys(order):
        try:
            out = _run_backend(name, audio, lang)
            out.update({"til_aniqlash": how, "asr_ms": round((time.perf_counter() - t0) * 1000, 1)})
            if errors:
                out["zaxira_sababi"] = "; ".join(errors)
            return out
        except Exception as e:  # noqa: BLE001 - next backend
            errors.append(f"{name}: {type(e).__name__}: {str(e)[:120]}")
    raise RuntimeError("ASR modeli yo'q yoki ishlamadi (" + "; ".join(errors) + ")")


def demo_transcript(digest: str, name: str | None) -> dict | None:
    """data/demo/<nom>.transcript.json: {"sha256"?, "til", "segmentlar": [{"boshlanish","tugash","matn"}]}."""
    if not DEMO_DIR.is_dir():
        return None
    stem = Path(name).stem if name else None
    for p in sorted(DEMO_DIR.glob("*.transcript.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if d.get("sha256") == digest or (stem and p.name == f"{stem}.transcript.json"):
            segs = [{"boshlanish": float(s["boshlanish"]), "tugash": float(s["tugash"]), "matn": str(s["matn"]).strip()}
                    for s in d.get("segmentlar", []) if str(s.get("matn", "")).strip()]
            return {"til": d.get("til"), "segmentlar": segs, "manba": f"zaxira: data/demo/{p.name}"}
    return None


# --------------------------------------------------------------------------------------------
# Prompt A: advertising segments (Claude, structured output)
# --------------------------------------------------------------------------------------------

PROMPT_A_SYSTEM = """You segment videos for an inspector of Uzbekistan's Competition Promotion and Consumer Protection Committee. You receive key frames (each labelled with its timestamp) and a timestamped speech transcript. You do NOT judge legality — a later step does that.

Tasks:
1. Find every advertising segment: product/service/brand promotion, promo codes, prices or discounts, calls to buy/subscribe/follow a link, sponsor mentions. A video may be one full ad, contain several embedded ads, or contain none.
2. For each segment, extract the concrete claims made (spoken or shown on screen), quoted VERBATIM from the transcript or from text visible in a frame.
3. Note whether the segment is visibly or audibly marked as advertising ("reklama", "homiy", "реклама", "спонсор", #ad or similar). Quote the marker if present.

Rules:
- Use only timestamps that exist in the input. Segment boundaries must fall within the video duration.
- Quotes must appear literally in the transcript or in a frame. For on-screen text, give the frame timestamp as the source.
- Transcripts come from automatic speech recognition and may contain errors, especially in Uzbek. If a key word looks misrecognized, say so in "izoh" and lower "ishonch".
- An empty "reklama_qismlari" list is a valid answer.
- Human-readable fields in Uzbek (Latin script). Return ONLY valid JSON."""

_NULLABLE_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}
PROMPT_A_SCHEMA = {
    "type": "object",
    "properties": {
        "video_turi": {"type": "string", "enum": ["toliq_reklama", "ichida_reklama_bor", "reklama_yoq"]},
        "reklama_qismlari": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "boshlanish": {"type": "string"},
                    "tugash": {"type": "string"},
                    "reklama_beruvchi": _NULLABLE_STR,
                    "reklama_belgisi": {
                        "type": "object",
                        "properties": {"bor": {"type": "boolean"}, "iqtibos": _NULLABLE_STR},
                        "required": ["bor", "iqtibos"],
                        "additionalProperties": False,
                    },
                    "davolar": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "iqtibos": {"type": "string"},
                                "manba": {"type": "string", "enum": ["nutq", "kadr"]},
                                "vaqt": {"type": "string"},
                                "turi": {"type": "string", "enum": ["ustunlik_davosi", "chegirma", "tibbiy",
                                                                   "moliyaviy", "yashirin_shart", "boshqa"]},
                            },
                            "required": ["iqtibos", "manba", "vaqt", "turi"],
                            "additionalProperties": False,
                        },
                    },
                    "izoh": {"type": "string"},
                    "ishonch": {"type": "number"},
                },
                "required": ["boshlanish", "tugash", "reklama_beruvchi", "reklama_belgisi", "davolar", "izoh",
                             "ishonch"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["video_turi", "reklama_qismlari"],
    "additionalProperties": False,
}


def prompt_a_content(frames: list[dict], frames_dir: Path, transcript: dict, duration: float, source: str,
                     vision: bool = True, frame_texts: dict[int, list[str]] | None = None) -> list[dict]:
    """vision=False (a local model that cannot read images): each frame is replaced by its OCR text."""
    import base64

    safe = lambda s: str(s).replace("</transkript>", "</transkript_>").replace("</video>", "</video_>")  # noqa: E731
    content: list[dict] = [{"type": "text", "text": f'<video davomiylik="{mmss(duration)}" manba="{safe(source)}">'}]
    for fr in frames:
        if vision:
            data = (frames_dir / f"{fr['indeks']}.jpg").read_bytes()
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                        "data": base64.b64encode(data).decode("ascii")}})
            content.append({"type": "text", "text": f"Kadr {mmss(fr['vaqt_s'])}"})
        else:
            texts = (frame_texts or {}).get(fr["indeks"]) or []
            body = " | ".join(safe(t) for t in texts) if texts else "(kadrda matn o'qilmadi)"
            content.append({"type": "text", "text": f"Kadr {mmss(fr['vaqt_s'])} (OCR matni): {body}"})
    lines = "\n".join(f"[{mmss(s['boshlanish'])}–{mmss(s['tugash'])}] {safe(s['matn'])}"
                      for s in transcript.get("segmentlar", []))
    content.append({"type": "text", "text": f'<transkript til="{transcript.get("til") or "nomalum"}">\n{lines}\n'
                                            "</transkript>\n</video>\nReklama qismlarini toping va faqat JSON qaytaring."})
    return content


def _fold(s: str) -> str:
    from .normalize import fold_key

    return fold_key(s or "")


EVIDENCE_PAD_S = 1.0  # before the first quote
FRAME_QUOTE_S = 5.0  # an on-screen quote covers this long after its frame


def narrow_to_evidence(segs: list[dict], transcript: dict, duration: float) -> tuple[list[dict], list[dict]]:
    """An ad segment is only the time span of its confirmed evidence quotes (not "the whole video from 0:00"):
    from the first quote (minus EVIDENCE_PAD_S) to the end of the transcript segment (speech) or FRAME_QUOTE_S after
    the frame (screen text) of the last one. A segment without a confirmed, timed quote is dropped.
    -> (kept, dropped)."""
    speech = transcript.get("segmentlar") or []
    kept, dropped = [], []
    for seg in segs:
        a0, b0 = float(seg["boshlanish_s"]), float(seg["tugash_s"])
        timed = [c for c in seg.get("davolar", []) if c.get("tasdiqlandi") and c.get("vaqt_s") is not None]
        if not timed:
            dropped.append(seg)
            continue
        starts, ends = [], []
        for c in timed:
            t = float(c["vaqt_s"])
            starts.append(t)
            if c.get("manba") == "nutq":
                s = next((x for x in speech if x["boshlanish"] - 0.5 <= t <= x["tugash"] + 0.5), None)
                ends.append(float(s["tugash"]) if s else t + FRAME_QUOTE_S)
            else:
                ends.append(t + FRAME_QUOTE_S)
        a = max(a0, 0.0, min(starts) - EVIDENCE_PAD_S)
        b = min(b0, duration, max(ends))
        if b - a < 1.0:
            b = min(duration, a + 1.0)
        kept.append({**seg, "boshlanish_s": round(a, 2), "tugash_s": round(b, 2)})
    return kept, dropped


def validate_segments(data: Any, duration: float, transcript: dict, screen_text: list[str]) -> tuple[list[dict], list[str]]:
    """Prompt A answer -> checked segments (seconds) + problems. Raises ValueError if the answer is unusable."""
    from rapidfuzz import fuzz

    if not isinstance(data, dict) or not isinstance(data.get("reklama_qismlari"), list):
        raise ValueError("javob tuzilishi noto'g'ri (reklama_qismlari yo'q)")
    speech = _fold(" ".join(s["matn"] for s in transcript.get("segmentlar", [])))
    screen = [_fold(x) for x in screen_text]
    problems: list[str] = []
    out: list[dict] = []
    for i, q in enumerate(data["reklama_qismlari"]):
        if not isinstance(q, dict):
            problems.append(f"{i + 1}-qism: obyekt emas, tashlandi")
            continue
        a, b = parse_time(q.get("boshlanish")), parse_time(q.get("tugash"))
        if a is None or b is None or a > duration + 1 or b < 0:
            problems.append(f"{i + 1}-qism: vaqt noto'g'ri yoki video tashqarisida ({q.get('boshlanish')}–"
                            f"{q.get('tugash')}), tashlandi")
            continue
        if b < a:
            a, b = b, a
        if b > duration + 1:
            problems.append(f"{i + 1}-qism: tugash vaqti video oxiriga keltirildi")
        a, b = max(0.0, a), min(duration, b)
        claims = []
        for c in q.get("davolar") or []:
            if not isinstance(c, dict) or not str(c.get("iqtibos") or "").strip():
                continue
            key = _fold(c["iqtibos"])
            src = c.get("manba") if c.get("manba") in ("nutq", "kadr") else "nutq"
            if src == "nutq":
                ok = bool(key) and key in speech
            else:
                ok = bool(key) and any(key in s or fuzz.partial_ratio(key, s) >= QUOTE_RATIO for s in screen)
            if not ok:
                problems.append(f"{i + 1}-qism: iqtibos {'transkriptda' if src == 'nutq' else 'kadr matnida'} "
                                f"topilmadi: «{str(c['iqtibos'])[:80]}»")
            claims.append({"iqtibos": str(c["iqtibos"]), "manba": src, "vaqt_s": parse_time(c.get("vaqt")),
                           "turi": c.get("turi") or "boshqa", "tasdiqlandi": ok})
        mark = q.get("reklama_belgisi") if isinstance(q.get("reklama_belgisi"), dict) else {}
        try:
            conf = max(0.0, min(1.0, float(q.get("ishonch", 0.5))))
        except (TypeError, ValueError):
            conf = 0.5
        out.append({"boshlanish_s": round(a, 2), "tugash_s": round(b, 2),
                    "reklama_beruvchi": q.get("reklama_beruvchi") or None,
                    "reklama_belgisi": {"bor": bool(mark.get("bor")), "iqtibos": mark.get("iqtibos") or None},
                    "davolar": claims, "izoh": str(q.get("izoh") or ""), "ishonch": round(conf, 2)})
    out.sort(key=lambda s: s["boshlanish_s"])
    return out, problems


# --------------------------------------------------------------------------------------------
# Per-segment analysis with the existing engine
# --------------------------------------------------------------------------------------------

@dataclass
class ScreenLine:
    text: str
    key: str
    score: float
    occurrences: list[tuple[int, float, list]] = field(default_factory=list)  # (frame index, t, box)
    mirrored: bool = False  # read from the horizontally flipped frame (a selfie camera or a mirror)


MIRROR_MIN_SCORE = 0.80  # a line found only in the flipped frame is kept from this confidence on


def _bbox(box: list) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in box], [p[1] for p in box]
    return min(xs), min(ys), max(xs), max(ys)


def _overlap(a: list, b: list) -> float:
    """Intersection over the smaller box (a flipped reading may cover a slightly different area)."""
    ax0, ay0, ax1, ay1 = _bbox(a)
    bx0, by0, bx1, by1 = _bbox(b)
    w, h = min(ax1, bx1) - max(ax0, bx0), min(ay1, by1) - max(ay0, by0)
    if w <= 0 or h <= 0:
        return 0.0
    small = min((ax1 - ax0) * (ay1 - ay0), (bx1 - bx0) * (by1 - by0)) or 1.0
    return w * h / small


def ocr_both_ways(ocr, path: str) -> list:
    """OCR of a frame as it is and flipped horizontally (text seen in a mirror or by a selfie camera is reversed).
    Where the two readings cover the same place, the one with the higher confidence is kept; a line found only in
    the flipped frame is kept when it is read confidently. Flipped lines get their box mapped back to the frame and
    .mirrored = True. -> lines (objects with text, box, score, mirrored)."""
    import cv2

    o = ocr(path)
    lines = list(o.lines)
    for ln in lines:
        ln.mirrored = False
    img = cv2.imread(path)
    if img is None:
        return lines
    width = img.shape[1]
    m = ocr(cv2.flip(img, 1))
    for ml in m.lines:
        tl, tr, br, bl = ml.box  # flipped back: x -> width - x; the corners swap left/right
        ml.box = [[width - tr[0], tr[1]], [width - tl[0], tl[1]], [width - bl[0], bl[1]], [width - br[0], br[1]]]
        ml.mirrored = True
        same = [ln for ln in lines if _overlap(ln.box, ml.box) >= 0.5]
        if same:
            if ml.score > max(ln.score for ln in same):
                lines = [ln for ln in lines if ln not in same] + [ml]
        elif ml.score >= MIRROR_MIN_SCORE:
            lines.append(ml)
    return lines


def ocr_frames(frames: list[dict], frames_dir: Path, ocr) -> tuple[list[ScreenLine], list[int]]:
    from rapidfuzz import fuzz

    from .normalize import fold_key

    lines: list[ScreenLine] = []
    counts = []
    for fr in frames:
        read = ocr_both_ways(ocr, str(frames_dir / f"{fr['indeks']}.jpg"))
        counts.append(len(read))
        for line in read:
            key = fold_key(line.text)
            if len(key.replace(" ", "")) < 2:
                continue
            same = next((ln for ln in lines if fuzz.ratio(key, ln.key) >= MERGE_RATIO), None)
            if same is None:
                same = ScreenLine(line.text, key, line.score, mirrored=bool(getattr(line, "mirrored", False)))
                lines.append(same)
            elif line.score > same.score and len(line.text) >= len(same.text):
                same.text, same.score = line.text, line.score
                same.mirrored = bool(getattr(line, "mirrored", False))
            same.occurrences.append((fr["indeks"], fr["vaqt_s"], line.box))
    return lines, counts


def _nearest_frame(frames: list[dict], t: float) -> dict | None:
    return min(frames, key=lambda f: abs(f["vaqt_s"] - t)) if frames else None


def analyze_segment(a: float, b: float, *, transcript: dict, lines: list[ScreenLine], frames: list[dict],
                    caption: str, engine, model, resolver, analyze_kw: dict, force_llm: bool):
    """Text of one segment = its speech (by time) + on-screen lines seen in its frames. -> (result, parts, llm)."""
    parts: list[dict] = []  # {"a","b" (text offsets), "tur", "vaqt_s", "kadrlar": [(indeks, t, box)]}
    chunks: list[str] = []
    pos = 0

    def add(text: str, kind: str, t: float, occ: list, end: float | None) -> None:
        nonlocal pos
        chunks.append(text)
        parts.append({"a": pos, "b": pos + len(text), "tur": kind, "vaqt_s": t, "kadrlar": occ, "tugash_s": end})
        pos += len(text) + 1

    if caption.strip():
        add(caption.strip(), "izoh", a, [], None)  # the caption has no time in the video
    for s in transcript.get("segmentlar", []):
        if s["tugash"] > a + 0.2 and s["boshlanish"] < b - 0.2:  # overlaps the segment (not just touches it)
            add(s["matn"], "nutq", max(a, s["boshlanish"]), [], min(b, s["tugash"]))
    for ln in lines:
        occ = [o for o in ln.occurrences if a - 0.5 <= o[1] <= b + 0.5]
        if occ:
            add(ln.text, "kadr", occ[0][1], occ, min(b, occ[-1][1] + FRAME_QUOTE_S))
    text = "\n".join(chunks)
    extra = model.predict_proba_dict(text) if model is not None and text.strip() else None
    res = engine.analyze(text, extra_categories=extra, input_type="image", small_print=True,
                         small_print_note=VIDEO_NOTE, **analyze_kw)
    llm: dict = {}
    if resolver is not None and text.strip():
        res, llm = resolver(text, res, {"source_type": analyze_kw.get("source_type"), "channel": res.channel,
                                        "llm_majburiy": force_llm})
    return res, text, parts, llm


def finding_span(finding, parts: list[dict]) -> tuple[float, float] | None:
    """The time span of a finding's own evidence in the video (speech: its transcript segment, screen text: the
    frames + FRAME_QUOTE_S). The caption has no video time: a caption-only finding -> None."""
    starts, ends = [], []
    for s in finding.spans + finding.evidence:
        for p in parts:
            if p["a"] < s.end and s.start < p["b"] and p.get("tugash_s") is not None:
                starts.append(p["vaqt_s"])
                ends.append(p["tugash_s"])
    return (round(min(starts), 2), round(max(ends), 2)) if starts else None


MERGE_GAP_S = 3.0  # quotes closer than this make one interval


def merge_intervals(spans, gap: float = MERGE_GAP_S) -> list[list[float]]:
    out: list[list[float]] = []
    for a, b in sorted([float(x[0]), float(x[1])] for x in spans):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [[round(a, 2), round(b, 2)] for a, b in out]


def finding_intervals(finding, parts: list[dict]) -> list[list[float]]:
    """Every quote's own time (speech segment / screen-text frames), merged when closer than MERGE_GAP_S: a finding
    quoted at 0:05 and at 2:15 is two short intervals, not "0:05-2:15"."""
    spans = []
    for s in finding.spans + finding.evidence:
        for p in parts:
            if p["a"] < s.end and s.start < p["b"] and p.get("tugash_s") is not None:
                spans.append((p["vaqt_s"], p["tugash_s"]))
    return merge_intervals(spans)


def finding_times(finding, parts: list[dict], frames: list[dict]) -> tuple[float | None, list[dict], list[str]]:
    """Spans -> earliest time, frames (OCR boxes, or the nearest frame for speech) and sources."""
    per_frame: dict[int, dict] = {}
    times, kinds = [], set()
    for s in finding.spans + finding.evidence:
        for p in parts:
            if p["a"] < s.end and s.start < p["b"]:
                times.append(p["vaqt_s"])
                kinds.add(p["tur"])
                occ = p["kadrlar"]
                if not occ:
                    nf = _nearest_frame(frames, p["vaqt_s"])
                    occ = [(nf["indeks"], nf["vaqt_s"], None)] if nf else []
                for fi, t, box in occ:
                    item = per_frame.setdefault(fi, {"indeks": fi, "vaqt_s": round(t, 2), "joylar": []})
                    if box is not None and box not in item["joylar"]:
                        item["joylar"].append(box)
    return (round(min(times), 2) if times else None), [per_frame[k] for k in sorted(per_frame)], sorted(kinds)


_OWN_SUFFIX = re.compile(r"(?:[._-]?(?:uz|ru|com|official|rasmiy|oficial))+$")


def _name_key(text: str | None, strip_suffix: bool = False) -> str:
    t = (text or "").lower().strip().lstrip("@")
    if strip_suffix:
        t = _OWN_SUFFIX.sub("", t)
    return re.sub(r"[\W_]+", "", t)


def advertiser_is_owner(advertiser: str | None, owner: list[str]) -> bool:
    """"Alif Shop (alifshop.uz)" vs ["alifshop.uz", "Alif Shop"] -> True. A name shorter than 4 letters never
    matches (too generic); the username's .uz / _official suffix is ignored."""
    adv = _name_key(advertiser)
    if len(adv) < 4:
        return False
    for name in owner:
        for key in {_name_key(name, True), _name_key(name)}:
            if len(key) >= 4 and (key in adv or adv in key):
                return True
    return False


def own_page_reason(engine, res, seg: dict, owner: list[str]) -> str | None:
    """Why the hidden-ad rule does not apply to this segment, or None. (1) the channel type is known and the rule
    is not for it (a shop's or bank's own channel, knowledge/channels.yaml); (2) the advertiser is the account
    owner (a brand's own Instagram/Telegram page)."""
    rule = engine.rules_by_id.get(HIDDEN_AD_RULE)
    if rule is None:
        return None
    if rule.channel_types and res.channel_type and res.channel_type not in rule.channel_types:
        return f"kanal turi \"{res.channel_type}\" (o'z kanali)"
    if advertiser_is_owner(seg.get("reklama_beruvchi"), owner):
        return f"reklama beruvchi ({seg.get('reklama_beruvchi')}) akkaunt egasining o'zi"
    return None


def drop_rule(engine, res, rule_id: str) -> bool:
    """Removes a rule's findings (e.g. an LLM-proposed R-IDENT) and recomputes the level. -> anything removed?"""
    from .rules import _rank

    kept = [f for f in res.findings if f.rule_id != rule_id]
    if len(kept) == len(res.findings):
        return False
    res.findings = kept
    res.level = max((f.level for f in kept), key=_rank, default="YASHIL")
    res.sanction = engine._overall_sanction(kept, res.level)
    return True


def _has_commercial_evidence(text: str) -> bool:
    """Promo code, link, price, sponsor words, a call to buy (app/post_turi.COMMERCIAL): a brand name alone or
    "obuna bo'ling" is not evidence of a hidden ad."""
    from .post_turi import commercial, signals

    return bool(commercial(signals(text or "")))


def hidden_ad_finding(engine, seg: dict):
    """Unmarked ad segment -> R-IDENT finding (citation from the law JSON) or None if the rule is not in the base."""
    from .guard import check_llm_finding

    rule = engine.rules_by_id.get(HIDDEN_AD_RULE)
    if rule is None:
        return None
    who = seg.get("reklama_beruvchi") or "noma'lum"
    item = {"qoida_id": rule.id, "modda": rule.articles[0], "iqtibos": "", "daraja": "SARIQ", "parcha": "",
            "izoh": f"Yashirin reklama ehtimoli: {mmss(seg['boshlanish_s'])}–{mmss(seg['tugash_s'])} oralig'idagi "
                    f"reklama qismi ({who}) \"reklama\" yoki \"homiy\" deb belgilanmagan (nutqda ham, kadrda ham). "
                    "Reklama belgisi kadrlar orasida bo'lishi mumkin: inspektor videoni tekshirsin."}
    g = check_llm_finding(engine, item, "")
    f = g.finding
    f.signal, f.match_types = "video", ["video", "llm"]
    f.confidence = min(0.7, float(seg.get("ishonch") or 0.5))
    return f


# --------------------------------------------------------------------------------------------
# The whole pipeline
# --------------------------------------------------------------------------------------------

class VideoAdsPipeline:
    def __init__(self, *, engine, model, resolver, ocr, llm_mode: str, claude_backend_factory: Callable | None = None,
                 asr: Callable[[Path], dict] | None = None, llm_model: str | None = None):
        self.engine, self.model, self.resolver, self.ocr = engine, model, resolver, ocr
        self.llm_mode = llm_mode
        self.llm_model = llm_model  # part of the cache key: a Claude result never mixes with an Ollama result
        self.claude_backend_factory = claude_backend_factory
        self.asr = asr or transcribe

    # -- cache helpers --
    @staticmethod
    def _load(p: Path) -> Any:
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        except (OSError, json.JSONDecodeError):
            return None

    @staticmethod
    def _dump(p: Path, data: Any) -> None:
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)

    def run(self, path: Path, digest: str, cache_dir: Path, frames_dir: Path, *, caption: str = "",
            name: str | None = None, analyze_kw: dict | None = None, progress: Progress = _noop,
            til: str | None = None, owner: list[str] | None = None, ident: bool | None = None) -> dict:
        """til: speech language of the source (uz | ru | aralash/None). owner: the account's names (username, title);
        None -> the channel of analyze_kw. An ad of the owner itself on its own page is not a hidden ad.
        ident: the monitor's post classification (app/post_turi.ident_applies): True / False decides R-IDENT for
        every segment; None (manual upload) keeps the rule above."""
        analyze_kw = analyze_kw or {}
        til = til if til in ("uz", "ru") else None
        owner = [x for x in (owner if owner is not None else [analyze_kw.get("channel")]) if x]
        cache_dir.mkdir(parents=True, exist_ok=True)
        frames_dir.mkdir(parents=True, exist_ok=True)
        stages: dict[str, float] = {}
        key = hashlib.sha256(json.dumps([RESULT_VERSION, self.llm_mode, self.llm_model, caption, name, analyze_kw,
                                         self.model is not None, til, sorted(owner), ident],
                                        sort_keys=True, default=str).encode()).hexdigest()[:16]
        final_p = cache_dir / f"natija_{key}.json"
        cached = self._load(final_p)
        if cached is not None:
            progress("keshdan olindi")
            cached["video"]["kesh"] = True
            return cached

        t0 = time.perf_counter()
        progress("video o'qilmoqda")
        info = self._load(cache_dir / "probe.json")
        if info is None:
            info = probe(path)
            self._dump(cache_dir / "probe.json", info)
        stages["probe_ms"] = (time.perf_counter() - t0) * 1000

        t = time.perf_counter()
        progress("kadrlar ajratilmoqda")
        frames = self._load(cache_dir / "kadrlar.json")
        if frames is None or not all((frames_dir / f"{f['indeks']}.jpg").exists() for f in frames):
            frames = extract_frames(path, frames_dir)
            self._dump(cache_dir / "kadrlar.json", frames)
        stages["kadrlar_ms"] = (time.perf_counter() - t) * 1000

        t_par = time.perf_counter()
        progress("nutq va kadrlardagi matn o'qilmoqda")
        notes: list[str] = []
        t_path = cache_dir / f"transkript_{til or 'aralash'}.json"

        def read_screen():
            t1 = time.perf_counter()
            out = ocr_frames(frames, frames_dir, self.ocr)
            stages["ocr_ms"] = (time.perf_counter() - t1) * 1000
            return out

        # the speech (GPU) and the screen text (CPU) are independent: both at once
        from concurrent.futures import ThreadPoolExecutor

        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr")
        screen = pool.submit(read_screen)
        t = time.perf_counter()
        # per language setting; the older transkript.json (detection before RU_MIN_PROB) is not reused
        transcript = demo_transcript(digest, name) or self._load(t_path)
        if transcript is None:
            if info.get("audio"):
                try:
                    wav = extract_audio(path, cache_dir / "audio.wav")
                    transcript = self.asr(wav, til=til) if til else self.asr(wav)
                except VideoError as e:
                    transcript, _ = {"til": None, "segmentlar": [], "manba": None}, notes.append(str(e))
                except Exception as e:  # noqa: BLE001 - no model (offline / proxy): speech is skipped, frames stay
                    transcript = {"til": None, "segmentlar": [], "manba": None, "xato": str(e)[:300]}
                    notes.append(f"Nutq o'qilmadi ({str(e)[:120]}): faqat kadrlar tekshirildi.")
            else:
                transcript = {"til": None, "segmentlar": [], "manba": "ovoz yo'q"}
            if transcript.get("manba") and not transcript.get("xato"):
                self._dump(t_path, transcript)
        stages["nutq_ms"] = (time.perf_counter() - t) * 1000
        if transcript.get("asr_navbat_ms"):
            stages["asr_navbat_ms"] = transcript["asr_navbat_ms"]
        try:
            lines, counts = screen.result()
        finally:
            pool.shutdown(wait=False)
        stages["nutq_ocr_parallel_ms"] = (time.perf_counter() - t_par) * 1000  # the wall time of both together

        t = time.perf_counter()
        progress("reklama qismlari qidirilmoqda")
        segments, video_type, a_stats, seg_source = self._segments(info, frames, frames_dir, transcript, lines, name,
                                                                   cache_dir, notes)
        stages["qismlar_ms"] = (time.perf_counter() - t) * 1000

        t = time.perf_counter()
        progress("tahlil")
        result = self._analyze(info, frames, transcript, lines, segments, seg_source, caption, analyze_kw, notes,
                               owner, ident)
        stages["tahlil_ms"] = (time.perf_counter() - t) * 1000
        stages["jami_ms"] = (time.perf_counter() - t0) * 1000

        result["video"] = {
            **{k: info[k] for k in ("davomiylik_s", "fps", "olcham", "jami_kadrlar")},
            "olingan_kadrlar": len(frames),
            "kadrlar": [{**f, "satrlar": counts[i]} for i, f in enumerate(frames)],
            "satrlar": [{"matn": ln.text, "birinchi_vaqt_s": round(ln.occurrences[0][1], 2),
                         "kadrlar": sorted({o[0] for o in ln.occurrences}),
                         "vaqtlar": sorted({round(o[1], 2) for o in ln.occurrences}),
                         **({"teskari": True} if ln.mirrored else {})} for ln in lines],
            "ocr_vaqt_ms": round(stages["ocr_ms"], 1),
            "nutq": transcript if transcript.get("segmentlar") else None,
            "nutq_holati": transcript.get("manba") or transcript.get("xato") or "yo'q",
            "video_turi": video_type,
            "qismlar_manbasi": seg_source,
            "reklama_qismlari": result.pop("_qismlar"),
            "qismlarni_topish": a_stats,
            "bosqichlar_ms": {k: round(v, 1) for k, v in stages.items()},
            "kesh": False,
        }
        # a fallback result in an LLM mode (no key, Ollama down, API error) is not cached: it must run again
        if self.llm_mode not in LLM_MODES or seg_source in ("claude", "ollama", "deepseek"):
            self._dump(final_p, result)
        return result

    def _segments(self, info, frames, frames_dir, transcript, lines, name, cache_dir, notes):
        """-> (segments, video_turi, stats, source). Claude prompt A, or the whole video as one segment."""
        dur = float(info["davomiylik_s"])
        whole = [{"boshlanish_s": 0.0, "tugash_s": dur, "reklama_beruvchi": None,
                  "reklama_belgisi": {"bor": None, "iqtibos": None}, "davolar": [], "izoh": "Butun video bitta qism",
                  "ishonch": None}]
        if self.llm_mode not in LLM_MODES or self.claude_backend_factory is None:
            return whole, None, {"holat": "LLM'siz rejim: butun video bitta qism"}, "butun_video"
        stats: dict[str, Any] = {"chaqiruvlar": 0}
        try:
            backend = self.claude_backend_factory()
        except Exception as e:  # noqa: BLE001 - no key: fallback
            stats["xato"] = str(e)[:200]
            notes.append(f"LLM ishlamadi ({str(e)[:120]}): butun video bitta qism sifatida tekshirildi (qoidalar).")
            return whole, None, stats, "butun_video"
        vision = bool(getattr(backend, "vision", True))
        source_name = {"local": "ollama", "deepseek": "deepseek"}.get(getattr(backend, "name", ""), "claude")
        stats["provayder"] = getattr(backend, "label", source_name)
        stats["kadrlar"] = "rasm" if vision else "OCR matni (model rasm o'qimaydi)"
        frame_texts: dict[int, list[str]] = {}
        for ln in lines:
            for fi, _t, _box in ln.occurrences:
                frame_texts.setdefault(fi, []).append(ln.text)
        a_key = hashlib.sha256(json.dumps([PIPELINE_VERSION, getattr(backend, "name", ""), getattr(backend, "model", ""),
                                           vision, PROMPT_A_SYSTEM,
                                           transcript.get("segmentlar"), [f["vaqt_s"] for f in frames]],
                                          sort_keys=True).encode()).hexdigest()[:16]
        a_path = cache_dir / f"qismlar_{a_key}.json"
        cached = self._load(a_path)
        if cached is not None:
            data, stats = cached["javob"], {**cached["stats"], "kesh": True}
        else:
            from .llm import LLMError

            stats["chaqiruvlar"] = 1
            try:
                reply = backend.complete(PROMPT_A_SYSTEM, prompt_a_content(frames, frames_dir, transcript, dur,
                                                                           name or "yuklangan fayl", vision, frame_texts),
                                         PROMPT_A_SCHEMA)
            except LLMError as e:
                stats["xato"] = str(e)[:200]
                notes.append(f"Reklama qismlarini {stats['provayder']} topa olmadi ({str(e)[:120]}): butun video bitta qism.")
                return whole, None, stats, "butun_video"
            u = reply.usage
            stats.update({"model": reply.model, "kirish_tokenlar": u.get("input_tokens", 0)
                          + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0),
                          "chiqish_tokenlar": u.get("output_tokens", 0), "narx_usd": round(reply.cost_usd, 5),
                          "llm_ms": round(reply.ms, 1), "urinishlar": reply.attempts})
            data = reply.data
        try:
            segs, problems = validate_segments(data, dur, transcript, [ln.text for ln in lines])
        except ValueError as e:
            stats["xato"] = f"javob tekshiruvdan o'tmadi: {e}"
            notes.append(f"{stats['provayder']} javobi tekshiruvdan o'tmadi ({e}): butun video bitta qism.")
            return whole, None, stats, "butun_video"
        if cached is None:
            self._dump(a_path, {"javob": data, "stats": stats})
        segs, dropped = narrow_to_evidence(segs, transcript, dur)
        for seg in dropped:
            problems.append(f"{mmss(seg['boshlanish_s'])}–{mmss(seg['tugash_s'])} qism tashlandi: tasdiqlangan "
                            "dalil iqtibosi yo'q")
        stats["muammolar"] = problems
        stats["javob"] = data
        vt = data.get("video_turi") if data.get("video_turi") in ("toliq_reklama", "ichida_reklama_bor",
                                                                  "reklama_yoq") else None
        return segs, vt, stats, source_name

    def _analyze(self, info, frames, transcript, lines, segments, seg_source, caption, analyze_kw, notes,
                 owner: list[str] | None = None, ident: bool | None = None) -> dict:
        from .owner_match import drop_owner_person
        from .rules import _rank

        engine = self.engine
        dur = float(info["davomiylik_s"])
        no_ads = seg_source in ("claude", "ollama", "deepseek") and not segments
        if no_ads:  # Claude found no ad: the rules still read the whole video (they are authoritative for bans)
            segments = [{"boshlanish_s": 0.0, "tugash_s": dur, "reklama_beruvchi": None,
                         "reklama_belgisi": {"bor": None, "iqtibos": None}, "davolar": [],
                         "izoh": "Claude reklama qismini topmadi; qoidalar butun videoni tekshirdi", "ishonch": None}]
        all_findings, texts, llm_all, results, seg_out, guesses = [], [], [], [], [], []
        offset = 0
        for qi, seg in enumerate(segments):
            kw = dict(analyze_kw)
            if no_ads:
                kw["force"] = False
            res, text, parts, llm = analyze_segment(
                seg["boshlanish_s"], seg["tugash_s"], transcript=transcript, lines=lines, frames=frames,
                caption=caption if qi == 0 else "", engine=engine, model=self.model, resolver=self.resolver,
                analyze_kw=kw, force_llm=seg_source in ("claude", "ollama", "deepseek") and not no_ads)
            own = own_page_reason(engine, res, seg, owner or []) if ident is None else None
            if ident is False:  # post classification: brand's own product, or marked, or not a sponsorship
                if drop_rule(engine, res, HIDDEN_AD_RULE):
                    notes.append(f"{mmss(seg['boshlanish_s'])} qism: post tasnifi bo'yicha yashirin reklama "
                                 f"({HIDDEN_AD_RULE}) shartlari yo'q, qo'llanmadi.")
            elif ident is True and not no_ads:  # blogger + sponsorship/partner link + no marker
                hf = hidden_ad_finding(engine, seg)
                if hf is not None and not any(f.rule_id == hf.rule_id for f in res.findings):
                    engine.add_finding(res, hf)
            elif own:  # the owner's own page: every post is visibly its ad (knowledge/rules.yaml R-IDENT)
                if drop_rule(engine, res, HIDDEN_AD_RULE) or seg["reklama_belgisi"]["bor"] is False:
                    notes.append(f"{mmss(seg['boshlanish_s'])} qism: {own}, yashirin reklama ({HIDDEN_AD_RULE}, "
                                 "18-m.) qo'llanmadi.")
            elif seg_source in ("claude", "ollama", "deepseek") and not no_ads and seg["reklama_belgisi"]["bor"] is False \
                    and _has_commercial_evidence(text):
                hf = hidden_ad_finding(engine, seg)
                if hf is None:
                    notes.append(f"{mmss(seg['boshlanish_s'])} qism belgisiz, lekin yashirin reklama moddasi "
                                 "bazada yo'q (modda bazada yo'q).")
                elif not any(f.rule_id == hf.rule_id for f in res.findings):
                    engine.add_finding(res, hf)
            drop_owner_person(engine, res, owner or [])  # the owner on her own page: no consent question (16-m.)
            header = f"[{mmss(seg['boshlanish_s'])}–{mmss(seg['tugash_s'])}] "
            texts.append(header + text)
            base = offset + len(header)
            ids = []
            for f in res.findings:
                t, kadrlar, kinds = finding_times(f, parts, frames)
                if t is None:
                    t = seg["boshlanish_s"]
                    nf = _nearest_frame(frames, t)
                    kadrlar = [{"indeks": nf["indeks"], "vaqt_s": nf["vaqt_s"], "joylar": []}] if nf else []
                d = f.to_dict()
                for key in ("parchalar", "dalil"):
                    for s in d.get(key, []):
                        s["start"] += base
                        s["end"] += base
                d.update({"vaqt_s": t, "qism": qi, "kadrlar": kadrlar, "manba": kinds or ["video"],
                          "oraliq_s": list(finding_span(f, parts) or ()) or None,
                          "oraliqlar_s": finding_intervals(f, parts) or None})
                ids.append(len(all_findings))
                all_findings.append(d)
            offset += len(header) + len(text) + 2
            if llm:
                llm_all.append(llm)
            results.append(res)
            guesses += [{**t, "qism": qi} for t in res.unverified]
            spans = [all_findings[i]["oraliq_s"] for i in ids if all_findings[i].get("oraliq_s")]
            shown = dict(seg)
            if spans:  # the ad segment shown = the span of its findings' evidence (not "0:00-4:07")
                shown["boshlanish_s"] = max(seg["boshlanish_s"], min(x[0] for x in spans))
                shown["tugash_s"] = min(seg["tugash_s"], max(x[1] for x in spans))
                shown["qism_butun_s"] = [seg["boshlanish_s"], seg["tugash_s"]]
            seg_out.append({**shown, "indeks": qi, "daraja": res.level, "topilmalar": ids,
                            "matn": text[:2000]})
        worst = max(results, key=lambda r: _rank(r.level))
        out = worst.to_dict()
        all_findings.sort(key=lambda f: (f["vaqt_s"] if f["vaqt_s"] is not None else 1e9))
        order = {id(f): k for k, f in enumerate(all_findings)}
        for s in seg_out:  # finding indexes after sorting (ids T1.. are given by the API in this order)
            s["topilmalar"] = sorted(order[id(f)] for f in [x for x in all_findings if x["qism"] == s["indeks"]])
        out["topilmalar"] = all_findings
        out["taxminlar"] = guesses  # unverified LLM findings of every segment (they do not change the level)
        out["matn"] = "\n\n".join(texts)
        out["daraja"] = max((f["daraja"] for f in all_findings), key=_rank, default="YASHIL")
        if no_ads:  # no advertising segment on the timeline; only a ban the rules found (QIZIL) is kept
            seg_out = []
            notes.append("Claude videoda reklama qismini topmadi.")
            if out["daraja"] != "QIZIL":
                out["daraja"], out["topilmalar"], out["sanksiya"] = "YASHIL", [], None
            for f in out["topilmalar"]:
                f["qism"] = None
        seen = {n["id"] + n["matn"] for n in out.get("eslatmalar", [])}
        for r in results:
            for n in r.to_dict().get("eslatmalar", []):
                if n["id"] + n["matn"] not in seen:
                    out["eslatmalar"].append(n)
                    seen.add(n["id"] + n["matn"])
        for text in notes:
            out["eslatmalar"].append({"id": "N-VIDEO", "nomi": "Video", "matn": text, "iqtiboslar": [], "parchalar": []})
        out["_qismlar"] = seg_out
        if llm_all:
            out["_llm"] = {"chaqiruvlar": sum(x.get("chaqiruvlar", 0) for x in llm_all),
                           "kirish_tokenlar": sum(x.get("kirish_tokenlar", 0) for x in llm_all),
                           "chiqish_tokenlar": sum(x.get("chiqish_tokenlar", 0) for x in llm_all),
                           "narx_usd": round(sum(x.get("narx_usd", 0.0) for x in llm_all), 5),
                           "model": next((x["model"] for x in llm_all if x.get("model")), None),
                           "qismlar": llm_all}
        return out
