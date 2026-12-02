"""Channel-level analysis: look at a channel's history, not only at one post.

Main signal: the same "only today" / "last 3 left" claim repeated on many different days is strong
evidence that the urgency is fake (R-SOXTA-CHEGIRMA, 5-m.). Single-post checkers cannot see this.

    .venv\\Scripts\\python -m app.channel data/train/raw/texnomart.jsonl
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .normalize import fold_key

URGENCY_RULE = "R-SOXTA-CHEGIRMA"
URGENCY_SIGNALS = {"shoshirish", "kamyoblik"}
MIN_DAYS = 3  # the same urgency phrase on at least this many different days -> repeated
LEVEL_WEIGHT = {"QIZIL": 3, "SARIQ": 1, "YASHIL": 0}


def channel_report(posts: list[dict], engine=None, min_days: int = MIN_DAYS) -> dict:
    """posts: dicts with matn, sana (ISO), havola (as written by scripts/collect_telegram.py)."""
    from .rules import get_engine

    engine = engine or get_engine()
    levels = Counter()
    rules = Counter()
    ads = 0
    phrase_days: dict[str, set[str]] = defaultdict(set)
    phrase_posts: dict[str, list[str]] = defaultdict(list)
    phrase_text: dict[str, str] = {}
    worst: list[dict] = []
    for p in posts:
        text = p.get("matn") or ""
        if not text.strip():
            continue
        # channel type (R-IDENT, private ads, 6-m. exception) and the post date (R-AKSIYA-MUDDAT)
        res = engine.analyze(text, channel=p.get("kanal") or p.get("havola"), reference_date=p.get("sana"),
                             reference_source="post sanasi")
        if res.ad_status == "reklama_emas":
            continue
        ads += 1
        levels[res.level] += 1
        for rid in set(res.rule_ids):
            rules[rid] += 1
        day = (p.get("sana") or "")[:10]
        for f in res.findings:
            if f.rule_id != URGENCY_RULE or not (set(f.signal.split("+")) & URGENCY_SIGNALS):
                continue
            for s in f.spans:
                k = fold_key(s.text)
                if not k or any(ch.isdigit() for ch in k) and "%" in k:
                    continue  # discount percentages vary; track urgency wording only
                phrase_text.setdefault(k, s.text)
                if day:
                    phrase_days[k].add(day)
                phrase_posts[k].append(p.get("havola") or "")
        if res.level != "YASHIL":
            worst.append({"havola": p.get("havola"), "sana": day, "daraja": res.level,
                          "qoidalar": res.rule_ids, "matn": text[:160]})

    repeated = []
    for k, days in phrase_days.items():
        if len(days) >= min_days:
            repeated.append({
                "ibora": phrase_text[k],
                "kunlar_soni": len(days),
                "kunlar": sorted(days),
                "postlar": sorted(set(phrase_posts[k]))[:20],
                "izoh": f"«{phrase_text[k]}» {len(days)} xil kunda ishlatilgan: shoshirish soxta bo'lishi mumkin "
                        "(5-m., noto'g'ri reklama). Kuchli dalil, inspektor tekshiradi.",
            })
    repeated.sort(key=lambda r: -r["kunlar_soni"])
    risk = sum(LEVEL_WEIGHT[l] * n for l, n in levels.items()) / max(1, ads)
    worst.sort(key=lambda w: (w["daraja"] != "QIZIL", w["sana"] or ""), reverse=False)
    return {
        "postlar": len(posts),
        "reklama_postlar": ads,
        "daraja": dict(levels),
        "qoidabuzarlik_ulushi": round((levels["QIZIL"] + levels["SARIQ"]) / max(1, ads), 3),
        "xavf_balli": round(risk, 3),  # 0 = clean, 3 = every ad QIZIL
        "qoidalar": dict(rules.most_common()),
        "takroriy_shoshirish": repeated,
        "eng_ogir": worst[:10],
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Kanal tarixi bo'yicha tahlil")
    ap.add_argument("jsonl", help="data/train/raw/<kanal>.jsonl")
    ap.add_argument("--min-days", type=int, default=MIN_DAYS)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    posts = [json.loads(line) for line in Path(args.jsonl).read_text(encoding="utf-8").splitlines() if line.strip()]
    print(json.dumps(channel_report(posts, min_days=args.min_days), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
