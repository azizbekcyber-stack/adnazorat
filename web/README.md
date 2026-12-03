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

**Server javob bermasa soxta ma'lumot ko'rsatilmaydi.** Har so'rov 10 s timeout bilan; ketma-ket 3 ta muvaffaqiyatsiz
so'rovdan keyin tepada sariq banner chiqadi ("Server bilan aloqa uzildi — qayta ulanmoqda (oxirgi yangilanish HH:MM)").
Shu vaqtda sahifalar ekrandagi oxirgi haqiqiy ma'lumotni saqlaydi, server qaytgach o'zi yangilanadi (`src/lib/connection.ts`).

**Namuna ma'lumot faqat dev bayrog'i bilan:** `VITE_MOCK=1 npm run dev`. Shunda `src/mock/` dagi namunalar (to'qima
manbalar va brendlar, `#/natija/namuna-<kalit>`, `#/kanal?skaner=namuna`) ochiladi va har ekranda katta
"NAMUNA MA'LUMOT" belgisi turadi. Oddiy `npm run build` da bu kod va fayllar umuman yo'q (`npm run smoke` buni
tekshiradi: backend javob bermaganda ham "Ufq TV", "Cloud shop" kabi namuna nomlari chiqmasligi kerak).

| Papka | Mazmuni |
|---|---|
| `src/lib/api.ts` | Server bilan aloqa, xato matnlari, zaxiralar |
| `src/lib/types.ts` | Server javobining turlari |
| `src/lib/highlight.ts` | Matnni parchalar bo'yicha bo'laklash (emoji uchun `Array.from`) |
| `src/lib/monitoring.ts` | Kuzatuv: turlar va API (namuna: `monitoringMock.ts`, faqat `VITE_MOCK=1`) |
| `src/lib/connection.ts` | Server bilan aloqa: 10 s timeout, 3 xatodan keyin banner, qayta ulanish |
| `src/lib/video.ts` | Video kadrlari va "Claude o'qidi" belgisini o'qish |
| `src/lib/law.ts` | Qonun matni (lotin/kirill), boblar, lex.uz havolasi |
| `src/lib/severity.ts` | Daraja ranglari (Tailwind klasslari) |
| `src/components/` | UI qismlari, daraja belgisi, topilma kartasi, rasm ramkalari, video kadrlari |
| `src/pages/` | Sahifalar: `Check`, `Result`, `History`, `Monitoring`, `Alert`, `Panel`, `Law`, `ChannelHistory`, `Benchmark` |

Kod nomlari (fayllar, komponentlar, o'zgaruvchilar) inglizcha. Server javobidagi maydonlar (`daraja`, `topilmalar`, `holat` ...) backend bilan kelishilgan shaklda qoldi, saytdagi yozuvlar o'zbekcha.
| `src/mock/` | Namunalar (faqat `VITE_MOCK=1`) va `meta.json` (`/api/meta` nusxasi: qoidalar ro'yxati, soxta emas) |

Ranglar `src/index.css` dagi `@theme` blokida.
