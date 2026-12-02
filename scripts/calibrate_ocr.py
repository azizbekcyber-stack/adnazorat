"""OCR calibration on DEV data only (never on the C/B test sets; leader).

1. `sintetik`: Telegram-like 800 px images with small print whose text is known (warnings and credit terms in
   Uzbek Latin, Uzbek Cyrillic and Russian; several font sizes and JPEG qualities). For every small line the OCR
   confidence is compared with the real error (CER). The "reliably read" threshold is the lowest confidence
   above which at least 95% of lines are read with CER <= 0.10. It is used for the small-print rule on digital
   images (app/ocr.py RELIABLE_SCORE): a missing warning stays QIZIL only if every small block was read reliably.
2. `rasmlar <papka> [--csv fayl.csv]`: OCR statistics on a folder of dev images (Telegram dev images, or the team's
   dev photos in data/raw/bannerlar/dev/<sana>/). With a CSV (columns `fayl`, `matn`) also CER and word recall.
   Downloaded files are read, so run with -I:

    .venv\\Scripts\\python -I scripts/calibrate_ocr.py sintetik
    .venv\\Scripts\\python -I scripts/calibrate_ocr.py rasmlar data/train/raw/rasmlar
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SMALL_TEXTS = [
    "Dori vositasi emas. Qo'llashdan oldin shifokor bilan maslahatlashing.",
    "Qarshi ko'rsatmalar mavjud. Yo'riqnoma bilan tanishib chiqing.",
    "Biologik faol qo'shimcha. Dori vositasi emas.",
    "Дори воситаси эмас. Мутахассис билан маслаҳатлашинг.",
    "Қарши кўрсатмалар мавжуд. Йўриқнома билан танишинг.",
    "Не является лекарственным средством.",
    "Имеются противопоказания. Проконсультируйтесь со специалистом.",
    "*Aksiya shartlari: 01.12.2026 dan 31.12.2026 gacha, batafsil saytda.",
    "Yillik foiz stavkasi 28%, muddati 36 oy. Litsenziya № 123.",
    "Sarmoya yo'qotilishi mumkin. Daromad kafolatlanmaydi.",
    "Voyaga yetmaganlar lotereyada ishtirok etmaydi.",
    "*Условия акции и подробности на сайте. Срок до 31.12.2026.",
]
HEADLINES = ["Yangi kolleksiya", "Kuchli immunitet", "Kredit 5 daqiqada", "Katta chegirmalar", "Новая коллекция",
             "Sog'lom bo'g'imlar", "Тез ёрдам"]
BODY = ["Buyurtma: @shop_bot", "Narxi 250 000 so'm", "Yetkazib berish bepul", "Toshkent bo'ylab",
        "Доставка по Ташкенту", "Manzil: Chilonzor 5"]
SIZES = [7, 8, 9, 10, 11, 12, 13, 14, 16, 18]
RELIABLE_CER = 0.10
TARGET_PRECISION = 0.95


def _norm(t: str) -> str:
    import unicodedata

    from app.normalize import unify_apostrophes

    return " ".join(unify_apostrophes(unicodedata.normalize("NFC", t)).lower().split())


def cer(gold: str, pred: str) -> float:
    from rapidfuzz.distance import Levenshtein

    g, p = _norm(gold), _norm(pred)
    return Levenshtein.distance(g, p) / max(1, len(g))


def make_image(rng: random.Random, font_path: str):
    """-> (PIL image as JPEG bytes, [(small text, y0, y1)])"""
    from PIL import Image, ImageDraw, ImageFont

    from PIL import ImageFilter

    w = 800
    low_contrast = rng.random() < 0.3  # grey print on a tinted background, common in ad footers
    bg = tuple(rng.randint(225, 255) for _ in range(3)) if not low_contrast else tuple(rng.randint(150, 200) for _ in range(3))
    fg = tuple(rng.randint(0, 60) for _ in range(3)) if not low_contrast else tuple(rng.randint(70, 110) for _ in range(3))
    img = Image.new("RGB", (w, 800), bg)
    d = ImageDraw.Draw(img)
    y = 40
    for text, size in [(rng.choice(HEADLINES), rng.choice([52, 60, 68])), (rng.choice(BODY), rng.choice([30, 34])),
                       (rng.choice(BODY), rng.choice([28, 32]))]:
        f = ImageFont.truetype(font_path, size)
        d.text((40, y), text, font=f, fill=fg)
        y += int(size * 1.6)
    small = []
    y = max(y + 60, 560)
    for _ in range(rng.choice([2, 3])):
        text = rng.choice(SMALL_TEXTS)
        size = rng.choice(SIZES)
        f = ImageFont.truetype(font_path, size)
        while f.getlength(text) > w - 60 and len(text) > 20:
            text = text[: int(len(text) * 0.85)].rstrip(" ,.")
        d.text((30, y), text, font=f, fill=fg)
        small.append((text, y, y + size * 1.3))
        y += int(size * 2.2)
    scale = rng.choice([1.0, 1.0, 0.7, 0.5, 0.4])  # Telegram previews and thumbnails (C-set has 320x180 images)
    if rng.random() < 0.25:
        img = img.filter(ImageFilter.GaussianBlur(0.8))
    if scale != 1.0:
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
        small = [(t, y0 * scale, y1 * scale) for t, y0, y1 in small]
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=rng.choice([60, 70, 80, 90]))
    return buf.getvalue(), [(t, y0, y1, scale) for t, y0, y1 in small]


def cmd_sintetik(args) -> int:
    from importlib.util import module_from_spec, spec_from_file_location

    from app.ocr import get_ocr

    spec = spec_from_file_location("make_banners", ROOT / "scripts" / "make_banners.py")
    mb = module_from_spec(spec)
    spec.loader.exec_module(mb)
    font = mb.find_font()
    regular = font.replace("segoeuib", "segoeui").replace("arialbd", "arial")
    rng = random.Random(args.seed)
    ocr = get_ocr()
    rows = []  # (size, score or None, cer)
    with tempfile.TemporaryDirectory() as d:
        for i in range(args.n):
            data, small = make_image(rng, regular if Path(regular).exists() else font)
            path = Path(d) / f"s{i}.jpg"
            path.write_bytes(data)
            o = ocr(path)
            for text, y0, y1, scale in small:
                best = None
                for line in o.lines:
                    _, ly0, _, ly1 = line.bbox
                    overlap = min(y1, ly1) - max(y0, ly0)
                    if overlap > 0 and (best is None or overlap > best[0]):
                        best = (overlap, line)
                size = round((y1 - y0) / 1.3 / scale)
                if best is None:
                    rows.append((size, None, 1.0))
                else:
                    rows.append((size, best[1].score, cer(text, best[1].text)))
    read = [(s, sc, c) for s, sc, c in rows if sc is not None]
    print(f"{args.n} rasm, {len(rows)} mayda satr, o'qilmagan (qutisi topilmagan yoki ishonch < 0,5): "
          f"{len(rows) - len(read)}")
    print("Ishonch oralig'i -> satrlar, o'rtacha CER, CER <= 0,10 ulushi:")
    for lo, hi in [(0.5, 0.7), (0.7, 0.8), (0.8, 0.85), (0.85, 0.9), (0.9, 0.93), (0.93, 0.96), (0.96, 1.01)]:
        b = [c for _, sc, c in read if lo <= sc < hi]
        if b:
            print(f"  [{lo:.2f}, {min(hi, 1.0):.2f}): {len(b):>3}  CER {statistics.mean(b):.3f}  "
                  f"ishonchli {sum(c <= RELIABLE_CER for c in b) / len(b):.0%}")
    print("Shrift o'lchami (kichraytirishdan oldin) -> o'qilmagan, o'rtacha CER:")
    for size in SIZES:
        b = [(sc, c) for s, sc, c in rows if s == size]
        if b:
            print(f"  {size:>2} px: {len(b):>3} satr, o'qilmagan {sum(sc is None for sc, _ in b)}, "
                  f"CER {statistics.mean(c for _, c in b):.3f}")
    best_t = None
    for t100 in range(50, 99):
        t = t100 / 100
        above = [c for _, sc, c in read if sc >= t]
        if len(above) >= 10 and sum(c <= RELIABLE_CER for c in above) / len(above) >= TARGET_PRECISION:
            best_t = t
            break
    if best_t is None:
        print("Tavsiya: chegara topilmadi (ishonch bali ishonchli o'qishni ajratmaydi)")
    else:
        above = [c for _, sc, c in read if sc >= best_t]
        print(f"TAVSIYA: RELIABLE_SCORE = {best_t:.2f} (shundan yuqori {len(above)} satrning "
              f"{sum(c <= RELIABLE_CER for c in above) / len(above):.0%} i CER <= {RELIABLE_CER})")
    out = ROOT / "models" / "ocr_kalibrlash.json"
    out.write_text(json.dumps({"n_rasm": args.n, "seed": args.seed, "satrlar": len(rows),
                               "tavsiya_reliable_score": best_t, "cer_chegara": RELIABLE_CER,
                               "aniqlik_maqsad": TARGET_PRECISION,
                               "qatorlar": [{"olcham": s, "ishonch": sc, "cer": round(c, 3)} for s, sc, c in rows]},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Batafsil: {out}")
    return 0


def cmd_rasmlar(args) -> int:
    from app.ocr import get_ocr

    folder = Path(args.papka)
    files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
    gold = {}
    if args.csv:
        with open(args.csv, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                gold[row.get("fayl") or row.get("skrinshot_fayl") or ""] = row.get("matn") or ""
    ocr = get_ocr()
    scores, small_total, unread_total, times, q = [], 0, 0, [], []
    for p in files:
        t0 = time.perf_counter()
        o = ocr(p)
        times.append((time.perf_counter() - t0) * 1000)
        scores += [line.score for line in o.lines]
        small_total += o.small_blocks()
        unread_total += len(o.unread_heights)
        if p.name in gold:
            from rapidfuzz.distance import Levenshtein  # noqa: F401 - imported for cer()

            q.append(cer(gold[p.name], o.text))
        print(f"  {p.name}: {o.width}x{o.height}, {len(o.lines)} satr, o'qilmagan {len(o.unread_heights)}, "
              f"mayda {o.small_blocks()}, {times[-1]:.0f} ms")
    if not files:
        print(f"Rasm topilmadi: {folder}")
        return 1
    print(f"{len(files)} rasm; satr ishonchi median {statistics.median(scores):.3f}, "
          f"< 0,85: {sum(s < 0.85 for s in scores) / max(1, len(scores)):.0%}; mayda bloklar {small_total}; "
          f"o'qilmagan bloklar {unread_total}; vaqt o'rtacha {statistics.mean(times):.0f} ms")
    if q:
        print(f"CER (CSV bo'yicha, n={len(q)}): o'rtacha {statistics.mean(q):.3f}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OCR kalibrlash (faqat dev ma'lumot)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sintetik")
    s.add_argument("--n", type=int, default=60)
    s.add_argument("--seed", type=int, default=7)
    r = sub.add_parser("rasmlar")
    r.add_argument("papka")
    r.add_argument("--csv", help="fayl,matn ustunli CSV (ixtiyoriy)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return {"sintetik": cmd_sintetik, "rasmlar": cmd_rasmlar}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
