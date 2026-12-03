r"""Synthetic TV broadcast for the live TV monitor demo (app/tv.py), Windows only:

    .venv\Scripts\python -I scripts\make_tv_demo.py <ish_papka> data\demo\tv_efir_demo.mp4

Looks like a real channel: channel bug, LIVE badge, news lower third + ticker,
beer and energy-drink commercials with moving product shots, a travel programme. Invented brands, SAPI speech."""
import math
import os
import random
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
WORK = Path(sys.argv[1]); OUT = Path(sys.argv[2]); WORK.mkdir(parents=True, exist_ok=True)
FONTS = "C:/Windows/Fonts/"


def font(names, size):
    for n in names:
        try:
            return ImageFont.truetype(FONTS + n, size)
        except OSError:
            pass
    return ImageFont.load_default()


BOLD = ("segoeuib.ttf", "arialbd.ttf"); IMPACT = ("impact.ttf", "arialbd.ttf")


def grad(c1, c2):
    im = Image.new("RGB", (W, H)); d = ImageDraw.Draw(im)
    for i in range(H):
        t = i / (H - 1); d.line([(0, i), (W, i)], fill=tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(3)))
    return im


def overlay_layer(ad=False, lt=None):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")
    if lt:
        lower_third(d, *lt)
    d.rounded_rectangle([36, 30, 236, 86], 12, fill=(10, 60, 140, 215))
    d.text((52, 36), "DEMO", font=font(BOLD, 30), fill="white"); d.text((150, 36), "TV", font=font(BOLD, 30), fill=(255, 196, 0))
    d.text((204, 44), "HD", font=font(BOLD, 14), fill=(220, 230, 255))
    if ad:
        d.rounded_rectangle([1090, 30, 1244, 70], 8, fill=(0, 0, 0, 150)); d.text((1106, 34), "REKLAMA", font=font(BOLD, 24), fill="white")
    else:
        d.rounded_rectangle([1130, 30, 1244, 70], 8, fill=(210, 20, 30, 230)); d.ellipse([1144, 43, 1158, 57], fill="white")
        d.text((1166, 33), "JONLI", font=font(BOLD, 24), fill="white")
    return im


def lower_third(d, tag, color, text):
    d.rectangle([0, 548, W, 612], fill=(255, 255, 255, 240)); d.rectangle([0, 548, 230, 612], fill=color)
    d.text((24, 556), tag, font=font(BOLD, 32), fill="white"); d.text((250, 552), text, font=font(BOLD, 32), fill=(15, 30, 60))


def news_frame():
    im = grad((8, 22, 60), (24, 70, 140)); d = ImageDraw.Draw(im, "RGBA")
    for i in range(14):
        x = 80 * i; d.polygon([(x, 0), (x + 40, 0), (x + 260, H), (x + 200, H)], fill=(255, 255, 255, 10))
    d.ellipse([430, 120, 850, 540], fill=(255, 255, 255, 18)); d.ellipse([500, 190, 780, 470], fill=(255, 255, 255, 22))
    d.text((520, 285), "YANGILIKLAR", font=font(BOLD, 44), fill=(255, 255, 255, 230))
    return im, overlay_layer(False, ("TOSHKENT", (200, 16, 30), "Hukumat yigʻilishi: transport va yangi maktablar"))


def beer_frame():
    im = grad((60, 25, 0), (230, 150, 20)); d = ImageDraw.Draw(im, "RGBA")
    for _ in range(120):
        x, y, r = random.randint(0, W), random.randint(0, H), random.randint(3, 22)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 240, 200, random.randint(20, 70)))
    cx = 360
    d.rounded_rectangle([cx - 70, 260, cx + 70, 640], 40, fill=(70, 40, 5, 255))
    d.polygon([(cx - 70, 300), (cx - 26, 170), (cx + 26, 170), (cx + 70, 300)], fill=(70, 40, 5, 255))
    d.rectangle([cx - 24, 110, cx + 24, 180], fill=(70, 40, 5, 255)); d.rectangle([cx - 28, 96, cx + 28, 116], fill=(200, 170, 40))
    d.rounded_rectangle([cx - 66, 380, cx + 66, 520], 10, fill=(245, 230, 190, 255))
    d.text((cx - 54, 400), "Demo", font=font(IMPACT, 40), fill=(150, 20, 20)); d.text((cx - 50, 448), "PIVO", font=font(IMPACT, 46), fill=(40, 20, 0))
    d.rectangle([cx - 50, 270, cx - 38, 600], fill=(255, 255, 255, 50))
    gx = 600
    d.polygon([(gx, 330), (gx + 150, 330), (gx + 130, 640), (gx + 20, 640)], fill=(240, 170, 30, 235))
    d.ellipse([gx - 10, 300, gx + 160, 360], fill=(255, 250, 235, 255)); d.ellipse([gx + 10, 280, gx + 90, 330], fill=(255, 252, 240, 255))
    t = font(IMPACT, 96); d.text((800, 190), "Demo", font=t, fill=(255, 245, 220)); d.text((800, 290), "PIVO", font=t, fill=(255, 220, 90))
    d.text((800, 420), "Sovuq pivo - yoz ta'mi", font=font(BOLD, 30), fill="white")
    d.text((800, 462), "Холодное пиво ДемоПиво", font=font(BOLD, 28), fill=(255, 235, 200))
    return im, overlay_layer(True)


def energy_frame():
    im = grad((10, 0, 0), (120, 0, 20)); d = ImageDraw.Draw(im, "RGBA")
    for i in range(9):
        a = math.radians(i * 40); b = math.radians(i * 40 + 12)
        d.polygon([(640, 360), (640 + 900 * math.cos(a), 360 + 900 * math.sin(a)), (640 + 900 * math.cos(b), 360 + 900 * math.sin(b))],
                  fill=(255, 60, 60, 22))
    cx = 380
    d.rounded_rectangle([cx - 90, 170, cx + 90, 610], 26, fill=(20, 20, 24, 255)); d.ellipse([cx - 90, 150, cx + 90, 200], fill=(190, 190, 200))
    d.rectangle([cx - 90, 300, cx + 90, 470], fill=(220, 30, 40))
    d.polygon([(cx + 10, 230), (cx - 40, 400), (cx + 5, 395), (cx - 20, 560), (cx + 60, 340), (cx + 15, 345), (cx + 45, 230)], fill=(255, 210, 0))
    d.text((cx - 76, 360), "DemoPower", font=font(IMPACT, 40), fill="white")
    d.text((650, 200), "DemoPower", font=font(IMPACT, 92), fill="white")
    d.text((650, 320), "ENERGY DRINK", font=font(IMPACT, 54), fill=(255, 210, 0))
    d.text((650, 410), "Energetik ichimlik - kun bo'yi kuch!", font=font(BOLD, 30), fill="white")
    return im, overlay_layer(True)


def travel_frame():
    im = grad((255, 170, 90), (90, 150, 220)); d = ImageDraw.Draw(im, "RGBA")
    d.ellipse([980, 120, 1100, 240], fill=(255, 240, 200, 200))
    base = 520
    for x0 in (180, 520, 860):
        d.rectangle([x0, base - 220, x0 + 240, base], fill=(140, 90, 60)); d.rectangle([x0 + 70, base - 180, x0 + 170, base], fill=(40, 90, 140))
        d.polygon([(x0 + 70, base - 180), (x0 + 120, base - 240), (x0 + 170, base - 180)], fill=(40, 90, 140))
        d.ellipse([x0 + 80, base - 330, x0 + 160, base - 230], fill=(30, 120, 170))
        for mx in (x0 - 20, x0 + 250):
            d.rectangle([mx, base - 300, mx + 22, base], fill=(150, 100, 65)); d.ellipse([mx - 4, base - 314, mx + 26, base - 290], fill=(30, 120, 170))
    d.rectangle([0, base, W, H], fill=(190, 150, 110))
    return im, overlay_layer(False, ("SAYOHAT", (20, 120, 60), "Samarqand, Registon maydoni"))


TICKER = "YANGILIKLAR - Toshkentda bugun +18 C   *   Paxta yigʻim-terimi davom etmoqda   *   Ertaga - Buxoro sayohati   *   "


def say(text, out):
    t = out.with_suffix(".txt"); t.write_text(text, encoding="utf-8")
    ps = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "$s.SelectVoice('Microsoft Irina Desktop'); $s.SetOutputToWaveFile($env:OUTWAV); "
          "$s.Speak([IO.File]::ReadAllText($env:INTXT,[Text.Encoding]::UTF8)); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, env={**os.environ, "OUTWAV": str(out), "INTXT": str(t)})


def dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout)


PARTS = [
    (news_frame, "Добрый день. В эфире новости. В Ташкенте сегодня солнечно, плюс восемнадцать градусов. На заседании правительства обсудили развитие транспорта и строительство новых школ. В регионах продолжается сбор урожая хлопка, аграрии отмечают высокий урожай.", 40, "still", True),
    (beer_frame, "Холодное пиво ДемоПиво! Освежает в жаркий день. Пиво ДемоПиво — вкус настоящего лета. Покупайте в магазинах вашего города.", 17, "zoom", False),
    (travel_frame, "Мы вернулись в эфир. Продолжаем программу о путешествиях по Узбекистану. Сегодня мы в Самарканде, на площади Регистан. Здесь можно увидеть удивительную архитектуру пятнадцатого века.", 30, "pan", True),
    (energy_frame, "Энергетический напиток ДемоПауэр! Заряд энергии на весь день. Energetik ichimlik DemoPower.", 13, "zoom", False),
    (travel_frame, "И снова с вами наша программа. Завтра мы отправимся в Бухару. Оставайтесь с нами.", 20, "pan", True),
]
TF = (FONTS + "segoeuib.ttf").replace(":", "\\:")
segs = []
for i, (fn, speech, mins, motion, ticker) in enumerate(PARTS):
    random.seed(i)
    wav = WORK / f"s{i}.wav"; say(speech, wav); d = max(dur(wav) + 1.0, mins); n = int(d * 25)
    scene, layer = fn(); png = WORK / f"s{i}.png"; scene.save(png); ov = WORK / f"o{i}.png"; layer.save(ov)
    if motion == "zoom":
        vf = f"scale=2560:1440,zoompan=z='min(1+0.0009*on,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps=25"
    elif motion == "pan":
        vf = f"scale=1536:864,zoompan=z=1.2:x='(iw-iw/zoom)*on/{n}':y='(ih-ih/zoom)/2':d={n}:s={W}x{H}:fps=25"
    else:
        vf = f"zoompan=z='1+0.0002*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps=25"
    vf += "[bg];[bg][2:v]overlay=0:0"
    if ticker:  # ticker text first, the red label box on top of it
        vf += (",drawbox=y=650:w=iw:h=44:color=0x0a2a5a@0.92:t=fill,"
               f"drawtext=fontfile='{TF}':text='{TICKER}':y=658:fontsize=26:fontcolor=white:x=w-mod(t*140\\,w+tw+400),"
               "drawbox=y=650:w=150:h=44:color=0xd01020@1:t=fill,"
               f"drawtext=fontfile='{TF}':text='SONGGI':x=26:y=658:fontsize=26:fontcolor=white")
    out = WORK / f"s{i}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(png), "-i", str(wav), "-loop", "1", "-i", str(ov), "-filter_complex",
                    f"[0:v]{vf},format=yuv420p[v];[1:a]apad=whole_dur={d:.2f},aresample=44100[a]", "-map", "[v]", "-map", "[a]",
                    "-t", f"{d:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-g", "50", "-r", "25", "-c:a", "aac", "-ac", "1",
                    str(out)], check=True)
    segs.append((out, d, fn.__name__))
lst = WORK / "list.txt"; lst.write_text("".join(f"file '{p.as_posix()}'\n" for p, _, _ in segs), encoding="utf-8")
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(OUT)], check=True)
t = 0
for _, d, nm in segs:
    print(f"{t:6.1f}-{t + d:6.1f}s {nm}"); t += d
