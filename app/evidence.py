"""Evidence archive of a video alert (dalil paketi): kept even if the post is deleted later.

data/.../dalil/<alert id>/
  klip.mp4            the violation's time range +-PAD_S seconds, cut with FFmpeg (re-encoded: exact borders)
  asl_video.<ext>     the original video, if not larger than DALIL_ASL_MAX_MB (else only its SHA-256 is recorded)
  kadrlar/<t>s.jpg    key frames of the range (the frames the findings point to first)
  transkript.txt      the speech of the range, with times
  caption.txt         the post's caption
  manifest.json       alert, report, platform, channel, post, original link, retrieval time (UTC), the range, the
                      findings and every file's SHA-256 and size
The ZIP for download is built from this folder (manifest included); verify() compares the files with the manifest.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import shutil
import zipfile
from pathlib import Path
from typing import Any

PAD_S = 3.0
MAX_FRAMES = 8
VERSION = 1


def max_original_mb() -> float:
    try:
        return float(os.environ.get("DALIL_ASL_MAX_MB") or 200)
    except ValueError:
        return 200.0


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def violation_intervals(report: dict) -> list[list[float]]:
    """The QIZIL/SARIQ findings' quote intervals (oraliqlar_s; an older report: its oraliq_s), merged. Empty when
    the report has no per-finding times (violation_range's fallbacks then give one range)."""
    from .video_ads import merge_intervals

    found = [f for f in report.get("topilmalar") or [] if f.get("daraja") in ("QIZIL", "SARIQ")]
    spans = [x for f in found for x in (f.get("oraliqlar_s") or ([f["oraliq_s"]] if f.get("oraliq_s") else []))]
    return merge_intervals(spans) if spans else []


def violation_range(report: dict) -> tuple[float, float] | None:
    """The time range of the QIZIL/SARIQ findings' own evidence (finding oraliq_s; else the ad segments that hold
    findings; else the findings' times +-5 s; a likely hidden ad: its signals' frame and speech times). None: no
    video finding."""
    v = report.get("video") or {}
    length = float(v.get("davomiylik_s") or 0.0)
    found = [f for f in report.get("topilmalar") or [] if f.get("daraja") in ("QIZIL", "SARIQ")]
    spans = [f["oraliq_s"] for f in found if f.get("oraliq_s")]
    if not spans:
        spans = [[q["boshlanish_s"], q["tugash_s"]] for q in v.get("reklama_qismlari") or [] if q.get("topilmalar")]
    if not spans:
        spans = [[max(0.0, f["vaqt_s"] - 5), f["vaqt_s"] + 5] for f in found if f.get("vaqt_s") is not None]
    native = report.get("yashirin_reklama") or {}
    if not spans and native.get("xulosa"):  # a likely hidden ad: the times of its verified signals' evidence
        times = [d["vaqt_s"] for s in native.get("belgilar") or [] if s.get("bor") for d in s.get("dalil") or []
                 if d.get("vaqt_s") is not None]
        spans = [[min(times), max(times) + 5.0]] if times else ([[0.0, length]] if length else [])
    if not spans:
        return None
    a, b = min(s[0] for s in spans), max(s[1] for s in spans)
    if length:
        b = min(b, length)
    return round(a, 2), round(max(b, a + 0.5), 2)


def source_video(svc: Any, report: dict) -> Path | None:
    d = report.get("dalil") or {}
    p = svc.data_dir / "uploads" / d["fayl"] if d.get("fayl") else None
    return p if p is not None and p.exists() else None


def cut_clip(src: Path, out: Path, a: float, b: float) -> None:
    """[a, b] of src -> out (H.264 + AAC, re-encoded so that the borders are exact)."""
    from .video_ads import _bin, _run

    r = _run([_bin("ffmpeg"), "-y", "-v", "error", "-ss", f"{a:.2f}", "-i", str(src), "-t", f"{b - a:.2f}",
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac",
              "-movflags", "+faststart", str(out)], 300)
    if r.returncode != 0 or not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"klip kesilmadi: {(r.stderr or b'')[-300:].decode(errors='replace')}")


def build(svc: Any, alert: dict, report: dict, root: Path) -> dict:
    """Build (or rebuild) the evidence package of a video alert. -> the manifest."""
    src = source_video(svc, report)
    rng = violation_range(report)
    if src is None or rng is None:
        raise ValueError("Dalil paketi faqat video topilmasi bor bildirishnoma uchun (video fayl yo'q)")
    v = report.get("video") or {}
    length = float(v.get("davomiylik_s") or 0.0)
    a, b = rng
    ca, cb = max(0.0, a - PAD_S), (min(length, b + PAD_S) if length else b + PAD_S)
    out = root / alert["id"]
    tmp = root / f".{alert['id']}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "kadrlar").mkdir(parents=True)
    cut_clip(src, tmp / "klip.mp4", ca, cb)

    size = src.stat().st_size
    original = {"nom": src.name, "sha256": sha256_file(src), "bayt": size,
                "saqlandi": size <= max_original_mb() * 1024 * 1024}
    if (report.get("dalil") or {}).get("qayta_oralgan"):  # a browser recording rewrapped by FFmpeg (no re-encoding)
        original["qayta_oralgan"] = report["dalil"]["qayta_oralgan"]
    if original["saqlandi"]:
        shutil.copyfile(src, tmp / f"asl_video{src.suffix}")
    else:
        original["izoh"] = f"{max_original_mb():g} MB dan katta: faqat xeshi yozildi (DALIL_ASL_MAX_MB)"

    fdir = svc.data_dir / "uploads" / f"{(report.get('dalil') or {}).get('sha256')}_kadrlar"
    wanted = sorted({k["indeks"] for f in report.get("topilmalar") or [] for k in f.get("kadrlar") or []})
    frames = [k for k in v.get("kadrlar") or [] if ca <= k["vaqt_s"] <= cb]
    frames.sort(key=lambda k: (k["indeks"] not in wanted, k["vaqt_s"]))
    for k in sorted(frames[:MAX_FRAMES], key=lambda k: k["vaqt_s"]):
        p = fdir / f"{k['indeks']}.jpg"
        if p.exists():
            shutil.copyfile(p, tmp / "kadrlar" / f"{k['vaqt_s']:07.2f}s.jpg")

    segs = [s for s in ((v.get("nutq") or {}).get("segmentlar") or []) if s["tugash"] > ca and s["boshlanish"] < cb]
    (tmp / "transkript.txt").write_text(
        "".join(f"[{s['boshlanish']:.1f}-{s['tugash']:.1f} s] {s['matn']}\n" for s in segs) or "(nutq yo'q)\n",
        encoding="utf-8")
    d = report.get("dalil") or {}
    (tmp / "caption.txt").write_text((d.get("izoh_matn") or "") + "\n", encoding="utf-8")

    files = [{"nom": p.relative_to(tmp).as_posix(), "sha256": sha256_file(p), "bayt": p.stat().st_size}
             for p in sorted(tmp.rglob("*")) if p.is_file()]
    manifest = {
        "versiya": VERSION, "bildirishnoma": alert["id"], "hisobot": report.get("id"),
        "platforma": alert.get("platforma"), "kanal": alert.get("kanal"), "post_id": str(alert.get("post_id")),
        "asl_havola": d.get("havola") or (alert.get("material") or {}).get("havola"),
        "post_sanasi": alert.get("post_sanasi") or d.get("post_sanasi"),
        "olingan_vaqt_utc": d.get("olingan_vaqt"), "paket_yaratildi_utc": _now(),
        "oraliq_s": [a, b], "oraliqlar_s": violation_intervals(report) or [[a, b]],
        "klip_oraliq_s": [round(ca, 2), round(cb, 2)], "chet_s": PAD_S,
        "toifa": alert.get("toifa"),
        "topilmalar": [{"qoida_id": f["qoida_id"], "daraja": f["daraja"], "moddalar": f.get("moddalar"),
                        "oraliq_s": f.get("oraliq_s"), "oraliqlar_s": f.get("oraliqlar_s"), "vaqt_s": f.get("vaqt_s")}
                       for f in report.get("topilmalar") or [] if f.get("daraja") in ("QIZIL", "SARIQ")],
        "asl_video": original, "fayllar": files,
    }
    (tmp / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(out, ignore_errors=True)
    tmp.rename(out)
    return manifest


def manifest_of(root: Path, aid: str) -> dict | None:
    p = root / aid / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def verify(root: Path, aid: str) -> list[str]:
    """Problems: a file missing or its SHA-256 differs from the manifest. [] = the package is intact."""
    m = manifest_of(root, aid)
    if m is None:
        return ["manifest.json yo'q"]
    out = []
    for f in m["fayllar"]:
        p = root / aid / f["nom"]
        if not p.exists():
            out.append(f"{f['nom']}: fayl yo'q")
        elif sha256_file(p) != f["sha256"]:
            out.append(f"{f['nom']}: SHA-256 mos emas")
    return out


def zip_bytes(root: Path, aid: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted((root / aid).rglob("*")):
            if p.is_file():
                z.write(p, f"dalil_{aid}/{p.relative_to(root / aid).as_posix()}")
    return buf.getvalue()


def summary(m: dict | None) -> dict | None:
    """What the alert card shows: the range, the files with their hashes, the original's state."""
    if not m:
        return None
    return {"oraliq_s": m["oraliq_s"], "oraliqlar_s": m.get("oraliqlar_s") or [m["oraliq_s"]], "klip_oraliq_s": m["klip_oraliq_s"], "yaratildi": m["paket_yaratildi_utc"],
            "olingan_vaqt_utc": m.get("olingan_vaqt_utc"), "asl_video": m["asl_video"],
            "fayllar": [{"nom": f["nom"], "sha256": f["sha256"], "bayt": f["bayt"]} for f in m["fayllar"]]}
