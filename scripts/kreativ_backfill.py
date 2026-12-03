"""Backfill: the creative fingerprint of every stored analysis and the creatives (without the LLM).

    python -I scripts/kreativ_backfill.py [--data data/train/raw/api]

One post = its latest report (a re-analysed post has several versions: the newest counts). Frames are hashed from
the stored video / image (FFmpeg, PIL), speech and screen text come from the report. The creatives are rebuilt from
all fingerprints at once (data/.../kreativ). Citizens' complaints are left out. Nothing else is changed.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load_posts(data: Path) -> dict[str, dict]:
    """post link -> its classification row (monitor log, ordinary/unclear posts list)."""
    out: dict[str, dict] = {}
    for name in ("postlar.jsonl", "tasnif_postlar.jsonl"):
        p = data / "monitoring" / name
        for line in p.read_text(encoding="utf-8").splitlines() if p.exists() else []:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("havola") and r.get("tasnif"):
                out[r["havola"]] = r
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(ROOT / "data/train/raw/api"))
    args = ap.parse_args()
    from app.kreativ import KreativStore, fingerprint, media_path, placement

    data = Path(args.data)
    alerts = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((data / "monitoring" / "alerts").glob("*.json"))]
    by_report = {a["hisobot_id"]: a for a in alerts}
    by_link = {(a.get("material") or {}).get("havola"): a for a in alerts if (a.get("material") or {}).get("havola")}
    logs = load_posts(data)
    latest: dict[str, dict] = {}
    for p in sorted((data / "reports").glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        d = r.get("dalil") or {}
        if d.get("manba") == "fuqaro":
            continue
        key = d.get("havola") or d.get("sha256") or r["id"]
        if key not in latest or (r.get("yaratilgan") or "") > (latest[key].get("yaratilgan") or ""):
            latest[key] = r
    t0 = time.perf_counter()
    fps = []
    for key, r in latest.items():
        alert = by_report.get(r["id"]) or by_link.get(key)
        log = logs.get(key) or {}
        tasnif = (alert or {}).get("tasnif") or (r.get("dalil") or {}).get("post_tasnifi") or log.get("tasnif")
        try:
            fp = fingerprint(r, media_path(data, r))
        except Exception as e:  # noqa: BLE001 - a broken media file: the post is skipped
            print(f"  {r['id']}: {type(e).__name__}: {str(e)[:100]}")
            continue
        pl = placement(r, alert, tasnif)
        if alert:
            pl["post_id"] = str(alert.get("post_id"))
        elif log:
            pl["post_id"] = str(log.get("id") or log.get("post_id") or "")
        if pl.get("qamrov") is None and log.get("korishlar") is not None:
            pl["qamrov"] = log.get("korishlar")
        fps.append({**fp, "joylashuv": pl})
    cs = KreativStore(data).rebuild(fps)
    sizes = Counter(len(c["hisobotlar"]) for c in cs.values())
    multi = {k: c for k, c in cs.items() if len(c["hisobotlar"]) > 1}
    print(f"{len(fps)} ta post (barmoq izi) {time.perf_counter() - t0:.1f} s; {len(cs)} ta kreativ, "
          f"{len(multi)} tasi bir nechta joylashuvli; o'lchamlar: {dict(sorted(sizes.items()))}")
    for k, c in sorted(multi.items(), key=lambda x: -len(x[1]["hisobotlar"])):
        print(f"- {k}: {len(c['hisobotlar'])} joylashuv: {', '.join(c['hisobotlar'])}")
        for rid, m in (c.get("mosliklar") or {}).items():
            print(f"    {rid} ~ {m['bilan']}: {m['sabab']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
