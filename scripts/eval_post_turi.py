"""Post type evaluation: data/eval/post_turi.csv (post_id, haqiqiy_tur; labelled by hand) vs the classifier.

Inputs (caption, cover OCR, first 30 s of the transcript) come from the collection step, kept out of git because
captions carry phone numbers: data/train/raw/eval_post_turi/kirishlar.jsonl (one JSON per post: post_id, akkaunt,
manba_turi, caption, ocr, transkript, havola).

    python -I scripts/eval_post_turi.py [--llm deepseek|claude|local|none] [--kirish PATH] [--json OUT]

Prints precision / recall / F1 for the reklama class (noaniq counts as "not reklama" for precision and recall, and
is shown separately: it still goes to the full analysis), a confusion table and every post the classifier got
wrong. The rules-only baseline (no LLM) is computed on the same posts.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TYPES = ("reklama", "noaniq", "oddiy")


def metrics(pairs: list[tuple[str, str]]) -> dict:
    tp = sum(1 for t, p in pairs if t == "reklama" and p == "reklama")
    fp = sum(1 for t, p in pairs if t != "reklama" and p == "reklama")
    fn = sum(1 for t, p in pairs if t == "reklama" and p != "reklama")
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    # "missed": a true ad classified as oddiy is never analysed (noaniq still is)
    missed = sum(1 for t, p in pairs if t == "reklama" and p == "oddiy")
    table = {t: {p: sum(1 for a, b in pairs if a == t and b == p) for p in TYPES} for t in TYPES}
    return {"n": len(pairs), "tp": tp, "fp": fp, "fn": fn, "precision": round(prec, 3), "recall": round(rec, 3),
            "f1": round(f1, 3), "reklama_oddiy_deb": missed,
            "aniqlik": round(sum(1 for t, p in pairs if t == p) / len(pairs), 3) if pairs else 0.0, "jadval": table}


def show(name: str, m: dict) -> None:
    print(f"\n== {name}: n={m['n']}  reklama sinfi: precision {m['precision']:.2f}  recall {m['recall']:.2f}  "
          f"F1 {m['f1']:.2f}  (tp {m['tp']}, fp {m['fp']}, fn {m['fn']})  umumiy aniqlik {m['aniqlik']:.2f}")
    print(f"   haqiqiy reklama 'oddiy' deb tashlab yuborilgan (tahlilsiz qolgan): {m['reklama_oddiy_deb']}")
    print("   haqiqiy \\ model   " + "  ".join(f"{p:>8}" for p in TYPES))
    for t in TYPES:
        print(f"   {t:>16}   " + "  ".join(f"{m['jadval'][t][p]:>8}" for p in TYPES))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default=None, help="LLM_MODE (standart: .env); none = faqat qoidalar")
    ap.add_argument("--kirish", default=str(ROOT / "data/train/raw/eval_post_turi/kirishlar.jsonl"))
    ap.add_argument("--belgilar", default=str(ROOT / "data/eval/post_turi.csv"))
    ap.add_argument("--json", default=str(ROOT / "data/train/raw/eval_post_turi/natija.json"))
    args = ap.parse_args()
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env", override=False)
    except ImportError:
        pass
    import os

    from app.post_turi import classify

    mode = args.llm or os.environ.get("LLM_MODE") or "none"
    labels = {r["post_id"]: r["haqiqiy_tur"] for r in csv.DictReader(open(args.belgilar, encoding="utf-8"))}
    inputs = {}
    for line in open(args.kirish, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            inputs[r["post_id"]] = r
    missing = [p for p in labels if p not in inputs]
    if missing:
        print(f"Kirishi yo'q postlar (o'tkazildi): {missing}", file=sys.stderr)
    backend = None
    if mode != "none":
        from app.llm import make_backend

        backend = make_backend(mode)
    rows, cost, t0 = [], 0.0, time.perf_counter()
    for pid, true in labels.items():
        r = inputs.get(pid)
        if r is None:
            continue
        own = [r["akkaunt"]]
        rules = classify(None, r["manba_turi"], r["caption"], r.get("ocr", ""), r.get("transkript", ""), own=own)
        model = classify(backend, r["manba_turi"], r["caption"], r.get("ocr", ""), r.get("transkript", ""), own=own) \
            if backend else rules
        cost += (model.get("llm") or {}).get("narx_usd", 0.0)
        rows.append({"post_id": pid, "akkaunt": r["akkaunt"], "manba_turi": r["manba_turi"], "havola": r.get("havola"),
                     "haqiqiy": true, "model": model["turi"], "qoidalar": rules["turi"],
                     "reklama_shakli": model.get("reklama_shakli"), "belgi_bor": model.get("belgi_bor"),
                     "sabab": model.get("sabab"), "dalil": model.get("dalil"), "muammolar": model.get("muammolar"),
                     "llm_turi": model.get("llm_turi")})
        print(f"{pid} {r['akkaunt']:<18} haqiqiy={true:<8} model={model['turi']:<8} qoidalar={rules['turi']:<8}"
              + ("" if model["turi"] == true else "  <-- XATO"), flush=True)
    m_model = metrics([(x["haqiqiy"], x["model"]) for x in rows])
    m_rules = metrics([(x["haqiqiy"], x["qoidalar"]) for x in rows])
    show(f"Model ({mode})", m_model)
    if backend:
        show("Faqat qoidalar (LLM'siz)", m_rules)
    errors = [x for x in rows if x["model"] != x["haqiqiy"]]
    print(f"\n== Xatolar ({len(errors)} ta):")
    for x in errors:
        print(f"- {x['akkaunt']} {x['havola']}\n  haqiqiy {x['haqiqiy']}, model {x['model']}"
              + ((f" (LLM: {x['llm_turi']}, tijoriy dalil yo'q)" if (x.get("sabab") or "").startswith("Tijoriy")
                  else f" (LLM: {x['llm_turi']}, iqtibos tekshiruvidan o'tmadi)") if x.get("llm_turi") else "")
              + f"\n  sabab: {x['sabab']}")
    out = {"rejim": mode, "model": getattr(backend, "model", None), "vaqt_s": round(time.perf_counter() - t0, 1),
           "narx_usd": round(cost, 4), "model_natija": m_model, "qoidalar_natija": m_rules, "postlar": rows}
    Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nNatija: {args.json}  (vaqt {out['vaqt_s']} s, narx ${out['narx_usd']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
