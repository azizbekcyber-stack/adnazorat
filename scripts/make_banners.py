"""Synthetic ad banners for OCR smoke tests (until real screenshots arrive in data/golden/skrinshotlar/).

    py scripts/make_banners.py <out_dir>

Each banner: a big headline, normal lines and optionally one line of small print. Text is rendered
with a Windows font that has Uzbek Cyrillic letters (Segoe UI / Arial).
"""
from __future__ import annotations

import sys
from pathlib import Path

FONT_CANDIDATES = [
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",  # macOS
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]

# name -> (lines as (text, font_size)), background, foreground
BANNERS: dict[str, tuple[list[tuple[str, int]], tuple[int, int, int], tuple[int, int, int]]] = {
    "valyuta_uz": ([("iPhone 15 Pro", 64), ("atigi 899$!", 72), ("Faqat bugun -50%", 44),
                    ("Toshkentdagi eng arzon narx", 36)], (255, 255, 255), (20, 20, 20)),
    "bfq_kirill": ([("Бу капсулалар", 56), ("қандли диабетни", 56), ("2 ҳафтада даволайди!", 56),
                    ("100% табиий", 40)], (240, 250, 240), (10, 60, 10)),
    "qimor_ru": ([("Ставки на спорт", 60), ("1XBET", 90), ("бонус 100% на первый депозит", 36)],
                 (15, 30, 60), (255, 255, 255)),
    "kredit_mayda": ([("Kredit 0%*", 80), ("5 daqiqada kartangizga!", 44),
                      ("*yillik 56% stavka, 24 oy, qo'shimcha komissiya 3%", 14)], (255, 250, 230), (30, 30, 30)),
    "toza": ([("Yangi kolleksiya", 60), ("Ko'ylaklar 250 000 so'mdan", 44), ("Manzil: Chilonzor 5", 32)],
             (250, 250, 255), (20, 20, 60)),
    # 6-m. 4-band: the Russian translation is as large as the Uzbek text (outdoor ad -> R-TIL SARIQ)
    "tarjima_teng": ([("Og'riqdan kuchliroq", 56), ("Сильнее боли", 56), ("Tish og'rig'ida tez yordam", 40),
                      ("Быстрая помощь при зубной боли", 40)], (255, 255, 255), (120, 0, 0)),
    # the translation is smaller: compliant
    "tarjima_kichik": ([("Yangi kolleksiya do'konlarimizda", 56), ("Новая коллекция в наших магазинах", 30),
                        ("Barcha ko'ylaklar arzon narxlarda", 48), ("Все платья по низким ценам", 26)],
                       (255, 255, 255), (20, 20, 60)),
    # promotion end date (R-AKSIYA-MUDDAT; the test writes the photo date into EXIF)
    "aksiya_muddat": ([("Aksiya 30.11.2026 gacha!", 64), ("Barcha tariflarga 50% chegirma", 44)],
                      (255, 255, 255), (0, 70, 140)),
    # BFQ without the "dori vositasi emas" warning, but with small print where it might be
    "bfq_mayda": ([("Kollagen kapsulalari", 64), ("teri va bo'g'imlar uchun", 44), ("Narxi 250 000 so'm", 44),
                   ("Ishlab chiqaruvchi: Vitamin Lab MChJ, Toshkent sh., Chilonzor 5", 14)],
                  (255, 255, 255), (30, 30, 30)),
}


def find_font() -> str:
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return f
    raise FileNotFoundError("shrift topilmadi: " + ", ".join(FONT_CANDIDATES))


def render(lines: list[tuple[str, int]], bg, fg, font_path: str | None = None, width: int = 1080):
    from PIL import Image, ImageDraw, ImageFont

    font_path = font_path or find_font()
    pad = 40
    fonts = [ImageFont.truetype(font_path, size) for _, size in lines]
    heights = [f.getbbox(t)[3] - f.getbbox(t)[1] for (t, _), f in zip(lines, fonts)]
    height = pad * 2 + sum(heights) + 28 * (len(lines) - 1)
    img = Image.new("RGB", (width, max(height, 200)), bg)
    d = ImageDraw.Draw(img)
    y = pad
    for (text, _), f, h in zip(lines, fonts, heights):
        top = f.getbbox(text)[1]
        d.text((pad, y - top), text, font=f, fill=fg)
        y += h + 28
    return img


def make_video(path: str | Path, seconds: float = 6.0, fps: int = 10, change_at: float = 3.0) -> Path:
    """Synthetic ad video (mp4v): 0..change_at s a vape ad with a price; then fake urgency on another background.
    Used by tests/test_video.py and scripts/make_sample_output.py."""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(find_font(), 44)
    path = Path(path)
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (640, 360))
    for i in range(int(seconds * fps)):
        t = i / fps
        img = Image.new("RGB", (640, 360), (250, 250, 250) if t < change_at else (230, 240, 255))
        d = ImageDraw.Draw(img)
        d.text((30, 120), "Elf Bar 5000 vape, 150 000 so'm" if t < change_at else "Faqat bugun! Shoshiling!",
               font=font, fill=(10, 10, 10))
        w.write(cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR))
    w.release()
    return path


def make_all(out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    font = find_font()
    paths = {}
    for name, (lines, bg, fg) in BANNERS.items():
        p = out / f"{name}.png"
        render(lines, bg, fg, font).save(p)
        paths[name] = p
    return paths


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "banners_out"
    for name, path in make_all(target).items():
        print(name, path)
