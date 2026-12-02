# Uchinchi tomon komponentlari

Loyiha skeleti va qoidalar dvigateli o'zimizniki. Ichida quyidagi tayyor open-source komponentlar ishlatiladi.
Qoida: faqat MIT, Apache-2.0, BSD, Unlicense (va shunga o'xshash ruxsat beruvchi) litsenziyalar. AGPL, GPL va
notijorat litsenziyalar ishlatilmaydi (Ultralytics YOLO, YOLO-World, Surya modellari va hokazo). Litsenziyasiz
repolardan kod ko'chirilmagan.

Versiyalar `requirements-lock.txt` bilan bir xil. Litsenziya paket metadata'sidan olingan.

## 1. Bevosita ishlatiladigan Python paketlari

| Komponent | Versiya | Litsenziya | Havola | Nima uchun |
|---|---|---|---|---|
| FastAPI | 0.165.0 | MIT | https://github.com/fastapi/fastapi | API (keyingi bosqich) |
| Uvicorn | 0.55.0 | BSD-3-Clause | https://github.com/encode/uvicorn | API server |
| HTTPX | 0.29.0 | BSD-3-Clause | https://github.com/encode/httpx | `t.me/s/` sahifalarini yuklash |
| selectolax | 1.0.2 | MIT | https://github.com/rushter/selectolax | HTML parser (Telegram) |
| PyYAML | 6.0.4 | MIT | https://github.com/yaml/pyyaml | `knowledge/rules.yaml` |
| pyahocorasick | 2.3.1 | BSD-3-Clause (+ Public Domain qismlar) | https://github.com/WojciechMula/pyahocorasick | Lug'atni bir o'tishda qidirish |
| RapidFuzz | 3.14.6 | MIT | https://github.com/rapidfuzz/RapidFuzz | OCR xatolari va yashirilgan yozuvlar ("melbct") |
| regex | 2026.11.30 | Apache-2.0 AND CNRI-Python | https://github.com/mrabarnett/mrab-regex | Qoidalardagi regexlar |
| UzTransliterator | 2.0.2 | MIT | https://github.com/UlugbekSalaev/UzTransliterator | O'zbek kirill → lotin (ko'rsatish uchun) |
| RapidOCR | 3.10.0 | Apache-2.0 | https://github.com/RapidAI/RapidOCR | OCR quvuri (PP-OCRv5, ONNX) |
| ONNX Runtime | 1.32.0 | MIT | https://github.com/microsoft/onnxruntime | OCR modellarini CPU'da ishlatish |
| Pillow | 13.0.0 | MIT-CMU (HPND) | https://github.com/python-pillow/Pillow | Rasmda topilmalarni belgilash, sintetik bannerlar |
| NumPy | 2.5.5 | BSD-3-Clause (+ 0BSD, MIT, Zlib, CC0 qismlar) | https://github.com/numpy/numpy | Massivlar (OCR qutilari) |
| OpenCV (`opencv-python-headless`) | 5.1.0.95 | Apache-2.0 (ichidagi FFmpeg: LGPL-2.1, 3-bo'lim) | https://github.com/opencv/opencv-python | RapidOCR bilan keladi; videodan kadr olish (`app/video.py`), rasm ishlov |
| scikit-learn | 1.9.1 | BSD-3-Clause | https://github.com/scikit-learn/scikit-learn | Klassifikator (TF-IDF + logistik regressiya) |
| sentence-transformers | 6.3.0 | Apache-2.0 | https://github.com/UKPLab/sentence-transformers | Matn embeddinglari (klassifikator) |
| PyTorch | 2.15.0 | BSD-3-Clause (+ Apache-2.0, MIT, BSL-1.0, ISC, Zlib qismlar) | https://github.com/pytorch/pytorch | sentence-transformers va rubaiSTT (MPS) uchun |
| anthropic (Claude SDK) | 2.15.0 | Apache-2.0 | https://github.com/anthropics/anthropic-sdk-python | LLM: noaniq holatlar va belgilash (`app/llm.py`, `scripts/label_llm.py`). Lider ruxsati |
| python-dotenv | 1.2.4 | BSD-3-Clause | https://github.com/theskumar/python-dotenv | `.env` dan `ANTHROPIC_API_KEY` ni o'qish |
| faster-whisper | 1.2.1 | MIT | https://github.com/SYSTRAN/faster-whisper | Video nutqini matnga (`app/video_ads.py`). Lider ruxsati |
| CTranslate2 | 4.9.1 | MIT | https://github.com/OpenNMT/CTranslate2 | faster-whisper bilan keladi: Whisper modelini CPU'da ishlatish |
| Transformers | 5.24.1 | Apache-2.0 | https://github.com/huggingface/transformers | rubaiSTT (Whisper) modelini ishlatish. Lider ruxsati |
| Accelerate | 1.16.0 | Apache-2.0 | https://github.com/huggingface/accelerate | Transformers modelini qurilmaga (MPS) yuklash |
| Telethon | 1.46.0 | MIT | https://github.com/LonamiWebs/Telethon | Telegram kanallarini kuzatish (`app/monitoring.py`), akkaunt orqali. Lider ruxsati. Sessiya fayli git'ga chiqmaydi |
| FFmpeg 8.1 (`ffmpeg`, `ffprobe` buyruqlari) | 8.1.2 (Homebrew) | LGPL-2.1+ (Homebrew build'ida GPL qismlar bo'lishi mumkin) | https://ffmpeg.org | Faqat `subprocess` orqali alohida dastur sifatida chaqiriladi; binar va Python bog'lamalari repoga qo'shilmaydi, kodimiz unga bog'lanmaydi |

## 2. Modellar

| Model | Litsenziya | Manba | Izoh |
|---|---|---|---|
| PP-OCRv5 matn aniqlash: `ch_PP-OCRv5_det_mobile` | Apache-2.0 (PaddleOCR) | https://github.com/PaddlePaddle/PaddleOCR; ONNX: modelscope.cn/models/RapidAI/RapidOCR (v3.10.0) | RapidOCR birinchi ishga tushganda yuklaydi, SHA256 tekshiriladi |
| PP-OCRv5 lotin: `latin_PP-OCRv5_rec_mobile` | Apache-2.0 (PaddleOCR) | o'sha | O'zbek lotin |
| PP-OCRv5 kirill: `cyrillic_PP-OCRv5_rec_mobile` | Apache-2.0 (PaddleOCR) | o'sha | O'zbek kirill va rus |
| PP-LCNet matn yo'nalishi: `ch_PP-LCNet_x0_25_textline_ori_cls_mobile` | Apache-2.0 (PaddleOCR) | o'sha | 0/180° burilgan satrlar |

| multilingual-e5-small: `intfloat/multilingual-e5-small` | MIT (HF metadata tekshirildi) | https://huggingface.co/intfloat/multilingual-e5-small | Klassifikator uchun matn embeddinglari (384 o'lchov). HF keshiga yuklanadi |

| rubaiSTT v2 medium: `islomov/rubaistt_v2_medium` (Whisper medium, 769M parametr, fp32 3,06 GB) | Apache-2.0 (HF metadata va model kartasi tekshirildi) | https://huggingface.co/islomov/rubaistt_v2_medium | O'zbekcha nutq (`AI17_ASR_UZ`). O'qitish ma'lumotlari: Common Voice 17, USC, FLEURS, ochiq YouTube to'plamlari; yarmi Gemini bilan avtomatik belgilangan (model kartasi). HF keshiga yuklanadi |
| Whisper small (CTranslate2): `Systran/faster-whisper-small` | MIT (OpenAI Whisper; HF metadata, repo ochilishidan oldin tekshirilsin) | https://huggingface.co/Systran/faster-whisper-small | Video nutqi. HF keshiga yuklanadi, repoga qo'shilmaydi |

| Claude Haiku 5.5, Sonnet 5.5, Opus 5.5 (API) | Anthropic tijoriy shartlari (API xizmati, model yuklanmaydi) | https://platform.claude.com | Faqat `LLM_MODE=claude` va benchmark; kalit `.env` da. "LLM'siz" rejimda ishlatilmaydi |
| DeepSeek API: `deepseek-flash`, `deepseek-v4-pro` | DeepSeek xizmat shartlari (API xizmati, model yuklanmaydi) | https://api-docs.deepseek.com | Faqat `LLM_MODE=deepseek` (Claude o'rniga, lider qarori); `httpx` bilan, yangi paket yo'q; kalit `.env` da |
| Ollama 0.40.19 (lokal LLM runtime, Windows dasturi) | MIT (winget metadata, LICENSE) | https://github.com/ollama/ollama | `winget install Ollama.Ollama` (lider ruxsati). Python'dan `httpx` bilan `localhost:11434` |
| Qwen3-4B-Instruct-2507: `qwen3:4b-instruct-2507-q4_K_M` (Ollama, ID 0edcdef34593, Q4_K_M, lokal rejim standarti, 4,0 mlrd parametr, 2,5 GB) | Apache-2.0 (`ollama show qwen3:4b-instruct-2507-q4_K_M --license` tekshirildi) | https://ollama.com/library/qwen3 | Faqat `LLM_MODE=local` va benchmark. RTX 3050 4 GB: ~55% GPU, ~45% CPU |
| Qwen3-4B: `qwen3:4b` (Ollama, ID 359d7dd4bcda, Q4_K_M, 4,0 mlrd parametr, 2,5 GB) | Apache-2.0 (`ollama show qwen3:4b --license` tekshirildi) | https://ollama.com/library/qwen3 | Faqat `LLM_MODE=local` va benchmark. RTX 3050 4 GB: ~55% GPU, ~45% CPU |
| Qwen3-1.7B: `qwen3:1.7b` (Ollama, Q4_K_M, 1,4 GB) | Apache-2.0 (`ollama show` litsenziya matni) | https://ollama.com/library/qwen3 | `LLM_MODE=ollama`, kuchsiz noutbuk uchun (`OLLAMA_MODEL`) |

Modellar repoga qo'shilmaydi: OCR modellari `.venv/Lib/site-packages/rapidocr/models/` ga, e5 esa HuggingFace
keshiga yuklanadi. ONNX konvertatsiyasi RapidOCR loyihasiniki (Apache-2.0). Model kartasidagi litsenziya repo
ochilishidan oldin yana bir bor tekshirilsin.

## 3. Bilvosita paketlar: e'tibor talab qiladigan litsenziyalar

Bular yuqoridagi paketlar bilan avtomatik o'rnatiladi va o'zgartirilmasdan ishlatiladi.

| Paket | Kim olib keladi | Litsenziya | Izoh |
|---|---|---|---|
| certifi 2026.11.20 | httpx, requests | MPL-2.0 | Fayl darajasidagi copyleft: faqat o'zgartirilgan MPL fayllarini ochish talab qilinadi. Biz o'zgartirmaymiz. **Lider qabul qildi** |
| tqdm 4.70.1 | transformers, huggingface-hub | MPL-2.0 AND MIT | Xuddi shunday. **Lider qabul qildi** |
| FFmpeg (`cv2/opencv_videoio_ffmpeg510_64.dll`) | opencv-python-headless | LGPL-2.1 | OpenCV paketi ichida alohida DLL (dinamik bog'lanish), o'zgartirilmaydi: LGPL talablari bajariladi. Video kadrlarini o'qish uchun. **Lider tasdig'i kutilmoqda** (MPL holatiga o'xshash) |
| av (PyAV) 19.0.2 | faster-whisper | BSD-3-Clause (ichida FFmpeg kutubxonalari: LGPL) | faster-whisper'ning majburiy bog'liqligi sifatida o'rnatiladi, lekin **kodimiz uni chaqirmaydi**: ovozni `ffmpeg` (subprocess) wav qilib beradi, wav standart `wave` moduli bilan o'qiladi va massiv sifatida uzatiladi |
| pyaes 1.6.1 | telethon | MIT | Ruxsat beruvchi |
| rsa 4.9.1 | telethon | Apache-2.0 | Ruxsat beruvchi |
| pyasn1 0.6.5 | rsa | BSD-2-Clause | Ruxsat beruvchi |
| psutil 7.2.2 | accelerate | BSD-3-Clause | Ruxsat beruvchi |
| typing_extensions 4.16.0 | pydantic va boshqalar | PSF-2.0 | Ruxsat beruvchi |
| shellingham 1.5.4 | typer | ISC | Ruxsat beruvchi (BSD'ga o'xshash) |

Qolgan bilvosita paketlar MIT, BSD yoki Apache-2.0 (to'liq ro'yxat: `requirements-lock.txt`). `anthropic` bilan
kelganlar: httpx2 2.17.0 (BSD-3-Clause), opentelemetry-api 1.45.2 (Apache-2.0), jiter 0.19.0 (MIT), docstring_parser
0.18.0 (MIT), sniffio 1.3.1 (MIT yoki Apache-2.0), pydantic 2.14.4 (MIT), anyio 4.16.0 (MIT).

## 3a. Frontend (web/)

Lochinbekning `web/` papkasi (PR #1). To'g'ridan-to'g'ri paketlar `web/package.json`
dan, o'rnatilgan versiyalar va litsenziyalar `web/package-lock.json` dan (lockfile v3) olindi.

| Paket | Versiya | Litsenziya | Havola | Nima uchun |
|---|---|---|---|---|
| React | 19.3.1 | MIT | https://github.com/facebook/react | Interfeys |
| react-dom | 19.3.1 | MIT | https://github.com/facebook/react | Brauzerda chizish |
| React Router (`react-router`) | 7.18.7 | MIT | https://github.com/remix-run/react-router | Sahifalar (HashRouter) |
| Tailwind CSS | 4.3.5 | MIT | https://github.com/tailwindlabs/tailwindcss | Uslublar |
| `@tailwindcss/vite` | 4.3.5 | MIT | https://github.com/tailwindlabs/tailwindcss | Tailwind'ni Vite'ga ulash |
| Inter shrifti (`@fontsource-variable/inter`) | 5.3.0 | **OFL-1.1** | https://github.com/fontsource/font-files | O'zbek harflari (oʻ, gʻ) va kirillni to'g'ri ko'rsatadigan shrift |
| Vite (dev) | 8.4.0 | MIT | https://github.com/vitejs/vite | Dev server va build (`web/dist`) |
| `@vitejs/plugin-react` (dev) | 6.3.0 | MIT | https://github.com/vitejs/vite-plugin-react | React uchun Vite plagini |
| TypeScript (dev) | 7.0.2 | Apache-2.0 | https://github.com/microsoft/TypeScript | Turlar |
| oxlint (dev) | 1.96.0 | MIT | https://github.com/oxc-project/oxc | Lint |
| `@types/node`, `@types/react`, `@types/react-dom` (dev) | 26.6.11, 19.3.3, 19.3.0 | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped | Tur tavsiflari |

**E'tibor talab qiladiganlar** (ikkalasi PR bilan birga lider qarori bilan qabul qilingan, docs/11):
- **lightningcss 1.33.0** (MPL-2.0; platformaga xos 11 ta bilvosita paket bilan): Tailwind'ning CSS kompilyatori, faqat
  build paytida ishlaydi. O'zgartirilmasdan ishlatiladi, `certifi` bilan bir xil holat.
- **Inter shrifti** (OFL-1.1): shrift litsenziyasi. Shriftni dastur bilan birga tarqatish va ishlatish mumkin, faqat
  shriftning o'zi alohida sotilmaydi va nomi o'zgartirilgan nusxasi "Inter" deb atalmaydi.

Lockfile'dagi qolgan 115 ta paket: MIT 89, Apache-2.0 22, ISC 1 (`picocolors`), BSD-3-Clause 1 (`source-map-js`), 0BSD 1
(`tslib`) va BlueOak-1.0.0 1 (`graceful-fs`). BlueOak ham ruxsat beruvchi (MIT'ga o'xshash) litsenziya.
`node_modules/` va `web/dist/` repoga chiqmaydi (`.gitignore`).

## 4. Ma'lumotlar

| Ma'lumot | Manba | Izoh |
|---|---|---|
| "Reklama to'g'risida"gi Qonun (O'RQ-776) matni | https://lex.uz/docs/-6052631 | Rasmiy qonun matni. `data/law/` ga `scripts/parse_lex.py` bilan ajratilgan |
| Telegram ochiq kanallaridagi postlar (o'qitish) | `t.me/s/<kanal>` (docs/11 ro'yxati, `knowledge/channels.yaml`) | `data/train/raw/` (`.gitignore` da: telefon raqamlari). Repoga faqat o'qitilgan model chiqadi; lug'atida telefon, email, handle va URL yo'qligi `scripts/check_model_privacy.py` bilan tekshirildi |

## 5. Ishlatilmaydiganlar (ataylab)

- Ultralytics YOLO, YOLO-World (AGPL/GPL), Surya modellari (tijoriy cheklov), UzASR-CTC-600M (notijorat), GPL
  transliteratorlar.
- Litsenziyasiz repolar (AdGuardAi, ad-compliance-agent, vibe-check va boshqalar): ulardan faqat g'oya olingan,
  kod ko'chirilmagan.
