# Demo videolari va zaxira transkriptlar

- Videolar (`*.mp4`, `*.mov`) git'ga chiqmaydi (`.gitignore`), jadvaldagi uchta demo video bundan mustasno (jamoa sinovi uchun).
  Transkriptlar (`*.transcript.json`) chiqadi.
- Video tahlilida nutq shu yerdagi transkriptdan olinadi (Whisper o'rniga), agar:
  - fayldagi `sha256` videoning xeshiga teng bo'lsa;
  - yoki fayl nomi `<video nomi>.transcript.json` bo'lsa (frontend `fayl_nomi` ni yuboradi).
- Format: `{"sha256"?, "til": "uz"|"ru", "segmentlar": [{"boshlanish": 0.0, "tugash": 3.2, "matn": "..."}]}`.

| Video | Nima | Transkript manbasi |
|---|---|---|
| `demo_vlog_bukmeker.mp4` | Vlog ichida belgisiz bukmeker reklamasi (4,3–13,5 s), ekranda "DEMOBET бонус 100%" (to'qima brend) | Sun'iy: `scripts/make_demo_video.py`, nutq macOS `say` (Milena, ru), matn aynan shu |
| `demo_kredit_rolik.mp4` (10 s) | "Реклама" belgili kredit roligi, "Кредит 0%*", "Самые низкие проценты" | O'sha skript |
| `tv_efir_demo.mp4` (120 s) | Sun'iy telekanal efiri ("DEMO TV"): yangiliklar, **DemoPivo** reklamasi (40–57 s), sayohat ko'rsatuvi, **DemoPower** energetik ichimlik reklamasi (87–100 s). Kanal logotipi, JONLI/REKLAMA belgilari, sarlavha bloki, yuguruvchi satr | `scripts/make_tv_demo.py` (Windows: SAPI Irina ru, Pillow, ffmpeg); transkript yo'q, nutq ASR bilan o'qiladi |

Haqiqiy videolar (Telegram, bloger integratsiyasi) uchun transkript qo'lda yoki Whisper bilan tayyorlanadi.

**Repodagi `demo_vlog_bukmeker.mp4` va `demo_kredit_rolik.mp4`** Windows'da qayta yaratilgan (SAPI Irina), har gap
transkriptdagi vaqtga moslangan; transkript fayl nomi bo'yicha topiladi.

## TV jonli kuzatuvini sinash

1. Server: `.venv\Scripts\python -I scripts\serve.py`.
2. Manbalar → "Televizor kanallari": nom `DEMO TV`, manba `data/demo/tv_efir_demo.mp4`, "Kanal qo'shish" (yoki
   `POST /api/tv/channels {"nom": "DEMO TV", "manba": "data/demo/tv_efir_demo.mp4"}`, `ADMIN_TOKEN` bo'lsa kalit bilan).
3. Fayl real tezlikda aylanib "efirga" chiqadi (simulyatsiya). 1–2 daqiqada Navbat → Televizor da kunduzgi efir
   vaqti bilan ikki klip: pivo (39-m., faqat 23:00–07:00) va energetik ichimlik (37-m., 07:00–22:00 taqiqlangan).
   23:00–07:00 oralig'ida pivo qoidasi ishlamaydi.
4. Sinovdan keyin "To'xtatish": aks holda har daqiqada yangi klip chiqadi.
