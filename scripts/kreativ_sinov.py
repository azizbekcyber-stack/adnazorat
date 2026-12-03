"""Creative fingerprint test: variants of one real ad must fall into one creative, other videos must not.

    python -I scripts/kreativ_sinov.py [--hisobot 2c26d478fedf] [--boshqa 10]

Variants made with FFmpeg from the stored original: 720p, 5% crop, re-encode, a watermark in the corner, the first
2 s cut, no sound. Speech of each variant with sound is transcribed again (the real ASR); frames are hashed from the
variant file. The other videos are the stored uploads of other posts (their stored transcripts). Result: a table
(recall, false matches) and models/kreativ_sinov.json.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DATA = ROOT / "data/train/raw/api"

VARIANTS = [
    ("720p", ["-vf", "scale=-2:720"]),
    ("5% kesilgan", ["-vf", "crop=iw*0.95:ih*0.95"]),
    ("qayta kodlangan", ["-c:v", "libx264", "-crf", "32", "-preset", "veryfast"]),
    ("burchakda watermark", ["-vf", "drawbox=x=iw-iw/4-10:y=10:w=iw/4:h=ih/10:color=white@0.85:t=fill"]),
    ("boshidan 2 s kesilgan", ["-ss", "2"]),
    ("ovozsiz", ["-an"]),
]


def make(src: Path, out: Path, args: list[str]) -> None:
    from app.video_ads import _bin

    pre = args[:2] if args[:1] == ["-ss"] else []
    rest = args[2:] if pre else args
    cmd = [_bin("ffmpeg"), "-y", "-v", "error", *pre, "-i", str(src), *rest]
    if "-c:v" not in rest:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
    if "-an" not in rest:
        cmd += ["-c:a", "aac"]
    subprocess.run([*cmd, str(out)], check=True, timeout=600)


def transcript_of(path: Path) -> dict:
    from app.video_ads import extract_audio, probe, transcribe

    if not probe(path).get("audio", True):
        return {"segmentlar": []}
    wav = path.with_suffix(".wav")
    try:
        extract_audio(path, wav)
    except Exception:  # noqa: BLE001 - no audio stream
        return {"segmentlar": []}
    t = transcribe(wav, "aralash")
    return {"segmentlar": [{"boshlanish": s.get("boshlanish", 0), "tugash": s.get("tugash", 0), "matn": s.get("matn", "")}
                           for s in t.get("segmentlar") or []]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--hisobot", default="2c26d478fedf", help="asl reklama videosining hisoboti")
    ap.add_argument("--boshqa", type=int, default=10)
    ap.add_argument("--json", default=str(ROOT / "models/kreativ_sinov.json"))
    args = ap.parse_args()
    from app.kreativ import fingerprint, match, media_path, thresholds

    base = json.loads((DATA / "reports" / f"{args.hisobot}.json").read_text(encoding="utf-8"))
    src = media_path(DATA, base)
    fp0 = fingerprint(base, src)
    th = thresholds()
    print(f"Asl: {args.hisobot} ({base.get('kanal')}, {base['video']['davomiylik_s']:.0f} s), chegaralar: {th}", flush=True)
    rows = []
    variant_fps = []
    with tempfile.TemporaryDirectory() as d:
        for name, extra in VARIANTS:
            out = Path(d) / f"{len(rows)}.mp4"
            t = time.perf_counter()
            make(src, out, extra)
            fake = {"id": f"v{len(rows)}", "kirish_turi": "video",
                    "video": {"nutq": transcript_of(out), "satrlar": []}}
            fp = fingerprint(fake, out)
            m = match(fp, fp0, th)
            variant_fps.append(fp)
            rows.append({"tur": "variant", "nomi": name, "mos": m["mos"], "sabab": m.get("sabab"),
                         "kadr_juftlari": m.get("izchil_juftlar"), "nutq_jaccard": m.get("nutq_jaccard"),
                         "ms": round((time.perf_counter() - t) * 1000)})
            print(f"  {name:<24} mos={m['mos']!s:<5} {m.get('sabab') or ''} (nutq J={m.get('nutq_jaccard')})",
                  flush=True)
    others, seen = [], {(base.get("dalil") or {}).get("sha256")}
    for p in sorted((DATA / "reports").glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        sha = (r.get("dalil") or {}).get("sha256")
        if r.get("kirish_turi") != "video" or sha in seen or media_path(DATA, r) is None:
            continue
        seen.add(sha)
        others.append(r)
        if len(others) >= args.boshqa:
            break
    group = [fp0, *variant_fps]
    for r in others:
        fp = fingerprint(r, media_path(DATA, r))
        hits = [match(fp, g, th) for g in group]
        bad = [h for h in hits if h["mos"]]
        rows.append({"tur": "boshqa", "nomi": f"{r.get('kanal')} {r['id']}", "mos": bool(bad),
                     "sabab": bad[0]["sabab"] if bad else None,
                     "kadr_juftlari": max(h.get("izchil_juftlar") or 0 for h in hits),
                     "nutq_jaccard": max((h.get("nutq_jaccard") or 0) for h in hits)})
        print(f"  boshqa {r.get('kanal') or '-':<18} {r['id']} mos={bool(bad)} "
              f"(eng ko'p izchil kadr {rows[-1]['kadr_juftlari']}, nutq J {rows[-1]['nutq_jaccard']:.2f})", flush=True)
    v = [r for r in rows if r["tur"] == "variant"]
    o = [r for r in rows if r["tur"] == "boshqa"]
    out = {"asl": args.hisobot, "chegaralar": th, "variantlar": v, "boshqalar": o,
           "recall": f"{sum(r['mos'] for r in v)}/{len(v)}", "yolgon_moslik": f"{sum(r['mos'] for r in o)}/{len(o)}"}
    Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nRecall: {out['recall']} variant bitta kreativga tushdi; yolg'on moslik: {out['yolgon_moslik']}")
    return 0 if sum(r["mos"] for r in v) == len(v) and not any(r["mos"] for r in o) else 1


if __name__ == "__main__":
    raise SystemExit(main())
