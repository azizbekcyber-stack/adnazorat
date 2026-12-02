"""models/namuna_natija.json: sample API responses for the frontend (web/, Lochinbek) and the backend.

    .venv\\Scripts\\python -I scripts/make_sample_output.py

Every entry is exactly what the API (app/api.py) returns:
  * matn_tahlili     - POST /api/analyze/text, docs/07 example (iPhone 899$);
  * kanal_bilan      - POST /api/analyze/text with a channel (private car ad on a classifieds channel -> SARIQ);
  * aksiya_muddati   - POST /api/analyze/text with a date (R-AKSIYA-MUDDAT);
  * rasm_tahlili     - POST /api/analyze/image, synthetic banner (scripts/make_banners.py): rasmdagi_joylar, ocr;
                       the image itself is saved as models/namuna_rasm.png (the boxes are in its pixels);
  * video_tahlili    - POST /api/analyze/video, synthetic 6 s video: video.kadrlar, video.satrlar and the frame
                       times (topilmalar[].kadrlar) of every finding;
  * kanal_skaneri    - GET /api/channels/{id} after POST /api/channels/scan (synthetic posts, no real data);
  * benchmark        - GET /api/benchmark (4 modes, from models/eval_*.json).
The file goes to the public repo: no real posts, no phone numbers other than test numbers.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FAKE_POSTS = [
    {"kanal": "namuna_dokon", "id": 105, "havola": "https://t.me/namuna_dokon/105", "sana": "2026-11-30T10:00:00+00:00",
     "matn": "Faqat bugun! Barcha smartfonlarga -40% chegirma. Shoshiling!"},
    {"kanal": "namuna_dokon", "id": 104, "havola": "https://t.me/namuna_dokon/104", "sana": "2026-11-28T10:00:00+00:00",
     "matn": "Faqat bugun! Noutbuklarga katta chegirma. Shoshiling, buyurtma: +998 90 123 45 67"},
    {"kanal": "namuna_dokon", "id": 103, "havola": "https://t.me/namuna_dokon/103", "sana": "2026-11-25T10:00:00+00:00",
     "matn": "Faqat bugun! Televizorlar eng arzon narxda. Shoshiling!"},
    {"kanal": "namuna_dokon", "id": 102, "havola": "https://t.me/namuna_dokon/102", "sana": "2026-11-20T10:00:00+00:00",
     "matn": "iPhone 15 Pro — 899$. Muddatli to'lov bor. Buyurtma: @namuna_bot"},
    {"kanal": "namuna_dokon", "id": 101, "havola": "https://t.me/namuna_dokon/101", "sana": "2026-11-18T10:00:00+00:00",
     "matn": "Do'konimiz yangi manzilda: Chilonzor 5. Ish vaqti 9:00–21:00."},
]


def main() -> int:
    from app.api import ScanRequest, Service

    with tempfile.TemporaryDirectory() as d:
        kesh = Path(d) / "kesh"
        kesh.mkdir()
        with (kesh / "namuna_dokon.jsonl").open("w", encoding="utf-8") as f:
            for p in FAKE_POSTS:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        svc = Service(Path(d) / "api", kesh, str(ROOT / "models" / "category_tfidf.joblib"), "none")
        out = {
            "matn_tahlili": svc.analyze_text(
                "iPhone 15 Pro atigi 899$! Faqat bugun -50%. Toshkentdagi eng arzon narx!"),
            "kanal_bilan": svc.analyze_text("Cobalt 2020 egasidan sotiladi, 11 000$. Tel: +998 90 123 45 67",
                                            kanal="https://t.me/avtoelonuz/1"),
            "aksiya_muddati": svc.analyze_text("Aksiya 30.11.2026 gacha! Barcha tariflarga 50% chegirma",
                                               sana="2026-12-01"),
        }
        spec = importlib.util.spec_from_file_location("make_banners", ROOT / "scripts" / "make_banners.py")
        mb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mb)
        paths = mb.make_all(Path(d) / "bannerlar")
        image = Path(paths["kredit_mayda"]).read_bytes()
        (ROOT / "models" / "namuna_rasm.png").write_bytes(image)
        out["rasm_tahlili"] = svc.analyze_image(image, ".png", manba_turi="banner")
        video = mb.make_video(Path(d) / "reklama.mp4")
        out["video_tahlili"] = svc.analyze_video(video.read_bytes(), ".mp4", manba_turi="instagram_skrinshot")
        job = svc.start_scan(ScanRequest(kanal="namuna_dokon", limit=20, manba="kesh"))
        for _ in range(100):
            if job["holat"] in ("tayyor", "xato"):
                break
            time.sleep(0.1)
        out["kanal_skaneri"] = job
    from app.benchmark import build_benchmark

    out["benchmark"] = build_benchmark(ROOT / "models")
    path = ROOT / "models" / "namuna_natija.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{path}: {', '.join(out)}; rasm: models/namuna_rasm.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
