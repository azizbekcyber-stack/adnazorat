"""Data audit (EDA) of collected Telegram posts: what the training data looks like (docs/10, "Ma'lumotlar
auditi"). Writes models/eda.json and models/eda.md (tables for the pitch) and prints a summary.

    .venv\\Scripts\\python -I scripts/eda.py
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from app.rules import get_engine

    eng = get_engine()
    raw = ROOT / "data" / "train" / "raw"
    posts = []
    for p in sorted(raw.glob("*.jsonl")):
        posts += [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not posts:
        print("data/train/raw bo'sh")
        return 1

    by_channel = Counter(p["kanal"] for p in posts)
    lang = Counter()
    cat = Counter()
    ad = Counter()
    level = Counter()
    rules = Counter()
    media = Counter()
    lengths = []
    dates = []
    usd_posts = 0
    warn_missing = Counter()
    per_channel_level: dict[str, Counter] = defaultdict(Counter)
    ms = []
    for p in posts:
        text = p.get("matn") or ""
        lengths.append(len(text))
        if p.get("sana"):
            dates.append(p["sana"][:10])
        media["rasm" if p.get("rasm_urllar") else ("video" if p.get("video") else "faqat_matn")] += 1
        if not text.strip():
            media["matnsiz"] += 1
            continue
        res = eng.analyze(text)
        ms.append(res.elapsed_ms)
        lang[res.language] += 1
        ad[res.ad_status] += 1
        cat[res.primary_category] += 1
        level[res.level] += 1
        per_channel_level[p["kanal"]][res.level] += 1
        ids = set(res.rule_ids)
        for r in ids:
            rules[r] += 1
        if "R-VALYUTA" in ids:
            usd_posts += 1
        for f in res.findings:
            if f.kind == "missing":
                warn_missing[f.rule_id] += 1

    n = len(posts)
    texts = sum(1 for p in posts if (p.get("matn") or "").strip())
    summary = {
        "postlar": n,
        "matnli_postlar": texts,
        "kanallar": dict(by_channel.most_common()),
        "sana_oraligi": [min(dates), max(dates)] if dates else None,
        "media": dict(media),
        "matn_uzunligi": {"median": int(statistics.median(lengths)) if lengths else 0,
                          "ortacha": int(statistics.mean(lengths)) if lengths else 0},
        "til": dict(lang.most_common()),
        "reklama_ehtimoli": dict(ad.most_common()),
        "kategoriya_qoidalar_boyicha": dict(cat.most_common()),
        "daraja": dict(level.most_common()),
        "qoidalar": dict(rules.most_common()),
        "dollar_narx_ulushi": round(usd_posts / max(1, texts), 4),
        "majburiy_ogohlantirish_yoq": dict(warn_missing.most_common()),
        "kanal_boyicha_daraja": {k: dict(v) for k, v in sorted(per_channel_level.items())},
        "qoidalar_tezligi_ms": round(statistics.mean(ms), 2) if ms else None,
    }
    out_dir = ROOT / "models"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "eda.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    def table(title: str, counter: dict, total: int) -> str:
        rows = [f"| {k} | {v} | {v / max(1, total):.1%} |" for k, v in counter.items()]
        return f"\n### {title}\n\n| | soni | ulushi |\n|---|---|---|\n" + "\n".join(rows) + "\n"

    md = [f"# Ma'lumotlar auditi (EDA)\n\nManba: `data/train/raw/` ({n} post, {len(by_channel)} kanal, "
          f"{summary['sana_oraligi'][0] if dates else '?'} — {summary['sana_oraligi'][1] if dates else '?'}). "
          "Kategoriya va daraja qoidalar dvigateli bo'yicha (zaif belgi, inson tekshirmagan).\n"]
    md.append(table("Kanallar", summary["kanallar"], n))
    md.append(table("Til", summary["til"], texts))
    md.append(table("Reklama ehtimoli", summary["reklama_ehtimoli"], texts))
    md.append(table("Kategoriya", summary["kategoriya_qoidalar_boyicha"], texts))
    md.append(table("Daraja", summary["daraja"], texts))
    md.append(table("Qoidalar (post soni)", summary["qoidalar"], texts))
    md.append(f"\nDollar (chet el valyutasi) narxli postlar: **{summary['dollar_narx_ulushi']:.1%}**. "
              f"Matn uzunligi: median {summary['matn_uzunligi']['median']} belgi.\n")
    (out_dir / "eda.md").write_text("".join(md), encoding="utf-8")

    print(json.dumps({k: v for k, v in summary.items() if k != "kanal_boyicha_daraja"}, ensure_ascii=False, indent=1))
    print("\nYozildi: models/eda.json, models/eda.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
