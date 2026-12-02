"""OCR upgrade test (docs/11 "OCR yangilash sinovi") - DEV PHOTOS ONLY.

Compares detectors (PP-OCRv5 mobile = current, PP-OCRv5 server, PP-OCRv6 small/medium), Latin recognisers
(PP-OCRv5 latin mobile = current, PP-OCRv6 small/medium) and tiling of large photos, on the team's dev photos
(data/raw/bannerlar/dev/<sana>/). The C and B test sets are refused: tuning on them would spoil the measurement.

Criteria: CER and word recall against a transcription CSV (columns `fayl`, `matn`; optional), time per photo
(limit 5 s). Without a CSV only time and line statistics are reported. Only metrics are saved (no texts):
models/ocr_tajriba.json. Model downloads happen on the first run (RapidOCR, SHA256-checked).

    .venv\\Scripts\\python -I scripts/ocr_tajriba.py data/raw/bannerlar/dev/fotolar --csv dev_matn.csv
    .venv\\Scripts\\python -I scripts/ocr_tajriba.py <papka> --configs hozirgi,det_v6_small --threads 8
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CYR = ("PP-OCRv5", "mobile", "cyrillic")
CONFIGS: dict[str, dict] = {
    "hozirgi": {},
    "det_v5_server": {"det": ("PP-OCRv5", "server")},
    "det_v6_small": {"det": ("PP-OCRv6", "small")},
    "det_v6_medium": {"det": ("PP-OCRv6", "medium")},
    "rec_v6_small": {"rec": {"latin": ("PP-OCRv6", "small", "en"), "cyrillic": CYR}},
    "rec_v6_medium": {"rec": {"latin": ("PP-OCRv6", "medium", "en"), "cyrillic": CYR}},
    "tiling_1280": {"tiling": True, "tile_size": 1280},
    "tiling_2048": {"tiling": True, "tile_size": 2048},
    # our own pipeline fixes, found on the dev photos: tilted rows and the Latin/Cyrillic choice
    "qiyalik": {"deskew": True},
    "skript": {"script_rule": True},
    "tuzatilgan": {"deskew": True, "script_rule": True},
    "tuzatilgan_det_v6_small": {"deskew": True, "script_rule": True, "det": ("PP-OCRv6", "small")},
    "tuzatilgan_det_v6_medium": {"deskew": True, "script_rule": True, "det": ("PP-OCRv6", "medium")},
    "tuzatilgan_rec_v6_small": {"deskew": True, "script_rule": True,
                                "rec": {"latin": ("PP-OCRv6", "small", "en"), "cyrillic": CYR}},
}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
TEST_NAME = re.compile(r"^[BC]\d{3}\.", re.I)
# Internet PNG banners (data/raw/bannerlar/internet/, kech/image_*.png): test candidates (docs/11)
CANDIDATE_NAME = re.compile(r"^image_\d{4}-\d{2}-\d{2}_", re.I)


def refuse_test_sets(folder: Path, files: list[Path]) -> str | None:
    parts = {p.lower() for p in folder.resolve().parts}
    if "golden" in parts or "skrinshotlar" in parts:
        return "data/golden: test to'plami"
    if folder.resolve() == (ROOT / "data" / "raw" / "bannerlar" / "asl").resolve():
        return "B-to'plamning asl fotolari"
    if any(p.startswith("internet") for p in parts):
        return "internetdan olingan bannerlar: test nomzodlari"
    bad = [f.name for f in files if TEST_NAME.match(f.name) or CANDIDATE_NAME.match(f.name)]
    if bad:
        return f"test to'plami yoki test nomzodi fayllari: {', '.join(bad[:5])}"
    return None


def quality(gold: str, text: str) -> dict:
    import unicodedata

    from rapidfuzz.distance import Levenshtein

    from app.normalize import unify_apostrophes

    def norm(t: str) -> str:
        return " ".join(unify_apostrophes(unicodedata.normalize("NFC", t or "")).lower().split())

    g, o = norm(gold), norm(text)
    gw = [w for w in re.findall(r"[\w']+", g) if len(w) >= 2]
    ow = {}
    for w in re.findall(r"[\w']+", o):
        ow[w] = ow.get(w, 0) + 1
    found = 0
    for w in gw:
        if ow.get(w, 0) > 0:
            ow[w] -= 1
            found += 1
    return {"cer": Levenshtein.distance(g, o) / max(1, len(g)), "soz_recall": found / max(1, len(gw))}


def main(argv: list[str] | None = None) -> int:
    import os

    ap = argparse.ArgumentParser(description="OCR yangilash sinovi (faqat dev fotolar)")
    ap.add_argument("papka")
    ap.add_argument("--csv", help="transkripsiya: fayl, matn ustunlari (ixtiyoriy)")
    ap.add_argument("--configs", default=",".join(CONFIGS), help="vergul bilan: " + ", ".join(CONFIGS))
    ap.add_argument("--threads", type=int, help="onnxruntime oqimlari (standart AI17_OCR_THREADS yoki 4)")
    ap.add_argument("--limit-s", type=float, default=5.0, help="bitta foto uchun vaqt chegarasi")
    ap.add_argument("--out", default=str(ROOT / "models" / "ocr_tajriba.json"))
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.threads:
        os.environ["AI17_OCR_THREADS"] = str(args.threads)

    folder = Path(args.papka)
    files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_EXT)
    if not files:
        print(f"Rasm topilmadi: {folder}")
        return 1
    why = refuse_test_sets(folder, files)
    if why:
        print(f"RAD ETILDI: {why}. OCR faqat dev fotolarda sozlanadi (docs/11).")
        return 2
    gold = {}
    if args.csv:
        with open(args.csv, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                name = (row.get("fayl") or row.get("skrinshot_fayl") or "").strip()
                if name:
                    gold[Path(name).name] = row.get("matn") or ""
    from app.ocr import OcrEngine

    names = [c.strip() for c in args.configs.split(",") if c.strip()]
    unknown = [n for n in names if n not in CONFIGS]
    if unknown:
        print(f"Noma'lum variant: {unknown}")
        return 1
    print(f"{len(files)} ta dev foto, transkripsiya: {len(gold)} ta; oqimlar: {os.environ.get('AI17_OCR_THREADS', '4')}")
    report = {"papka": str(folder), "fotolar": len(files), "transkripsiya": len(gold),
              "oqimlar": int(os.environ.get("AI17_OCR_THREADS", "4")), "chegara_s": args.limit_s, "variantlar": {}}
    for name in names:
        engine = OcrEngine(**CONFIGS[name])
        engine(files[0])  # warm-up: model download and session start are not timed
        rows = []
        for f in files:
            t0 = time.perf_counter()
            o = engine(f)
            sec = time.perf_counter() - t0
            row = {"fayl": f.name, "vaqt_s": round(sec, 2), "satrlar": len(o.lines),
                   "oqilmagan": len(o.unread_heights), "mayda": len(o.small_lines()),
                   "ishonch_median": round(statistics.median([l.score for l in o.lines]), 3) if o.lines else None}
            if f.name in gold:
                row.update({k: round(v, 3) for k, v in quality(gold[f.name], o.text).items()})
            rows.append(row)
        times = [r["vaqt_s"] for r in rows]
        summary = {"vaqt_ortacha_s": round(statistics.mean(times), 2), "vaqt_max_s": max(times),
                   "chegarada": round(sum(t <= args.limit_s for t in times) / len(times), 2),
                   "satrlar_ortacha": round(statistics.mean(r["satrlar"] for r in rows), 1)}
        q = [r for r in rows if "cer" in r]
        if q:
            summary["cer_ortacha"] = round(statistics.mean(r["cer"] for r in q), 3)
            summary["soz_recall_ortacha"] = round(statistics.mean(r["soz_recall"] for r in q), 3)
        report["variantlar"][name] = {"sozlama": {k: (list(v) if isinstance(v, tuple) else v)
                                                  for k, v in CONFIGS[name].items()},
                                      "natija": summary, "fotolar": rows}
        flag = "" if summary["vaqt_max_s"] <= args.limit_s else "  (chegaradan oshadi)"
        extra = (f"  CER {summary['cer_ortacha']}, so'z recall {summary['soz_recall_ortacha']}"
                 if "cer_ortacha" in summary else "")
        print(f"{name:15} o'rtacha {summary['vaqt_ortacha_s']} s, max {summary['vaqt_max_s']} s, "
              f"satr {summary['satrlar_ortacha']}{extra}{flag}")
    out = Path(args.out)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Hisobot: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
