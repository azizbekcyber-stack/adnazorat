"""Download a small sample of ad images from the collected Telegram posts (dev set for image checks).

The images come from public channels already collected with scripts/collect_telegram.py (t.me/s/ pages,
`rasm_urllar`). Test posts (data/golden/nomzodlar_claude.csv) are skipped. Requests are paused like the
collector. Output: data/train/raw/rasmlar/<kanal>_<id>.jpg (data/train/raw/ is in .gitignore).

    .venv\\Scripts\\python -I scripts/fetch_images.py --per-channel 4 --channels texnomart,uzum_market
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "train" / "raw"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/124.0 Safari/537.36"}


def test_links() -> set[str]:
    out = set()
    for name in ("nomzodlar_claude.csv",):
        p = ROOT / "data" / "golden" / name
        if p.exists():
            with p.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    m = re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]+)/(\d+)", row.get("havola") or "")
                    if m:
                        out.add(f"{m.group(1).lower()}/{m.group(2)}")
    return out


def main(argv: list[str] | None = None) -> int:
    import httpx

    ap = argparse.ArgumentParser(description="Trening postlaridan rasm namunasi")
    ap.add_argument("--channels", required=True, help="vergul bilan kanal nomlari (data/train/raw/<kanal>.jsonl)")
    ap.add_argument("--per-channel", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(RAW / "rasmlar"))
    ap.add_argument("--min-delay", type=float, default=1.5)
    ap.add_argument("--max-delay", type=float, default=3.0)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    skip = test_links()
    rng = random.Random(args.seed)
    manifest = out / "manifest.jsonl"
    done = 0
    with httpx.Client(headers=HEADERS, timeout=30.0, follow_redirects=True) as client, \
            manifest.open("a", encoding="utf-8") as mf:
        for ch in [c.strip() for c in args.channels.split(",") if c.strip()]:
            posts = [json.loads(line) for line in (RAW / f"{ch}.jsonl").open(encoding="utf-8")]
            posts = [p for p in posts if p.get("rasm_urllar") and f"{ch.lower()}/{p.get('id')}" not in skip]
            rng.shuffle(posts)
            for p in posts[: args.per_channel]:
                dest = out / f"{ch}_{p.get('id')}.jpg"
                if dest.exists():
                    continue
                url = p["rasm_urllar"][0]
                try:
                    r = client.get(url)
                    r.raise_for_status()
                except httpx.HTTPError as e:
                    print(f"  xato {ch}/{p.get('id')}: {e}")
                    continue
                dest.write_bytes(r.content)
                mf.write(json.dumps({"fayl": dest.name, "kanal": ch, "id": p.get("id"), "sana": p.get("sana"),
                                     "havola": p.get("havola")}, ensure_ascii=False) + "\n")
                done += 1
                print(f"  {dest.name} ({len(r.content) // 1024} KB)")
                time.sleep(rng.uniform(args.min_delay, args.max_delay))
    print(f"Yuklandi: {done}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
