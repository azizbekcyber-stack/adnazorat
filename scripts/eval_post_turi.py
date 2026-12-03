"""Post type evaluation: data/eval/post_turi.csv (post_id, haqiqiy_tur; labelled by hand) vs the classifier.

Inputs (caption, cover OCR, first 30 s of the transcript) come from the collection step, kept out of git because
captions carry phone numbers: data/train/raw/eval_post_turi/kirishlar.jsonl (one JSON per post: post_id, akkaunt,
manba_turi, caption, ocr, transkript, havola).

    python -I scripts/eval_post_turi.py [--llm deepseek|claude|local|none] [--kirish PATH] [--json OUT]

Prints precision / recall / F1 for the reklama class (noaniq counts as "not reklama" for precision and recall, and
is shown separately: it still goes to the full analysis), a confusion table and every post the classifier got
wrong. The rules-only baseline (no LLM) is computed on the same posts.

"Yashirin reklama ehtimoli" (native integration, app/native_ad.py) is evaluated separately: it needs the whole video
(screen text with times, the full transcript), so it uses the post's stored report (the alert's current version,
else the newest report). Truth: haqiqiy_tur == yashirin_reklama_ehtimoli. Rows with an empty haqiqiy_tur are
candidates the team still has to label: they are listed with the current prediction, not counted.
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
NATIVE = "yashirin_reklama_ehtimoli"
DATA = ROOT / "data/train/raw/api"


def post_types(data: Path = DATA) -> dict[str, str]:
    """post id -> the system's current classification (an alert's first, then the monitor's lists and link checks)."""
    out: dict[str, str] = {}
    log = data / "monitoring/postlar.jsonl"
    for line in log.open(encoding="utf-8") if log.exists() else []:
        r = json.loads(line)
        if (r.get("tasnif") or {}).get("turi"):
            out[str(r.get("id"))] = r["tasnif"]["turi"]
    for f in (data / "tekshiruvlar").glob("*.json"):
        for p in json.loads(f.read_text(encoding="utf-8")).get("postlar") or []:
            if p.get("tur"):
                out.setdefault(str(p.get("post_id")), p["tur"])
    plain = data / "monitoring/tasnif_postlar.jsonl"
    for line in plain.open(encoding="utf-8") if plain.exists() else []:
        r = json.loads(line)
        out[str(r.get("post_id"))] = r.get("inspektor_turi") or (r.get("tasnif") or {}).get("turi") or out.get(str(r.get("post_id")))
    for f in (data / "monitoring/alerts").glob("*.json"):
        a = json.loads(f.read_text(encoding="utf-8"))
        if (a.get("tasnif") or {}).get("turi"):
            out[str(a.get("post_id"))] = a["tasnif"].get("inspektor_turi") or a["tasnif"]["turi"]
    return out


def post_reports(data: Path = DATA) -> dict[str, str]:
    """post id -> its current report id: an alert's current version first, then the monitor's log and the link checks
    (the newest report wins)."""
    out: dict[str, tuple[str, str]] = {}

    def put(pid, rid, when):
        if pid and rid and (str(pid) not in out or when > out[str(pid)][1]):
            out[str(pid)] = (rid, when)

    for line in (data / "monitoring/postlar.jsonl").open(encoding="utf-8") if (data / "monitoring/postlar.jsonl").exists() else []:
        r = json.loads(line)
        put(r.get("id"), r.get("hisobot"), r.get("vaqt") or "")
    for f in (data / "tekshiruvlar").glob("*.json"):
        rec = json.loads(f.read_text(encoding="utf-8"))
        for p in rec.get("postlar") or []:
            put(p.get("post_id"), p.get("hisobot"), rec.get("tugagan") or "")
    for f in (data / "monitoring/alerts").glob("*.json"):
        a = json.loads(f.read_text(encoding="utf-8"))
        put(a.get("post_id"), a.get("hisobot_id"), "~" + (a.get("ozgartirilgan") or a.get("yaratilgan") or ""))  # wins
    return {k: v[0] for k, v in out.items()}


def native_eval(labels: dict[str, str], backend=None, data: Path = DATA) -> dict:
    """Precision / recall of the "yashirin reklama ehtimoli" category on the labelled rows that have a stored video
    report; unlabelled rows are listed with the prediction (for the team to label)."""
    from app.native_ad import native_check

    reps, kinds = post_reports(data), post_types(data)
    rows = []
    for pid, true in labels.items():
        rid = reps.get(pid)
        path = data / "reports" / f"{rid}.json" if rid else None
        if path is None or not path.exists():
            continue
        r = json.loads(path.read_text(encoding="utf-8"))
        if r.get("kirish_turi") != "video":
            continue
        n = r.get("yashirin_reklama") if backend is None and r.get("yashirin_reklama") else \
            native_check(r, owner=[r.get("kanal") or ""], backend=backend)
        kind = kinds.get(pid)
        # a post the system already classified as an ad is an explicit ad (its own alert), not this category
        model = "reklama (aniq)" if kind == "reklama" else NATIVE if n.get("xulosa") else "boshqa"
        rows.append({"post_id": pid, "akkaunt": r.get("kanal"), "hisobot": rid, "haqiqiy": true or None,
                     "tasnif": kind, "model": model, "belgilar": "".join(
                         s["kod"] for s in n["belgilar"] if s["bor"]), "brend": n.get("brend")})
    lab = [x for x in rows if x["haqiqiy"]]
    tp = sum(1 for x in lab if x["haqiqiy"] == NATIVE and x["model"] == NATIVE)
    fp = sum(1 for x in lab if x["haqiqiy"] != NATIVE and x["model"] == NATIVE)
    fn = sum(1 for x in lab if x["haqiqiy"] == NATIVE and x["model"] != NATIVE)
    return {"n": len(lab), "tp": tp, "fp": fp, "fn": fn,
            "precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None,
            "ijobiy_belgilangan": sum(1 for x in lab if x["haqiqiy"] == NATIVE),
            "belgilanmagan": [x for x in rows if not x["haqiqiy"]], "postlar": rows}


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
    all_labels = {r["post_id"]: (r["haqiqiy_tur"] or "").strip() for r in csv.DictReader(open(args.belgilar, encoding="utf-8"))}
    labels = {k: v for k, v in all_labels.items() if v and v != NATIVE}  # the reklama / noaniq / oddiy evaluation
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
    nat = native_eval(all_labels, backend)
    print(f"\n== Yashirin reklama ehtimoli (native integratsiya): belgilangan n={nat['n']} "
          f"(ijobiy {nat['ijobiy_belgilangan']}), tp {nat['tp']}, fp {nat['fp']}, fn {nat['fn']}")
    print(f"   precision {nat['precision'] if nat['precision'] is not None else '— (model ijobiy demagan)'}  "
          f"recall {nat['recall'] if nat['recall'] is not None else '— (ijobiy belgilangan misol yoq)'}")
    if nat["belgilanmagan"]:
        print(f"   Jamoa belgilashi kerak ({len(nat['belgilanmagan'])} ta; haqiqiy_tur bo'sh):")
        for x in nat["belgilanmagan"]:
            print(f"   - {x['post_id']} {x['akkaunt']:<18} model: {x['model']:<26} belgilar: {x['belgilar'] or '-'}"
                  f" brend: {x['brend'] or '-'}")
    out = {"rejim": mode, "model": getattr(backend, "model", None), "vaqt_s": round(time.perf_counter() - t0, 1),
           "narx_usd": round(cost, 4), "model_natija": m_model, "qoidalar_natija": m_rules, "postlar": rows,
           "yashirin_reklama_natija": nat}
    Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nNatija: {args.json}  (vaqt {out['vaqt_s']} s, narx ${out['narx_usd']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
