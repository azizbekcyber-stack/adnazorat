# AdNazorat

**"Reklama to'g'risida"gi Qonun (O'RQ-776) bo'yicha reklamani avtomatik tekshiruvchi inspektor yordamchisi.**

Tizim matn, rasm, video, Telegram post havolasi yoki butun kanalni tekshiradi. Har bir reklama uchun quyidagilarni
beradi:
- daraja: QIZIL, SARIQ yoki YASHIL;
- buzilgan modda va qonundan so'zma-so'z iqtibos;
- reklamadagi aniq joy;
- taxminiy sanksiya;
- inspektorga savol;
- dalil-hisobot (PDF).

Yakuniy qarorni inspektor qabul qiladi.

*An assistant for Uzbekistan's Competition Committee inspectors: checks ads (text, image, video, Telegram) against
the Law "On Advertising" and returns a level, the violated article with a verbatim quote, and an evidence report.*

Competition & Consumer Protection AI Challenge 2026, AI-17 "Aldamchi reklamani aniqlash" · Jamoa **Tensor**

## Muammo

Telegram kanallari, ko'cha bannerlari va videolardagi reklamalar soni juda ko'p, ularni qo'lda tekshirib bo'lmaydi.
Bunday reklamalarda odatiy qoidabuzarliklar uchraydi:
- narx dollarda;
- BFQ "davolaydi" deb sotiladi;
- vape va bukmeker reklamasi;
- "faqat bugun" degan soxta shoshirish;
- yashirin kredit shartlari.

Inspektorga reklamani tez saralaydigan, har bir topilmani qonun moddasi bilan asoslaydigan va noto'g'ri ayblov
bermaydigan vosita kerak.

## Imkoniyatlar

- **Kirish:** matn, rasm (OCR), video (kadrlar + OCR), Telegram post havolasi.
- **Kanal skaneri:** kanal tarixida bir xil shoshirish iborasi har xil kunlarda takrorlansa ("faqat bugun"), uni
  topadi.
- **Har bir topilmada:**
  - qoida va modda, qonundan iqtibos;
  - reklamadagi parcha yoki rasmdagi ramka;
  - inspektorga savol;
  - 47-modda bo'yicha sanksiya;
  - qo'mitaning o'xshash qarorlari.
- **Dalil-hisobot:** HTML va PDF. Unda SHA-256, tekshiruv vaqti va manba havolasi bor.
- **Inspektor ishi:** inspektor topilmani tasdiqlaydi yoki rad etadi, oldingi tahlillar tarixda saqlanadi.
- **Telegram bot:** inspektor shubhali postni, rasmni, videoni yoki havolani botga yuboradi. Bot qisqa javob va PDF
  hisobot qaytaradi.
- **Iste'molchi shikoyati (darvoza bilan):** bot hammaga ochiq. Fuqaro reklamani yuboradi, lekin shikoyat xodimga
  faqat tizim uni tekshirgandan keyin boradi: material o'qildi, bu haqiqatan reklama, qoidabuzarlik belgisi bor
  (SARIQ bo'lsa fuqaro dalili yoki bir nechta fuqaro kerak), takror emas. Fuqaro rozi bo'lsa, shikoyat uning nomidan
  xodimga yuboriladi, xodim tasdiqlaydi yoki rad etadi. Asossiz shikoyatlar xodimga yetmaydi
  (`GET /api/complaints/stats`).
- **Televideniye efiri (jonli):** tizim telekanal oqimini o'zi kuzatadi (60 s bo'laklar), reklamani kadrlar, OCR,
  nutq va qonun qoidalari bilan efir vaqtini hisobga olib tekshiradi: kunduzgi pivo reklamasi (39-m., faqat
  23:00–07:00), 07:00–22:00 dagi energetik ichimlik reklamasi (37-m.). Qonunbuzarlikda klip kesiladi (kanal, efir
  vaqti, SHA-256), inspektorga bildirishnoma boradi, inspektor tasdiqlaydi, rad etadi yoki klipni o'chiradi
  (`/api/tv/*`).
- **Benchmark (4 rejim):** LLM'siz, lokal LLM, noaniq holatlarda Claude, faqat Claude.
- **Qonun sahifasi:** mundarija, qidiruv, lotin va kirill yozuvi.

## Qanday ishlaydi

```
Kirish: matn | rasm | video | havola | kanal
  → OCR: rasm va kadrlardagi yozuv koordinatalari bilan (PaddleOCR modellari, RapidOCR, ONNX)
  → Normalizatsiya: lotin, kirill va yangi lotin alifbosi; yashirin va aldovchi belgilar
  → Qoidalar dvigateli: qonundan olingan 32 ta qoida (knowledge/rules.yaml)
    + o'qitilgan model: reklama kategoriyasi (TF-IDF + logistik regressiya, tushuntirish bilan)
  → Noaniq holatda LLM (ixtiyoriy): lokal (Ollama) yoki Claude
  → Iqtibos qo'riqchisi: modda va iqtibos faqat qonun matnidan, o'ylab topilgan modda o'tmaydi
  → Hisobot
```

| Daraja | Ma'nosi |
|---|---|
| QIZIL | Qonunda aniq taqiq bor yoki majburiy element yo'q |
| SARIQ | Dalil yoki kontekst kerak. Inspektorga aniq savol beriladi |
| YASHIL | Qoidabuzarlik belgisi topilmadi |

**Asosiy tamoyil:** kod va open-source birinchi, AI oxirgi. Asosiy rejim LLM'siz ishlaydi: tez, bepul, ma'lumot
qo'mita serveridan chiqmaydi. LLM faqat qoidalar hal qila olmagan noaniq holatda yordam beradi.

## Natijalar

- **Test to'plami:** 90 ta real reklama, qo'lda belgilangan: Telegram postlari, ko'cha va metro fotolari, bannerlar,
  video.
- Test to'plami tizimni sozlashda ishlatilmagan.
- Yakuniy raqamlar: `GET /api/benchmark` va `models/eval_*.json`.

| Rejim (90 ta reklama) | QIZIL aniqlik / to'liqlik / F1 | Qoidabuzarlikni ajratish F1 | Asossiz ayblov (QIZIL, lekin aslida emas) | O'ylab topilgan modda yakuniy hisobotda | Vaqt, reklama boshiga |
|---|---|---|---|---|---|
| **LLM'siz** (asosiy) | **0,92** / 0,65 / 0,76 | 0,83 | **2 ta (2,2%)** | 0 | **1,6 s** |
| + lokal LLM (`qwen3:4b-instruct`) | 0,92 / 0,65 / 0,76 | 0,82 | 2 ta | 0 (23 ta tasdiqlanmagan iqtibosni qo'riqchi to'xtatdi) | 35 s |
| + lokal LLM (`qwen3:4b`, thinking) | 0,88 / 0,65 / 0,75 | 0,83 | 3 ta | 0 (10 ta o'ylab topilgan modda va 25 ta iqtibosni qo'riqchi to'xtatdi) | 9,5 s |
| + Claude (noaniq holatlarda) va faqat Claude | API kaliti bilan o'lchanadi | | | | |

To'plamlar bo'yicha (LLM'siz): Telegram postlari QIZIL F1 0,50 va 0,83; video 0,77; ko'cha fotolari va bannerlarda
qoidabuzarlikni ajratish F1 0,63 va 0,29 (kamera fotolarida OCR eng zaif joy). Batafsil: `models/eval_toplamlar*.json`.
LLM'siz qator inglizcha reklama chaqiriqlari qo'shilgandan keyin qayta o'lchandi (video to'plamida bitta reklama
qo'shimcha belgilandi); lokal LLM qatorlari undan oldingi qoidalar bilan o'lchangan.

**Xulosa:** kichik lokal model sifatni oshirmadi va ancha sekin: 3 ta chaqiruv javob qaytarmadi, o'sha reklamalarda
qoidalar natijasi qoldi. Asosiy rejim LLM'siz qoladi. Iqtibos qo'riqchisi LLM
o'ylab topgan modda va iqtiboslarni hisobotga o'tkazmaydi.

### Kuzatuv: post turi (reklama / oddiy / noaniq)

Kuzatuvchi har yangi postni avval tasniflaydi: reklama va noaniq to'liq tahlilga, oddiy post "Oddiy postlar"
ro'yxatiga (sababi bilan). Kirish: manba turi (brend / bloger / ommaviy kanal), caption, muqova OCR, videoning
birinchi 30 s nutqi va qoidalar topgan belgilar. LLM keltirgan dalil iqtiboslari kirish matnida tekshiriladi:
topilmasa post "noaniq". Blogerning "reklama"si tijoriy dalilsiz (promokod, havola, narx, homiylik belgisi, xarid
chaqirig'i) ham "noaniq": tahlil qilinadi, lekin bildirishnoma yaratilmaydi va yashirin reklama (R-IDENT) qo'yilmaydi.
Faqat brend nomi yoki "obuna bo'ling" dalil emas (avval 0,94 recall edi: 4 ta bloger reklamasi shu qoida bilan
"noaniq"ga o'tdi, asossiz ayblov 0).

| 40 ta Instagram posti (alifshop.uz, uzum.market, anorbank, 2 bloger; qo'lda belgilangan) | reklama: precision / recall / F1 | Reklama "oddiy" deb tashlangan |
|---|---|---|
| **DeepSeek** (`deepseek-flash`) | **1,00 / 0,88 / 0,93** | **0** |
| Faqat qoidalar (LLM'siz) | 1,00 / 0,56 / 0,72 | 14 |

Belgilar: `data/eval/post_turi.csv`; qayta o'lchash: `python -I scripts/eval_post_turi.py --llm deepseek`.
To'plam kichik va reklamaga og'gan (32 reklama, 2 noaniq, 6 oddiy): brend akkauntlarida deyarli hamma post
o'z mahsuloti reklamasi. Inspektor tuzatishlari (`monitoring/tur_tuzatishlar.jsonl`) keyingi to'plam bo'ladi.

## Ishga tushirish

```bat
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd web && npm install && npm run build && cd ..
.venv\Scripts\python -I scripts\serve.py
```

- Interfeys: http://127.0.0.1:8000, API hujjati: http://127.0.0.1:8000/docs
- LLM rejimi `.env` faylida sozlanadi: `LLM_MODE=none|local|claude`. Claude uchun `ANTHROPIC_API_KEY` kerak.
- Telegram bot ikkinchi oynada ishga tushiriladi: `.venv\Scripts\python -I scripts\bot.py`. `.env` da
  `TELEGRAM_BOT_TOKEN` va `TELEGRAM_RUXSAT` (ruxsat etilgan ID'lar) bo'lishi kerak.
- Testlar: `.venv\Scripts\python -m unittest discover -s tests -t .`

## Instagram tokeni va API chegarasi

**Uzoq muddatli token (60 kun).** Graph API Explorer bergan token 1–2 soat yashaydi. Uni uzoq muddatliga almashtiring:

```bash
curl -s "https://graph.facebook.com/v21.0/oauth/access_token?grant_type=fb_exchange_token\
&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=QISQA_TOKEN"
```

Javobdagi `access_token` ni `.env` dagi `IG_ACCESS_TOKEN` ga yozing va serverni qayta ishga tushiring. Muddatini
tekshirish: `curl "https://graph.facebook.com/debug_token?input_token=TOKEN&access_token=TOKEN"` (`expires_at`).
Muddatsiz token kerak bo'lsa: Business Manager → Tizim foydalanuvchisi (System User) → "Token yaratish",
`instagram_basic`, `pages_read_engagement`, `business_management` ruxsatlari bilan; bunday token `expires_at: 0`.

Server tokenni ishga tushganda va har kuni o'zi tekshiradi. 7 kundan kam qolsa yoki token yaroqsiz bo'lsa, Panelda
ogohlantirish chiqadi. Qo'lda: `POST /api/monitoring/ig-token/tekshir`.

**So'rov chegarasi.** Ilovaning soatlik chaqiruv limiti bor (`X-App-Usage`: `call_count` 100% ga yetsa,
`code 4 · Application request limit reached`). Barcha Instagram so'rovlari (kuzatuv, profil, qamrov, ommaviy va
havola tekshiruvi) bitta cheklovchidan o'tadi: foiz oshgani sari so'rovlar orasi kengayadi, 80% dan oshsa kuzatuv
oralig'i uzayadi, chegara xatosida esa barcha so'rovlar eksponensial kutish bilan to'xtaydi (1, 2, 5, 10, 20, 30,
60 daqiqa yoki Meta aytgan vaqt). Bu paytda manbalar "kutilmoqda (API chegarasi)" holatida turadi va keyingi
muvaffaqiyatli tekshiruvda xato yozuvi o'chadi. Profil ma'lumoti 6 soat keshlanadi.

## Kreativ barmoq izi va reklama beruvchilar tarmog'i (bayroq ortida)

Ikkalasi standart o'chiq; o'chiq bo'lsa tizim avvalgidek ishlaydi (hech narsa hisoblanmaydi va saqlanmaydi).

- `KREATIV=1`: har tahlil qilingan post uchun barmoq izi saqlanadi (`app/kreativ.py`):
  - kalit kadrlar dHash (sekundiga 1 kadr);
  - nutq va ekrandagi matn MinHash (128);
  - rasm postida dHash va OCR.

  Bir xil reklama (kreativ) yangi postda ko'rinsa, LLM chaqirilmaydi. Asl tahlil topilmalari qo'riqchidan qayta o'tadi: har iqtibos yangi postda tekshiriladi, vaqtlar yangi postdan olinadi. Reklama belgisi va akkaunt egasi har post uchun alohida baholanadi.
  - `scripts/kreativ_backfill.py`: mavjud tahlillar uchun (LLM'siz).
  - `scripts/kreativ_sinov.py`: FFmpeg variantlari bilan recall va yolg'on moslik.
  - Chegaralar: `KREATIV_KADR_HAMMING=10`, `KREATIV_KADR_JUFT=3`, `KREATIV_KADR_ULUSH=0.4`, `KREATIV_NUTQ_JACCARD=0.5`, `KREATIV_RASM_HAMMING=8`, `KREATIV_OCR_JACCARD=0.5`.
- `TARMOQ=1`: «Reklama beruvchilar» sahifasi (`app/tarmoq.py`).
  - Brend nomlari normallashtiriladi va o'xshashlari bitta reklama beruvchiga birlashadi («1XBET», «IXBET OATANS», «1xBet Özbekiston» → 1xBet).
  - Reklama beruvchi ↔ bloger grafi; qo'lda birlashtirish va ajratish audit logga yoziladi.
  - Manba profilidagi «Brendlar» tabi va native «f» belgisi shu ma'lumotdan olinadi.

## Tuzilma

| Papka | Mazmuni |
|---|---|
| `app/` | Normalizatsiya, qoidalar dvigateli, OCR, video, klassifikator, LLM qatlami, iqtibos qo'riqchisi, API |
| `knowledge/` | Qoidalar (`rules.yaml`), kanal turlari, qo'mita qarorlari |
| `data/law/` | Qonun matni modda bo'yicha (lex.uz rasmiy matni) |
| `models/` | O'qitilgan model va baholash natijalari |
| `web/` | Inspektor paneli (React, TypeScript) |
| `scripts/` | Server, ma'lumot yig'ish, o'qitish, baholash |
| `tests/` | Testlar |

## Vazifalar

- [x] Qonun matni modda bo'yicha ajratilgan (`data/law/`)
- [x] Qoidalar dvigateli: 32 ta qoida, darajalar, qonundan iqtibos, 47-m. sanksiyasi, inspektorga savol
- [x] Normalizatsiya: lotin, kirill, yangi lotin alifbosi, aldovchi belgilar
- [x] OCR: rasm, mayda shrift, rasmdagi ramkalar, telefon fotosining burilishi, EXIF sanasi
- [x] O'qitilgan model: reklama kategoriyasi, tushuntirish bilan
- [x] Kanal skaneri va takroriy soxta shoshirish
- [x] Iqtibos qo'riqchisi: o'ylab topilgan modda va iqtibos o'tmaydi
- [x] API: matn, rasm, video, Telegram havola, kanal, hisobot (HTML, PDF), inspektor qarori, tahlillar tarixi
- [x] Inspektor paneli: tekshirish, natija, tarix, kanal tarixi, benchmark, qonun sahifasi
- [x] Benchmark: LLM'siz va lokal LLM rejimlari
- [x] Telegram bot: post, rasm, video yoki havola yuboriladi, javob va PDF hisobot qaytadi
- [x] Iste'molchi shikoyati darvozasi: ochiq bot, fuqaro roli, xodim navbati API, himoyalar
- [x] Kanal kuzatuvi (Telethon, Instagram Graph API) va videoda nutq (Whisper, rubaiSTT)
- [x] Televideniye efirini jonli kuzatish (MVP): bo'laklar, vaqt qoidalari, klip, bildirishnoma
- [ ] Xodim navbati sahifasi (web)
- [ ] TV: reklama blokini avtomatik topish, audio barmoq izi, 27-modda (reklama hajmi va tovushi)
- [x] OCR sinovi kamera fotolarida (PP-OCRv6, server detektor, tiling solishtirildi): qiya fotolar va yozuv tanlash
  tuzatildi
- [x] OCR tuzatishlari ishlab chiqarishda yoqildi
- [ ] Benchmark: Claude rejimlari (noaniq holatlarda va faqat Claude)
- [x] Test to'plamida yakuniy o'lchov: LLM'siz va lokal LLM (90 ta reklama)
- [ ] Mentor tavsiyalari jurnali (`docs/mentor_tavsiyalari.md`)
- [ ] Instagram va TikTok havolasi
- [ ] Rivojlanish: reestrlar bilan integratsiya, boshqa qonunlar

## Jamoa

| A'zo | Vazifasi |
|---|---|
| Azizbek | Lider: yadro, API, integratsiya, huquqiy tahlil, taqdimot |
| Sardorbek | ML va ma'lumot: test to'plami, benchmark grafiklari |
| Lochinbek | Frontend: inspektor paneli |
| Muhammadjon | Dizayn: interfeys, hisobot, taqdimot |

## Litsenziya

MIT (`LICENSE`). Uchinchi tomon komponentlari va ularning litsenziyalari: `THIRD_PARTY.md`.
