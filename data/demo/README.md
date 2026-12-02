# Demo videolari va zaxira transkriptlar

- Videolar (`*.mp4`, `*.mov`) git'ga chiqmaydi (`.gitignore`). Transkriptlar (`*.transcript.json`) chiqadi.
- Video tahlilida nutq shu yerdagi transkriptdan olinadi (Whisper o'rniga), agar:
  - fayldagi `sha256` videoning xeshiga teng bo'lsa;
  - yoki fayl nomi `<video nomi>.transcript.json` bo'lsa (frontend `fayl_nomi` ni yuboradi).
- Format: `{"sha256"?, "til": "uz"|"ru", "segmentlar": [{"boshlanish": 0.0, "tugash": 3.2, "matn": "..."}]}`.

| Video | Nima | Transkript manbasi |
|---|---|---|
| `demo_vlog_bukmeker.mp4` | Vlog ichida belgisiz bukmeker reklamasi (4,3–13,5 s), ekranda "DEMOBET бонус 100%" (to'qima brend) | Sun'iy: `scripts/make_demo_video.py`, nutq macOS `say` (Milena, ru), matn aynan shu |
| `demo_kredit_rolik.mp4` (10 s) | "Реклама" belgili kredit roligi, "Кредит 0%*", "Самые низкие проценты" | O'sha skript |

Haqiqiy videolar (Telegram, bloger integratsiyasi) uchun transkript qo'lda yoki Whisper bilan tayyorlanadi.
