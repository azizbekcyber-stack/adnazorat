"""Does the server keep answering while it works? /api/health latency during a real video analysis + UI load.

    python -I scripts/health_olchov.py [--url http://127.0.0.1:8000] [--hisobot 2c26d478fedf] [--ui 6] [--n 20]

1) baseline: N /health requests with the server idle;
2) load: a real video analysis (a re-encoded copy of a stored ad video: not in the cache, so FFmpeg + speech + OCR
   + the configured LLM really run) and `--ui` threads opening heavy pages (source profiles, the advertiser network,
   the queue) in a loop; meanwhile N /health requests, one every 0.5 s.
Prints max / median / p95 per phase. The test report created by the analysis is deleted afterwards.
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data/train/raw/api"


def get(url: str, timeout: float = 30.0) -> tuple[float, int]:
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            r.read()
            code = r.status
    except Exception:  # noqa: BLE001 - a timeout counts as the full wait
        code = 0
    return (time.perf_counter() - t) * 1000, code


def health_series(base: str, n: int, gap: float) -> list[float]:
    out = []
    for _ in range(n):
        ms, code = get(f"{base}/api/health", timeout=10)
        out.append(ms if code == 200 else 10_000.0)
        time.sleep(gap)
    return out


def summary(xs: list[float]) -> str:
    s = sorted(xs)
    return (f"max {max(s):.0f} ms, median {statistics.median(s):.0f} ms, p95 {s[int(0.95 * (len(s) - 1))]:.0f} ms, "
            f">1 s: {sum(x > 1000 for x in s)}/{len(s)}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--hisobot", default="2c26d478fedf", help="tahlil qilinadigan video shu hisobotdan")
    ap.add_argument("--ui", type=int, default=6, help="sahifa ochadigan parallel oqimlar")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--olcham", type=int, default=0, help="qayta kodlash balandligi (0: tasodifiy, kesh chetlab o'tiladi)")
    args = ap.parse_args()
    base = args.url.rstrip("/")
    print("1) Bo'sh server:", summary(health_series(base, args.n, 0.2)), flush=True)

    rep = json.loads((DATA / "reports" / f"{args.hisobot}.json").read_text(encoding="utf-8"))
    src = DATA / "uploads" / rep["dalil"]["fayl"]
    tmp = Path(tempfile.mkdtemp()) / "v.mp4"
    height = args.olcham or 600 + 2 * (int(time.time()) % 40)  # a new file each run: the analysis cache is not hit
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", f"scale=-2:{height}", "-c:v", "libx264", "-preset",
                    "veryfast", "-crf", "30", "-c:a", "aac", str(tmp)], check=True)
    result: dict = {}

    def analyse():
        t = time.perf_counter()
        req = urllib.request.Request(f"{base}/api/analyze/video?izoh_matn=olchov&fayl_nomi=olchov.mp4",
                                     data=tmp.read_bytes(), headers={"Content-Type": "video/mp4"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                result.update(json.loads(r.read()))
        except Exception as e:  # noqa: BLE001
            result["xato"] = str(e)
        result["s"] = time.perf_counter() - t

    stop = threading.Event()
    pages = [f"{base}/api/monitoring/sources", f"{base}/api/monitoring/alerts?limit=200", f"{base}/api/tarmoq",
             f"{base}/api/statistika/postlar"]
    try:
        srcs = json.loads(urllib.request.urlopen(f"{base}/api/monitoring/sources", timeout=30).read())
        pages += [f"{base}/api/monitoring/sources/{s['id']}/profil" for s in srcs if s.get("username")]
    except Exception:  # noqa: BLE001
        pass
    ui_ms: list[float] = []

    def ui(k: int):
        i = k
        while not stop.is_set():
            ms, _ = get(pages[i % len(pages)])
            ui_ms.append(ms)
            i += args.ui

    worker = threading.Thread(target=analyse)
    worker.start()
    uis = [threading.Thread(target=ui, args=(k,), daemon=True) for k in range(args.ui)]
    for u in uis:
        u.start()
    time.sleep(3)  # the analysis is under way (FFmpeg / speech)
    loaded = health_series(base, args.n, 0.5)
    stop.set()
    worker.join()
    print(f"2) Video tahlili ({result.get('s', 0):.0f} s) + {args.ui} ta UI oqimi:", summary(loaded), flush=True)
    if ui_ms:
        print(f"   UI so'rovlari: {len(ui_ms)} ta, median {statistics.median(ui_ms):.0f} ms, max {max(ui_ms):.0f} ms")
    rid = result.get("id")
    if rid:  # the measurement's own report and files are not results
        import shutil

        (DATA / "reports" / f"{rid}.json").unlink(missing_ok=True)
        sha = (result.get("dalil") or {}).get("sha256")
        for p in (DATA / "uploads").glob(f"{sha}*") if sha else []:
            shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
        print(f"   sinov hisoboti {rid} va uning fayllari o'chirildi")
    elif result.get("xato"):
        print("   tahlil xatosi:", result["xato"][:200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
