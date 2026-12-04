"""Reels throughput: one reel's stage times and "N reels per hour" by pool size (measured, not estimated).

    python -I scripts/reels_otkazuvchanlik.py [--n 8] [--hovuz 1,2,3] [--yuklash 3]

The stored real reels (the original videos kept in data/.../uploads, with their caption and account) go through the
monitor's path: classification (cover OCR + the whole video's speech + LLM) -> analysis (frames, speech, screen text,
ad segments, rules, LLM) -> native-integration check -> alert and evidence package. Every pool size runs in a fresh
temporary folder (no cache: speech, OCR and the LLM really run). The download is measured separately on live
Instagram reels (--yuklash N) and added as the measured average. Result: models/reels_otkazuvchanlik.json (shown on
the Benchmark page) and a table here.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DATA = ROOT / "data/train/raw/api"


def stored_reels(n: int) -> list[dict]:
    """Up to n distinct real reels from the stored reports (monitor / link checks), shortest last."""
    seen, out = set(), []
    for p in sorted((DATA / "reports").glob("*.json"), key=lambda x: x.stat().st_mtime):
        r = json.loads(p.read_text(encoding="utf-8"))
        d = r.get("dalil") or {}
        if r.get("kirish_turi") != "video" or d.get("manba") != "kuzatuv" or not r.get("kanal") \
                or r.get("kanal") == "demo-tv" or d.get("sha256") in seen:
            continue
        f = DATA / "uploads" / (d.get("fayl") or "")
        if not f.exists() or not (5 <= ((r.get("video") or {}).get("davomiylik_s") or 0) <= 180):
            continue
        seen.add(d["sha256"])
        out.append({"platforma": d.get("platforma") or "instagram", "kanal": r["kanal"], "id": f"b{len(out)}",
                    "sana": d.get("post_sanasi"), "havola": d.get("havola"), "matn": d.get("izoh_matn") or "",
                    "video": f.read_bytes(), "video_ext": f.suffix, "video_bor": True, "material_turi": "reels",
                    "_s": (r.get("video") or {}).get("davomiylik_s")})
    return out[-n:]


def measure_download(n: int) -> dict | None:
    """The real download of n live reels (Instagram Graph API media_url -> the CDN)."""
    if n <= 0:
        return None
    from app.monitoring import InstagramSource

    try:
        src = InstagramSource(os.environ.get("IG_USER_ID", ""), os.environ.get("IG_ACCESS_TOKEN", ""), limit=12)
    except Exception as e:  # noqa: BLE001
        return {"xato": str(e)[:120]}
    times, sizes = [], []
    for acc in ("asalshodieva", "togenhere", "n1zamoff"):
        try:
            for p in [x for x in src.fetch(acc) if x.get("video_bor")][::-1][: max(1, n // 3 + 1)]:
                t = time.perf_counter()
                src.load_media(p)
                if p.get("video"):
                    times.append(time.perf_counter() - t)
                    sizes.append(len(p["video"]) / 1e6)
                if len(times) >= n:
                    break
        except Exception as e:  # noqa: BLE001
            print(f"  yuklash {acc}: {type(e).__name__}: {str(e)[:80]}", flush=True)
        if len(times) >= n:
            break
    if not times:
        return None
    return {"n": len(times), "ortacha_s": round(statistics.mean(times), 1), "median_s": round(statistics.median(times), 1),
            "eng_kop_s": round(max(times), 1), "ortacha_mb": round(statistics.mean(sizes), 1)}


def run_pool(posts: list[dict], pool: int, llm: str) -> dict:
    os.environ["VIDEO_WORKERS"] = str(pool)
    from app.api import create_app

    tmp = Path(tempfile.mkdtemp(prefix=f"otkaz{pool}_"))
    svc = create_app(data_dir=tmp / "api", llm_mode=llm).state.svc
    mon = svc.get_monitor()
    for p in posts:
        try:
            mon.registry.add(p["platforma"], p["kanal"], None, "benchmark")
        except Exception:  # noqa: BLE001 - already added
            pass
    feed = SimpleNamespace(source=SimpleNamespace(load_media=lambda p: None), key=lambda ch: f"ig:{ch}")
    rows = []

    def one(p):
        post = {k: v for k, v in p.items() if k != "_s"}
        post["_feed"] = feed
        counts = {k: 0 for k in ("yangi_postlar", "saralashdan_otdi", "tahlil", "bildirishnoma", "xato")}
        t = time.perf_counter()
        row = mon._handle_post(post, {}, counts)
        row["jami_ms"] = round((time.perf_counter() - t) * 1000)
        row["davomiylik_s"] = p["_s"]
        return row

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=pool) as ex:
        rows = list(ex.map(one, posts))
    wall = time.perf_counter() - t0
    cost = 0.0
    for r in rows:
        if r.get("hisobot"):
            cost += ((svc.load(r["hisobot"]).get("llm") or {}).get("narx_usd") or 0.0)
    return {"hovuz": pool, "reels": len(posts), "devor_vaqti_s": round(wall, 1),
            "soatiga": round(len(posts) / wall * 3600), "xatolar": sum(bool(r.get("xato")) for r in rows),
            "tahlil_qilindi": sum(bool(r.get("hisobot")) for r in rows), "narx_usd": round(cost, 4), "postlar": rows}


def stage_table(rows: list[dict]) -> dict:
    keys = sorted({k for r in rows for k in (r.get("bosqichlar_ms") or {})})
    out = {}
    for k in keys:
        vals = [r["bosqichlar_ms"][k] for r in rows if k in (r.get("bosqichlar_ms") or {})]
        out[k] = {"ortacha_ms": round(statistics.mean(vals)), "median_ms": round(statistics.median(vals)), "n": len(vals)}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--hovuz", default="1,2,3")
    ap.add_argument("--yuklash", type=int, default=3)
    ap.add_argument("--llm", default=None)
    ap.add_argument("--json", default=str(ROOT / "models/reels_otkazuvchanlik.json"))
    args = ap.parse_args()
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env", override=False)
    except ImportError:
        pass
    llm = args.llm or os.environ.get("LLM_MODE") or "none"
    posts = stored_reels(args.n)
    print(f"{len(posts)} ta haqiqiy reels (o'rtacha {statistics.mean(p['_s'] for p in posts):.0f} s), LLM: {llm}",
          flush=True)
    dl = measure_download(args.yuklash)
    print(f"Yuklash (jonli Instagram): {dl}", flush=True)
    from app.video_ads import asr_config, mps_available

    runs = []
    for pool in [int(x) for x in args.hovuz.split(",")]:
        r = run_pool(posts, pool, llm)
        runs.append(r)
        print(f"hovuz {pool}: {r['reels']} reels {r['devor_vaqti_s']} s -> soatiga {r['soatiga']} ta "
              f"(xato {r['xatolar']}, narx ${r['narx_usd']})", flush=True)
    base = runs[0]
    stages = stage_table(base["postlar"])
    per = [r["jami_ms"] / 1000 for r in base["postlar"]]
    dl_s = (dl or {}).get("ortacha_s") or 0.0
    out = {
        "olchandi": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "llm": llm, "asr": asr_config()["uz"],
        "asr_qurilma": "mps" if mps_available() else "cpu",
        "reels": len(posts), "ortacha_davomiylik_s": round(statistics.mean(p["_s"] for p in posts), 1),
        "bitta_reels_s": {"ortacha": round(statistics.mean(per), 1), "median": round(statistics.median(per), 1)},
        "bosqichlar": stages, "yuklash": dl,
        "hovuzlar": [{k: v for k, v in r.items() if k != "postlar"} | {
            "soatiga_yuklash_bilan": round(r["reels"] / (r["devor_vaqti_s"] + dl_s * r["reels"] / r["hovuz"]) * 3600)}
            for r in runs],
        "izoh": "Tahlil devor vaqti o'lchandi (kesh yo'q). Yuklash bilan: o'lchangan o'rtacha yuklash vaqti hovuz "
                "ichida parallel qo'shilgan (CDN tezligiga bog'liq).",
    }
    Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nBosqichlar (hovuz 1, ms, o'rtacha / median):")
    for k, v in stages.items():
        print(f"  {k:<28} {v['ortacha_ms']:>7} / {v['median_ms']:>7}  (n={v['n']})")
    for h in out["hovuzlar"]:
        print(f"hovuz {h['hovuz']}: soatiga {h['soatiga']} ta (yuklash bilan {h['soatiga_yuklash_bilan']})")
    print(f"Natija: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
