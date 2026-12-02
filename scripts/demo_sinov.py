"""Live check of the Claude path and the demo videos through the running API (so the results stay in the server's
cache for the demo).

    LLM_MODE=claude .venv/bin/python -I scripts/serve.py            # server, key in .env
    .venv/bin/python -I scripts/demo_sinov.py [--url http://127.0.0.1:8000] [--faqat matn|video]

1. Two text samples (a violation and a lawful ad, both in a category that goes to the LLM): time, level, findings,
   the raw JSON of the LLM step, tokens and cost.
2. Every video in data/demo/ (mp4, mov, webm): stage times, prompt A JSON, the text-analysis JSON of each segment,
   tokens and cost; then the same video again (must come from the cache).
3. ASR error: if data/demo/<name>.reference.txt exists, WER and CER of the transcript against it.
Full answers are written to data/train/raw/api/demo_sinov/ (not in git).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEMO = ROOT / "data" / "demo"
OUT = ROOT / "data" / "train" / "raw" / "api" / "demo_sinov"
VIDEO_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
TEXTS = {
    "qoidabuzar": "Kredit 5 daqiqada kartangizga! Hech qanday hujjat va kafilsiz, eng past foiz faqat bizda. "
                  "Hoziroq ariza qoldiring!",
    "qonuniy": "Kredit: yillik foiz stavkasi 24%, muddati 36 oy, boshlang'ich to'lov yo'q. Bank Markaziy bank "
               "litsenziyasi asosida ishlaydi. Shartlar bilan bank saytida tanishing.",
}


def dump(name: str, data) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"{name}.json"
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def show(title: str, data) -> None:
    print(f"  {title}:")
    print("   " + json.dumps(data, ensure_ascii=False, indent=1).replace("\n", "\n   "))


def findings(rep: dict) -> list[str]:
    return [f"{f['id']} {f['daraja']} {f['qoida_id']} {f['moddalar']}"
            + (f" @{f['vaqt_s']}s" if f.get("vaqt_s") is not None else "") for f in rep["topilmalar"]]


def run_texts(c) -> None:
    print("\n=== 1. Matn namunalari (Claude yo'li) ===")
    for name, text in TEXTS.items():
        t = time.perf_counter()
        r = c.post("/api/analyze/text", json={"matn": text})
        took = time.perf_counter() - t
        rep = r.json()
        llm = rep.get("llm") or {}
        print(f"\n[{name}] {r.status_code}, {took:.1f} s, daraja {rep.get('daraja')}, rejim {rep.get('rejim')}")
        print("  topilmalar:", findings(rep) if r.status_code == 200 else rep)
        print(f"  LLM: chaqiruv {llm.get('chaqiruvlar', 0)}, model {llm.get('model')}, kirish {llm.get('kirish_tokenlar')}"
              f" token, chiqish {llm.get('chiqish_tokenlar')} token, narx ${llm.get('narx_usd')}, {llm.get('llm_ms')} ms")
        if llm.get("javob") is not None:
            show("LLM JSON javobi (matn tahlili)", llm["javob"])
        print("  saqlandi:", dump(f"matn_{name}", rep))


def poll(c, job: dict) -> dict:
    while job["holat"] not in ("tayyor", "xato"):
        time.sleep(0.5)
        job = c.get(f"/api/vazifa/{job['id']}").json()
    return job


def run_videos(c) -> None:
    from scripts.asr_sinov import wer_cer

    print("\n=== 2. Demo videolar (boshidan oxirigacha) ===")
    videos = sorted(p for p in DEMO.iterdir() if p.suffix.lower() in VIDEO_TYPES)
    if not videos:
        print("data/demo/ da video yo'q")
    for v in videos:
        data = v.read_bytes()
        for run in (1, 2):
            t = time.perf_counter()
            job = c.post("/api/analyze/video", params={"fon": "true", "fayl_nomi": v.name}, content=data,
                         headers={"Content-Type": VIDEO_TYPES[v.suffix.lower()]}).json()
            job = poll(c, job)
            took = time.perf_counter() - t
            if job["holat"] == "xato":
                print(f"\n[{v.name}] {run}-marta: XATO {job['xato_kodi']}: {job['xato']}")
                break
            rep = job["natija"]
            vid = rep["video"]
            print(f"\n[{v.name}] {run}-marta: {took:.1f} s, kesh {vid['kesh']}, daraja {rep['daraja']}, "
                  f"qismlar manbasi {vid['qismlar_manbasi']}, video turi {vid.get('video_turi')}")
            if run == 2:
                break
            print("  bosqichlar (ms):", vid["bosqichlar_ms"])
            nutq = vid.get("nutq") or {}
            print(f"  nutq: {vid.get('nutq_holati')}, til {nutq.get('til')} ({nutq.get('til_aniqlash')}), "
                  f"ASR {nutq.get('asr_ms')} ms")
            a = vid.get("qismlarni_topish") or {}
            print(f"  prompt A: chaqiruv {a.get('chaqiruvlar')}, model {a.get('model')}, kirish {a.get('kirish_tokenlar')}, "
                  f"chiqish {a.get('chiqish_tokenlar')}, narx ${a.get('narx_usd')}, {a.get('llm_ms')} ms, "
                  f"muammolar {a.get('muammolar')}, xato {a.get('xato')}")
            if a.get("javob") is not None:
                show("prompt A JSON javobi", a["javob"])
            llm = rep.get("llm") or {}
            for i, q in enumerate((llm.get("qismlar") or [])):
                print(f"  {i + 1}-qism matn tahlili: chaqiruv {q.get('chaqiruvlar')}, kirish {q.get('kirish_tokenlar')}, "
                      f"chiqish {q.get('chiqish_tokenlar')}, narx ${q.get('narx_usd')}, {q.get('llm_ms')} ms")
                if q.get("javob") is not None:
                    show(f"{i + 1}-qism LLM JSON javobi", q["javob"])
            print(f"  JAMI LLM: chaqiruv {llm.get('chaqiruvlar', 0)}, kirish {llm.get('kirish_tokenlar', 0)}, "
                  f"chiqish {llm.get('chiqish_tokenlar', 0)} token, narx ${llm.get('narx_usd', 0)}")
            print("  topilmalar:", findings(rep))
            ref = DEMO / f"{v.stem}.reference.txt"
            hyp = " ".join(s["matn"] for s in nutq.get("segmentlar", []))
            if ref.exists() and hyp:
                wer, cer = wer_cer(ref.read_text(encoding="utf-8"), hyp)
                print(f"  ASR xatosi ({ref.name}): WER {wer}, CER {cer}")
            elif ref.exists():
                print("  ASR xatosi: transkript yo'q (nutq o'qilmadi)")
            print("  saqlandi:", dump(f"video_{v.stem}", rep))


def main(argv: list[str] | None = None) -> int:
    import httpx

    ap = argparse.ArgumentParser(description="Claude yo'li va demo videolarni jonli sinash (server orqali)")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--faqat", choices=["matn", "video"])
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    with httpx.Client(base_url=args.url, timeout=600) as c:
        h = c.get("/api/health").json()
        print("server:", h["rejim"])
        if h["rejim"].get("llm") not in ("claude", "claude_only"):
            print("DIQQAT: server Claude rejimida emas (LLM_MODE=claude va .env da kalit kerak)")
        if args.faqat != "video":
            run_texts(c)
        if args.faqat != "matn":
            run_videos(c)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
