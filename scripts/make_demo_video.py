"""Synthetic demo videos for the video pipeline (app/video_ads.py): macOS `say` speech (Milena, ru) + Pillow frames +
ffmpeg (subprocess). The transcript is the exact text given to `say`, timed by measuring each piece.

    .venv/bin/python -I scripts/make_demo_video.py <ish_papka> data/demo
"""
import hashlib, json, subprocess, sys
from pathlib import Path

W = Path(sys.argv[1]); OUT = Path(sys.argv[2])
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
FF = "/opt/homebrew/bin/ffmpeg"; FP = "/opt/homebrew/bin/ffprobe"

DEMOS = {
    "demo_vlog_bukmeker": [
        ("Всем привет! Сегодня мы едем в горы, погода отличная.", None, "0x2e7d32"),
        ("Кстати, делайте ставки на спорт в букмекерской конторе ДемоБет. Бонус сто процентов на первый депозит по промокоду ГОРЫ. Ссылка в описании.",
         "DEMOBET  бонус 100%  промокод GORY", "0x1a237e"),
        ("А теперь продолжаем наш путь. Не забудьте подписаться на канал.", None, "0x2e7d32"),
    ],
    "demo_kredit_rolik": [
        ("Реклама.", "РЕКЛАМА", "0x37474f"),
        ("Кредит за пять минут прямо на карту! Самые низкие проценты в Узбекистане.", "Кредит 0%*  за 5 минут", "0xb71c1c"),
        ("Без справок и поручителей. Звоните сейчас!", "Самые низкие проценты!", "0xb71c1c"),
    ],
}

def dur(p):
    return float(subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True, check=True).stdout.strip())

for name, pieces in DEMOS.items():
    t, segs, auds, parts = 0.0, [], [], []
    for i, (text, screen, color) in enumerate(pieces):
        a = W / f"{name}_{i}.aiff"
        subprocess.run(["say", "-v", "Milena", "-o", str(a), text], check=True)
        d = dur(a) + 0.6  # a short pause after each phrase
        segs.append({"boshlanish": round(t, 2), "tugash": round(t + d - 0.6, 2), "matn": text})
        parts.append((t, t + d, screen, color))
        auds.append((a, d)); t += d
    total = t
    # audio: each piece padded to its slot, concatenated
    inputs, filt = [], []
    for k, (a, d) in enumerate(auds):
        inputs += ["-i", str(a)]
        filt.append(f"[{k}:a]aresample=44100,apad=whole_dur={d:.3f}[a{k}]")
    filt.append("".join(f"[a{k}]" for k in range(len(auds))) + f"concat=n={len(auds)}:v=0:a=1[aout]")
    # video: one still image per piece (Pillow), shown for that piece's duration
    from PIL import Image, ImageDraw, ImageFont
    vin, vfilt = [], []
    for k, (a0, a1, screen, color) in enumerate(parts):
        img = Image.new("RGB", (1280, 720), "#" + color[2:])
        d = ImageDraw.Draw(img)
        if screen:
            f = ImageFont.truetype(FONT, 64)
            w = d.textlength(screen, font=f)
            d.text(((1280 - w) / 2, 320), screen, font=f, fill="white")
        png = W / f"{name}_{k}.png"; img.save(png)
        vin += ["-loop", "1", "-framerate", "25", "-t", f"{a1 - a0:.3f}", "-i", str(png)]
    n = len(auds)
    for k in range(len(parts)):
        vfilt.append(f"[{n + k}:v]format=yuv420p,setsar=1[v{k}]")
    vfilt.append("".join(f"[v{k}]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[vout]")
    out = OUT / f"{name}.mp4"
    cmd = [FF, "-y", "-v", "error"] + inputs + vin + [
        "-filter_complex", ";".join(filt + vfilt),
        "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-800:]); sys.exit(1)
    sha = hashlib.sha256(out.read_bytes()).hexdigest()
    tr = {"sha256": sha, "til": "ru",
          "izoh": "Sun'iy demo video: nutq macOS `say` (Milena) bilan aytilgan; matn aynan shu, vaqtlar o'lchangan.",
          "segmentlar": segs}
    (OUT / f"{name}.transcript.json").write_text(json.dumps(tr, ensure_ascii=False, indent=1), encoding="utf-8")
    print(name, round(total, 1), "s", sha[:12])
