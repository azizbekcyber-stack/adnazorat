"""Collect posts of public Telegram channels from the web preview t.me/s/<channel> (no account, no API).

Each post -> one JSON line in data/train/raw/<channel>.jsonl:
    kanal, id, havola, sana, matn, rasm_urllar, video, korishlar, forward, havola_preview, yigilgan

Pages are read newest -> oldest with ?before=<id> (~20 posts per page). Requests are paced (random
2-4 s pause, longer back-off on HTTP 429). Re-running continues from the oldest saved post.
Only public channels from the agreed list (docs/11 "Yangi kelishuvlar") are collected.

Downloaded HTML is untrusted data: run this script with isolated mode, e.g.
    .venv\\Scripts\\python -I scripts/collect_telegram.py --pages 10
    .venv\\Scripts\\python -I scripts/collect_telegram.py --channels texnomart daryo --pages 3
    .venv\\Scripts\\python -I scripts/collect_telegram.py --parse-only data/raw/tg/anorbank/page.html
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.telegram import BASE, CHANNEL_RE as _CHANNEL_RE, HEADERS, fetch, parse_page  # noqa: E402

DEFAULT_OUT = ROOT / "data" / "train" / "raw"
DEFAULT_CHANNELS = ROOT / "data" / "train" / "kanallar.txt"


def load_existing(path: Path) -> dict[int, dict]:
    out: dict[int, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                p = json.loads(line)
                out[int(p["id"])] = p
    return out


def collect_channel(client, channel: str, out_dir: Path, pages: int, delay: tuple[float, float],
                    refresh: bool = False) -> int:
    path = out_dir / f"{channel}.jsonl"
    have = load_existing(path)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    new_posts: list[dict] = []
    # newest page first (new posts since last run), then continue below the oldest saved id
    cursors: list[int | None] = [None]
    if have and not refresh:
        cursors.append(min(have))
    pages_done = 0
    for start in cursors:
        before = start
        while pages_done < pages:
            url = BASE + channel + (f"?before={before}" if before else "")
            html = fetch(client, url)
            pages_done += 1
            if not html:
                break
            posts = parse_page(html, channel)
            fresh = [p for p in posts if p["id"] not in have]
            for p in fresh:
                p["yigilgan"] = now
                have[p["id"]] = p
                new_posts.append(p)
            ids = [p["id"] for p in posts]
            time.sleep(random.uniform(*delay))
            if not ids or min(ids) <= 1:
                break
            if before is None and start is None and len(cursors) > 1 and not fresh:
                break  # nothing new on the first page: jump to the saved cursor
            if before is not None and min(ids) >= before:
                break
            before = min(ids)
            if start is None and len(cursors) > 1 and before <= max(cursors[1:]):
                break  # reached already saved history
    if new_posts:
        out_dir.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            for p in sorted(new_posts, key=lambda p: p["id"]):
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
    return len(new_posts)


def read_channels(args) -> list[str]:
    if args.channels:
        chans = args.channels
    else:
        chans = [
            line.split("#", 1)[0].strip()
            for line in Path(args.channel_file).read_text(encoding="utf-8").splitlines()
        ]
    chans = [c.lstrip("@").strip() for c in chans if c.strip()]
    bad = [c for c in chans if not _CHANNEL_RE.match(c)]
    if bad:
        raise SystemExit(f"noto'g'ri kanal nomi: {bad}")
    return chans


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="t.me/s/<kanal> postlarini yig'ish")
    ap.add_argument("--channels", nargs="*", help="kanallar (bo'lmasa --channel-file)")
    ap.add_argument("--channel-file", default=str(DEFAULT_CHANNELS))
    ap.add_argument("--pages", type=int, default=10, help="har bir kanal uchun sahifalar (~20 post)")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--min-delay", type=float, default=2.0)
    ap.add_argument("--max-delay", type=float, default=4.0)
    ap.add_argument("--refresh", action="store_true", help="faqat eng yangi sahifalar")
    ap.add_argument("--parse-only", help="faqat saqlangan HTML faylni o'qib, JSON chiqarish (tarmoqsiz)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.parse_only:
        posts = parse_page(Path(args.parse_only).read_text(encoding="utf-8", errors="replace"))
        for p in posts:
            print(json.dumps(p, ensure_ascii=False))
        return 0

    import httpx

    out_dir = Path(args.out)
    total = 0
    with httpx.Client(headers=HEADERS, timeout=30.0, follow_redirects=True) as client:
        for ch in read_channels(args):
            n = collect_channel(client, ch, out_dir, args.pages, (args.min_delay, args.max_delay), args.refresh)
            have = len(load_existing(out_dir / f"{ch}.jsonl"))
            print(f"{ch}: +{n} yangi post (jami {have})", flush=True)
            total += n
    print(f"Jami yangi: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
