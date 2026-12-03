# web/: inspektor paneli

React + Vite + TypeScript + Tailwind. API tavsifi: `docs/14_frontend_va_api.md`.

```bash
npm install
npm run dev          # http://localhost:5173, /api so'rovlari 127.0.0.1:8000 ga yo'naltiriladi
API_URL=http://192.168.1.10:8000 npm run dev   # server boshqa kompyuterda
npm run build        # web/dist
```

Server lokal (Python 3.12 ham ishlaydi):

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt scikit-learn
.venv/bin/python -I scripts/serve.py
```

## Sahifalar

| Manzil | Sahifa |
|---|---|
| `#/` | Tekshirish: matn, rasm (Ctrl+V ham), video, Telegram havola; qo'shimcha maydonlar |
| `#/natija/<id>` | Natija: daraja, belgilangan matn, rasm ramkalari, video kadrlari, topilma kartalari, PDF |
| `#/kuzatuv` | Kuzatuv: bildirishnoma kartalari (kreativ rasmi bilan), platforma chiplari, qidiruv, holat, daraja, tartib; kuzatuvdagi manbalar |
| `#/kuzatuv/<id>` | Bildirishnoma: reklamaning o'zi (kreativ va belgilangan matn), qaysi moddalarga zid, manba, hujjatlar, inspektor qarori |
| `#/tarix` | Tahlillar tarixi, filtrlar bilan (`GET /api/reports`; yo'q bo'lsa shu brauzerdagi tekshiruvlar) |
| `#/kanal` | Kanal tarixi: skaner, takroriy shoshirish, darajalar, qoidalar, postlar |
| `#/qonun`, `#/qonun/<modda>?p=2,13` | Qonun matni: mundarija, qidiruv, lotin/kirill, iqtibos qilingan xatboshilar, tizim qoidalari |
| `#/benchmark` | 4 rejim solishtiruvi, asossiz ayblovlar |

Server ishlamasa ham namunalar ochiladi: `#/natija/namuna-<kalit>`, `#/kanal?skaner=namuna`, benchmark, kuzatuv.

Kuzatuv uchun backend'da endpoint hali yo'q. Taklif qilingan API `src/lib/monitoring.ts` boshida yozilgan; u
ishlamaguncha `src/mock/monitoring.json` dagi namunalar va `src/mock/monitoring/*.svg` kreativlari (to'qima brendlar) ko'rsatiladi (matnlari haqiqiy dvigateldan o'tgan). Bitta
namuna sahifa ochilgandan 1 daqiqa keyin "keladi": qo'ng'iroqcha va xabar oynasi shunda ko'rinadi.

| Papka | Mazmuni |
|---|---|
| `src/lib/api.ts` | Server bilan aloqa, xato matnlari, zaxiralar |
| `src/lib/types.ts` | Server javobining turlari |
| `src/lib/highlight.ts` | Matnni parchalar bo'yicha bo'laklash (emoji uchun `Array.from`) |
| `src/lib/monitoring.ts` | Kuzatuv: turlar, taklif qilingan API, namunaga zaxira |
| `src/lib/video.ts` | Video kadrlari va "Claude o'qidi" belgisini o'qish |
| `src/lib/law.ts` | Qonun matni (lotin/kirill), boblar, lex.uz havolasi |
| `src/lib/severity.ts` | Daraja ranglari (Tailwind klasslari) |
| `src/components/` | UI qismlari, daraja belgisi, topilma kartasi, rasm ramkalari, video kadrlari |
| `src/pages/` | Sahifalar: `Check`, `Result`, `History`, `Monitoring`, `Alert`, `Panel`, `Law`, `ChannelHistory`, `Benchmark` |

Kod nomlari (fayllar, komponentlar, o'zgaruvchilar) inglizcha. Server javobidagi maydonlar (`daraja`, `topilmalar`, `holat` ...) backend bilan kelishilgan shaklda qoldi, saytdagi yozuvlar o'zbekcha.
| `src/mock/` | Namunalar (`sample_result.json` = `models/namuna_natija.json` nusxasi) va `meta.json` (`/api/meta` nusxasi) |

Ranglar `src/index.css` dagi `@theme` blokida.
