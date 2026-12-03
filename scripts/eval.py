"""Evaluate the system on a labelled set (golden CSV, data/golden/README.md columns).

Metrics:
  * level (QIZIL / SARIQ / YASHIL): accuracy, confusion matrix, "flagged" (QIZIL or SARIQ) P/R/F1,
    QIZIL-only P/R/F1;
  * rule ids and articles (multi-label): micro P/R/F1 and a per-rule table;
  * product category: accuracy and confusion table;
  * time per ad (mean, p95);
  * OCR quality against the `matn` column (B-set: the transcription is the ground truth): CER and word recall;
  * variants: "qoidalar" (rules only), "model" (classifier category only), "gibrid" (rules + model);
  * LLM modes (docs/10, 5-bo'lim): --llm local|claude|claude_only (app/llm.py), with rejected (invented)
    articles and quotes, cost per 1000 ads and whether data leaves the country;
  * per category (the gold `kategoriya`): n, level accuracy, QIZIL P/R, unfounded accusations. The new QIZIL items
    sit mostly in easy categories (gambling, dollar prices, vapes): the total must not hide that (docs/11).

Test sets are for measurement only: do not tune rules on them. B009 is excluded by default (R-AKSIYA-MUDDAT was
designed by looking at it, docs/10 5-bo'lim). Per-item results are written only with --details (ids, labels,
predictions; for the leader's review).

Standard sets (docs/11; --toplamlar hammasi), each in its own input mode:
  C_eski   nomzodlar_claude.csv (C001-C025)            post text + OCR of the picture
  C_yangi  qizil_A.csv + qizil_B.csv (C026-C064)        post text + OCR of the picture
  B        nomzodlar_banner.csv (B001-B019, no B009)    OCR only (`matn` = transcription, ground truth for CER)
  B2       nomzodlar_banner2.csv (B020-)                OCR only
  video    video_nomzodlar_A.csv + _B.csv               the video file through POST /api/analyze/video (the same
                                                        endpoint the UI uses, in-process) + the caption (izoh_matn)
The video items (C040-C043, C058-C063) are also in qizil_*.csv (cover + caption): they are scored ONLY in the video
set, every other set drops them, otherwise they would count twice. Results: per set, total, and per category.
Do not compute the final numbers before the leader has confirmed the labels; --tekshir only checks the files.

    .venv\\Scripts\\python -I scripts/eval.py --golden data/golden/nomzodlar_claude.csv --ocr --model models/category_tfidf.joblib
    .venv\\Scripts\\python -I scripts/eval.py --golden data/golden/nomzodlar_banner.csv --ocr-only
    .venv\\Scripts\\python -I scripts/eval.py --golden data/golden/video_nomzodlar_A.csv --video
    .venv\\Scripts\\python -I scripts/eval.py --toplamlar hammasi --model models/category_tfidf.joblib [--tekshir]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

LEVELS = ["QIZIL", "SARIQ", "YASHIL"]
DEFAULT_EXCLUDE = "B009"
GOLDEN = ROOT / "data" / "golden"
# standard sets (docs/11): name -> (CSV files in the golden folder, input mode)
SETS: dict[str, tuple[list[str], str]] = {
    "C_eski": (["nomzodlar_claude.csv"], "matn_rasm"),
    "C_yangi": (["qizil_A.csv", "qizil_B.csv"], "matn_rasm"),
    "B": (["nomzodlar_banner.csv"], "faqat_ocr"),
    "B2": (["nomzodlar_banner2.csv"], "faqat_ocr"),
    "video": (["video_nomzodlar_A.csv", "video_nomzodlar_B.csv"], "video"),
}
SET_MODES = {"matn_rasm": "post matni + rasm OCR", "faqat_ocr": "faqat rasm OCR",
             "video": "video fayli (POST /api/analyze/video) + izoh matni", "matn": "faqat post matni"}
VIDEO_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}


@dataclass
class Item:
    id: str
    text: str
    level: str
    rules: set[str]
    articles: set[str]
    category: str
    language: str
    source_type: str | None
    image: Path | None
    channel: str | None = None
    date: str | None = None
    video: Path | None = None  # video set: the file (`fayl` column)
    video_ref: str = ""  # the `fayl` value as written (for "file not found" messages)


@dataclass
class Prediction:
    level: str
    rules: set[str]
    articles: set[str]
    category: str
    language: str
    ms: float
    ad_status: str = ""
    ocr_text: str | None = None
    llm: dict = field(default_factory=dict)  # LLM mode: calls, rejected findings, tokens, cost
    error: str = ""  # the item could not be analysed (video refused, file missing): counted as YASHIL


@dataclass
class Report:
    name: str
    n: int = 0
    metrics: dict = field(default_factory=dict)


def load_items(path: Path, image_dir: Path | None, exclude: set[str] | None = None) -> list[Item]:
    items = []
    exclude = exclude or set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            level = (row.get("kutilgan_daraja") or "").strip().upper()
            if level not in LEVELS:
                continue  # not labelled yet
            iid = row.get("id", "").strip()
            if iid in exclude:
                continue
            img = None
            fname = (row.get("skrinshot_fayl") or "").strip()
            if image_dir and fname and (image_dir / fname).exists():
                img = image_dir / fname
            link = (row.get("havola") or "").strip()
            m = re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]+)", link)
            vref = (row.get("fayl") or "").strip()
            video = _resolve_file(vref, path.parent) if Path(vref).suffix.lower() in VIDEO_TYPES else None
            items.append(Item(
                id=iid,
                text=row.get("matn") or "",
                level=level,
                rules={r for r in (row.get("qoida_idlar") or "").split() if r.startswith("R-")},
                articles={a.strip() for a in (row.get("moddalar") or "").replace(",", " ").split() if a.strip()},
                category=(row.get("kategoriya") or "").strip() or "boshqa",
                language=(row.get("til") or "").strip(),
                source_type=(row.get("manba_turi") or "").strip() or None,
                image=img,
                channel=(row.get("kanal") or "").strip() or (m.group(1) if m else None),
                date=(row.get("sana") or "").strip() or None,
                video=video,
                video_ref=vref,
            ))
    return items


def _resolve_file(name: str, base: Path) -> Path | None:
    """A file named in a CSV: relative to the repo root (data/raw/video/...), to the CSV folder, or by bare name."""
    if not name:
        return None
    p = Path(name)
    for cand in ([p] if p.is_absolute() else [ROOT / p, base / p, base / p.name]):
        if cand.is_file():
            return cand
    return None


def csv_ids(paths: list[Path]) -> set[str]:
    ids: set[str] = set()
    for p in paths:
        if p.is_file():
            with p.open(encoding="utf-8-sig", newline="") as f:
                ids |= {(row.get("id") or "").strip() for row in csv.DictReader(f)} - {""}
    return ids


def video_ids(golden_dir: Path) -> set[str]:
    """Ids of the video set: scored only there, every other set drops them (docs/11)."""
    return csv_ids([golden_dir / f for f in SETS["video"][0]])


def borrow_source_types(items: list[Item], golden_dir: Path) -> None:
    """The video CSVs have no `manba_turi`: take it from the same post's row in the Telegram sets."""
    need = {it.id for it in items if not it.source_type}
    if not need:
        return
    found: dict[str, str] = {}
    for name in SETS["C_yangi"][0] + SETS["C_eski"][0]:
        p = golden_dir / name
        if not p.is_file():
            continue
        with p.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                iid = (row.get("id") or "").strip()
                if iid in need and (row.get("manba_turi") or "").strip():
                    found.setdefault(iid, row["manba_turi"].strip())
    for it in items:
        if not it.source_type:
            it.source_type = found.get(it.id)


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), "tp": tp, "fp": fp, "fn": fn}


def unfounded(wrong: int, total: int, red_verdicts: int) -> dict:
    """Unfounded accusations: QIZIL verdicts whose gold label is SARIQ or YASHIL (leader)."""
    return {"soni": wrong, "jami": total, "ulushi": round(wrong / total, 3) if total else 0.0,
            "qizil_hukmlar": red_verdicts, "qizil_ichida_ulushi": round(wrong / red_verdicts, 3) if red_verdicts else 0.0}


def multilabel(golds: list[set[str]], preds: list[set[str]]) -> tuple[dict, dict[str, dict]]:
    tp = fp = fn = 0
    per: dict[str, Counter] = defaultdict(Counter)
    for g, p in zip(golds, preds):
        for x in p & g:
            per[x]["tp"] += 1
        for x in p - g:
            per[x]["fp"] += 1
        for x in g - p:
            per[x]["fn"] += 1
        tp += len(p & g)
        fp += len(p - g)
        fn += len(g - p)
    return prf(tp, fp, fn), {k: prf(c["tp"], c["fp"], c["fn"]) for k, c in sorted(per.items())}


# ------------------------------------------------------------------------------------------------ OCR quality

def _norm_ocr(text: str) -> str:
    import unicodedata

    from app.normalize import unify_apostrophes

    t = unify_apostrophes(unicodedata.normalize("NFC", text or "")).lower()
    return " ".join(t.split())


def ocr_quality(gold: str, ocr: str) -> dict:
    """CER (edit distance / gold length; order-sensitive) and word recall (share of gold words found)."""
    from rapidfuzz.distance import Levenshtein

    g, o = _norm_ocr(gold), _norm_ocr(ocr)
    cer = Levenshtein.distance(g, o) / max(1, len(g))
    gw = Counter(w for w in re.findall(r"[\w']+", g) if len(w) >= 2)  # o'zbek: og'riq is one word
    ow = Counter(w for w in re.findall(r"[\w']+", o) if len(w) >= 2)
    found = sum(min(c, ow[w]) for w, c in gw.items())
    return {"cer": round(cer, 3), "soz_recall": round(found / max(1, sum(gw.values())), 3)}


def score(items: list[Item], preds: list[Prediction], name: str) -> Report:
    rep = Report(name, len(items))
    m = rep.metrics
    # level
    conf = {g: Counter() for g in LEVELS}
    for it, pr in zip(items, preds):
        conf[it.level][pr.level] += 1
    m["daraja_aniqligi"] = round(sum(conf[l][l] for l in LEVELS) / max(1, len(items)), 3)
    m["daraja_matritsasi"] = {g: {p: conf[g][p] for p in LEVELS} for g in LEVELS}  # rows: expected
    flag = [(it.level != "YASHIL", pr.level != "YASHIL") for it, pr in zip(items, preds)]
    m["belgilandi"] = prf(sum(g and p for g, p in flag), sum(p and not g for g, p in flag),
                          sum(g and not p for g, p in flag))
    red = [(it.level == "QIZIL", pr.level == "QIZIL") for it, pr in zip(items, preds)]
    m["qizil"] = prf(sum(g and p for g, p in red), sum(p and not g for g, p in red),
                     sum(g and not p for g, p in red))
    # "asossiz ayblov": the system said QIZIL, the gold label is not QIZIL (SARIQ is "tekshiring", not an accusation)
    m["asossiz_ayblov"] = unfounded(sum(pr.level == "QIZIL" and it.level != "QIZIL" for it, pr in zip(items, preds)),
                                    len(items), sum(pr.level == "QIZIL" for pr in preds))
    m["noaniq_sariq_soni"] = {"kutilgan": sum(it.level == "SARIQ" for it in items),
                              "bashorat": sum(pr.level == "SARIQ" for pr in preds)}
    # rules and articles
    m["qoidalar"], m["qoidalar_boyicha"] = multilabel([it.rules for it in items], [pr.rules for pr in preds])
    m["moddalar"], _ = multilabel([it.articles for it in items], [pr.articles for pr in preds])
    # category
    cats = Counter()
    errs: dict[str, Counter] = defaultdict(Counter)
    for it, pr in zip(items, preds):
        cats["ok" if it.category == pr.category else "xato"] += 1
        if it.category != pr.category:
            errs[it.category][pr.category] += 1
    m["kategoriya_aniqligi"] = round(cats["ok"] / max(1, len(items)), 3)
    m["kategoriya_xatolari"] = {g: dict(c) for g, c in sorted(errs.items())}
    m["kategoriya_boyicha"] = by_category(items, preds)
    failed = [it.id for it, pr in zip(items, preds) if pr.error]
    if failed:
        m["tahlil_xatolari"] = {"soni": len(failed), "idlar": failed,
                                "sabablar": {it.id: pr.error for it, pr in zip(items, preds) if pr.error}}
    langs = [it for it in items if it.language]
    if langs:
        ok = sum(1 for it, pr in zip(items, preds) if it.language and it.language == pr.language)
        m["til_aniqligi"] = round(ok / len(langs), 3)
    ms = sorted(pr.ms for pr in preds if not pr.error)  # items that could not be analysed have no time
    if ms:
        m["vaqt_ms"] = {"ortacha": round(statistics.mean(ms), 2),
                        "p95": round(ms[min(len(ms) - 1, int(0.95 * len(ms)))], 2)}
    q = [ocr_quality(it.text, pr.ocr_text) for it, pr in zip(items, preds) if pr.ocr_text is not None and it.text]
    if q:
        m["ocr"] = {"n": len(q), "cer_ortacha": round(statistics.mean(x["cer"] for x in q), 3),
                    "cer_median": round(statistics.median(x["cer"] for x in q), 3),
                    "soz_recall_ortacha": round(statistics.mean(x["soz_recall"] for x in q), 3)}
    llm = [pr.llm for pr in preds if pr.llm]
    if llm:
        calls = sum(x.get("chaqiruvlar", 0) for x in llm)
        cost = sum(x.get("narx_usd", 0.0) for x in llm)
        m["llm"] = {
            "chaqiruvlar": calls,
            "llm_ga_yuborilgan_ulush": round(sum(1 for x in llm if x.get("chaqiruvlar")) / max(1, len(items)), 3),
            "rad_etilgan_topilmalar": sum(x.get("rad_etildi", 0) for x in llm),
            "oylab_topilgan_moddalar": sum(x.get("oylab_topilgan_modda", 0) for x in llm),
            "tasdiqlanmagan_iqtiboslar": sum(x.get("tasdiqlanmagan_iqtibos", 0) for x in llm),
            "xatolar": sum(x.get("xato", 0) for x in llm),
            "kirish_tokenlar": sum(x.get("kirish_tokenlar", 0) for x in llm),
            "chiqish_tokenlar": sum(x.get("chiqish_tokenlar", 0) for x in llm),
            "narx_usd": round(cost, 4),
            "narx_1000_reklama_usd": round(cost / max(1, len(items)) * 1000, 2),
        }
    return rep


def by_category(items: list[Item], preds: list[Prediction]) -> dict[str, dict]:
    """Per gold category: n, expected levels, level accuracy, QIZIL and "flagged" P/R, unfounded accusations."""
    groups: dict[str, list[tuple[Item, Prediction]]] = defaultdict(list)
    for it, pr in zip(items, preds):
        groups[it.category].append((it, pr))
    out = {}
    for cat, pairs in sorted(groups.items()):
        red = [(it.level == "QIZIL", pr.level == "QIZIL") for it, pr in pairs]
        flag = [(it.level != "YASHIL", pr.level != "YASHIL") for it, pr in pairs]
        expected = Counter(it.level for it, _ in pairs)
        out[cat] = {
            "n": len(pairs),
            "kutilgan": {lv: expected[lv] for lv in LEVELS},
            "daraja_aniqligi": round(sum(it.level == pr.level for it, pr in pairs) / len(pairs), 3),
            "qizil": prf(sum(g and p for g, p in red), sum(p and not g for g, p in red),
                         sum(g and not p for g, p in red)),
            "belgilandi": prf(sum(g and p for g, p in flag), sum(p and not g for g, p in flag),
                              sum(g and not p for g, p in flag)),
            "asossiz_ayblov": sum(pr.level == "QIZIL" and it.level != "QIZIL" for it, pr in pairs),
        }
    return out


# ------------------------------------------------------------------------------------------------ runners

def _articles(res) -> set[str]:
    return {str(a) for f in res.findings for a in f.articles}


def _from_report(rep: dict, ms: float) -> Prediction:
    """An API report (models/namuna_natija.json format) as a prediction."""
    found = rep.get("topilmalar") or []
    return Prediction(rep.get("daraja") or "YASHIL", {f["qoida_id"] for f in found if f.get("qoida_id")},
                      {str(a) for f in found for a in (f.get("moddalar") or [])}, rep.get("kategoriya") or "boshqa",
                      rep.get("til") or "", ms, rep.get("reklama_ehtimoli") or "", None, rep.get("llm") or {})


def run_video(items: list[Item], *, model_path: str | None = None, llm: str = "none",
              llm_model: str | None = None) -> list[Prediction]:
    """Video set: every file goes through POST /api/analyze/video of a fresh in-process app (the endpoint the UI
    uses: frames, OCR, merged lines, rules, LLM step), with the caption as izoh_matn. The app gets the same LLM
    model as the other sets (--llm-model; local and Claude alike). Reports are written to a temporary folder, not
    to the analysis history. majburiy=false: the "is it an ad" filter stays on, as for the other sets
    (app/rules.py: the evaluation keeps the filter)."""
    import tempfile

    from fastapi.testclient import TestClient

    from app.api import create_app

    preds: list[Prediction] = []
    with tempfile.TemporaryDirectory(prefix="ai17_eval_") as tmp:
        app = create_app(data_dir=Path(tmp) / "api", kesh_dir=Path(tmp) / "kesh", model_path=model_path or "",
                         llm_mode=llm, llm_model=llm_model, web_dist=Path(tmp) / "web")
        svc = app.state.svc
        if llm != "none" and svc.resolver is None:
            raise RuntimeError(f"LLM rejimi ishga tushmadi: {svc._llm_error}")
        client = TestClient(app, base_url="http://127.0.0.1")  # a loopback Host passes TrustedHostMiddleware
        for it in items:
            if it.video is None:
                ref = it.video_ref or "(fayl ustuni bo'sh)"
                preds.append(Prediction("YASHIL", set(), set(), "boshqa", "", 0.0,
                                        error=f"video fayli topilmadi: {ref}"))
                continue
            params = {"izoh_matn": it.text, "kanal": it.channel, "manba_turi": it.source_type, "sana": it.date,
                      "majburiy": "false"}
            t0 = time.perf_counter()
            r = client.post("/api/analyze/video", content=it.video.read_bytes(),
                            headers={"Content-Type": VIDEO_TYPES[it.video.suffix.lower()]},
                            params={k: v for k, v in params.items() if v})
            ms = (time.perf_counter() - t0) * 1000
            if r.status_code != 200:
                try:
                    detail = r.json().get("detail")
                except ValueError:
                    detail = r.text[:200]
                preds.append(Prediction("YASHIL", set(), set(), "boshqa", "", ms,
                                        error=f"HTTP {r.status_code}: {detail}"))
                continue
            preds.append(_from_report(r.json(), ms))
    return preds


def run_rules(items: list[Item], *, use_ocr: bool, ocr_only: bool = False, model=None, hybrid: bool = False,
              resolver=None, image_opts: dict | None = None) -> list[Prediction]:
    """resolver: optional LLM step (app.llm), called as resolver(text, result, item_meta) -> (result, stats)."""
    from app.rules import get_engine

    eng = get_engine()
    ocr = None
    if use_ocr:
        from app.ocr import get_ocr

        ocr = get_ocr()
    preds = []
    for it in items:
        t0 = time.perf_counter()
        mdl = model if hybrid else None
        ocr_text = None
        banner = it.source_type == "banner"
        reader_stats: dict = {}
        if ocr is not None and it.image is not None:
            from app.ocr import analyze_image

            a = analyze_image(it.image, source_type=it.source_type, channel=it.channel,
                              caption="" if ocr_only else it.text,
                              reference_date=None if banner else it.date, model=mdl, ocr=ocr, engine=eng,
                              **(image_opts or {}))
            res, ocr_text, text = a.result, a.ocr.text, a.result.text
            reader_stats = a.reader
        else:
            text = "" if ocr_only else it.text
            extra = mdl.predict_proba_dict(text) if mdl is not None else None
            res = eng.analyze(text, source_type=it.source_type, channel=it.channel, extra_categories=extra,
                              reference_date=it.date, reference_source="post sanasi" if not banner else "rasm sanasi")
        stats = {}
        if resolver is not None:
            res, stats = resolver(text, res, {"source_type": it.source_type, "channel": it.channel})
        if reader_stats:  # Claude read the photo: one more call, its cost counts too
            stats = dict(stats)
            for k in ("chaqiruvlar", "narx_usd", "kirish_tokenlar", "chiqish_tokenlar"):
                stats[k] = stats.get(k, 0) + reader_stats.get(k, 0)
            stats["foto_oqildi"] = 1
        ms = (time.perf_counter() - t0) * 1000
        preds.append(Prediction(res.level, set(res.rule_ids), _articles(res), res.primary_category, res.language,
                                ms, res.ad_status, ocr_text if ocr_only else None, stats))
    return preds


def run_model(items: list[Item], model) -> list[Prediction]:
    preds = []
    for it in items:
        t0 = time.perf_counter()
        cat = model.predict(it.text)
        ms = (time.perf_counter() - t0) * 1000
        preds.append(Prediction("YASHIL", set(), set(), cat, "", ms))
    return preds


def print_report(rep: Report, only_category: bool = False) -> None:
    m = rep.metrics
    print(f"\n=== {rep.name} (n={rep.n}) ===")
    if not only_category:
        print(f"Daraja aniqligi: {m['daraja_aniqligi']}")
        print("Matritsa (qator = kutilgan, ustun = bashorat):")
        print("          " + "  ".join(f"{l:>6}" for l in LEVELS))
        for g in LEVELS:
            print(f"  {g:>6}  " + "  ".join(f"{m['daraja_matritsasi'][g][p]:>6}" for p in LEVELS))
        b, q = m["belgilandi"], m["qizil"]
        print(f"Belgilandi (QIZIL+SARIQ): P={b['precision']} R={b['recall']} F1={b['f1']}")
        print(f"Faqat QIZIL:              P={q['precision']} R={q['recall']} F1={q['f1']}")
        u = m["asossiz_ayblov"]
        print(f"Asossiz ayblov (QIZIL dedi, belgi QIZIL emas): {u['soni']} ta, reklamalarning {u['ulushi']:.0%}; "
              f"QIZIL hukmlarning {u['qizil_ichida_ulushi']:.0%} ({u['qizil_hukmlar']} tadan)")
        r, a = m["qoidalar"], m["moddalar"]
        print(f"Qoida ID'lari: P={r['precision']} R={r['recall']} F1={r['f1']}   "
              f"Moddalar: P={a['precision']} R={a['recall']} F1={a['f1']}")
        print("Qoida bo'yicha:")
        for rid, v in m["qoidalar_boyicha"].items():
            print(f"  {rid:<22} P={v['precision']:<5} R={v['recall']:<5} (tp={v['tp']} fp={v['fp']} fn={v['fn']})")
    print(f"Kategoriya aniqligi: {m['kategoriya_aniqligi']}")
    if m["kategoriya_xatolari"]:
        print("Kategoriya xatolari (kutilgan -> bashorat: soni):")
        for g, c in m["kategoriya_xatolari"].items():
            print(f"  {g:<20} -> " + ", ".join(f"{p}: {n}" for p, n in c.items()))
    if "til_aniqligi" in m:
        print(f"Til aniqligi: {m['til_aniqligi']}")
    if "ocr" in m:
        o = m["ocr"]
        print(f"OCR (matn ustuniga nisbatan, n={o['n']}): CER o'rtacha {o['cer_ortacha']}, median {o['cer_median']}; "
              f"so'z recall {o['soz_recall_ortacha']}")
    if "llm" in m:
        x = m["llm"]
        print(f"LLM: {x['chaqiruvlar']} chaqiruv ({x['llm_ga_yuborilgan_ulush']:.0%} reklama), rad etilgan topilma "
              f"{x['rad_etilgan_topilmalar']} (o'ylab topilgan modda {x['oylab_topilgan_moddalar']}, tasdiqlanmagan "
              f"iqtibos {x['tasdiqlanmagan_iqtiboslar']}), xato {x['xatolar']}, narx ${x['narx_usd']} "
              f"(1000 reklama ≈ ${x['narx_1000_reklama_usd']})")
    if "vaqt_ms" in m:
        print(f"Vaqt: o'rtacha {m['vaqt_ms']['ortacha']} ms, p95 {m['vaqt_ms']['p95']} ms")
    if "tahlil_xatolari" in m:
        x = m["tahlil_xatolari"]
        print(f"Tahlil qilinmadi ({x['soni']} ta, YASHIL deb sanaldi): "
              + "; ".join(f"{k}: {v}" for k, v in x["sabablar"].items()))
    if not only_category:
        print_categories(m["kategoriya_boyicha"])


def print_categories(cats: dict[str, dict], title: str = "Toifa bo'yicha (kutilgan kategoriya)") -> None:
    print(f"{title}:")
    print(f"  {'toifa':<20} {'n':>3}  {'Q/S/Y':>8}  {'daraja':>6}  {'QIZIL P/R (tp/fp/fn)':<24} "
          f"{'belgilandi R':>12}  {'asossiz':>7}")
    for cat, c in cats.items():
        k, q, b = c["kutilgan"], c["qizil"], c["belgilandi"]
        qs = (f"{q['precision']:.2f}/{q['recall']:.2f} ({q['tp']}/{q['fp']}/{q['fn']})"
              if q["tp"] + q["fp"] + q["fn"] else "-")
        br = f"{b['recall']:.2f}" if b["tp"] + b["fn"] else "-"  # no QIZIL/SARIQ expected: recall undefined
        lv = f"{k['QIZIL']}/{k['SARIQ']}/{k['YASHIL']}"
        print(f"  {cat:<20} {c['n']:>3}  {lv:>8}  {c['daraja_aniqligi']:>6.2f}  {qs:<24} {br:>12}  "
              f"{c['asossiz_ayblov']:>7}")


def print_sets(rows: dict[str, dict]) -> None:
    print("\n=== To'plamlar bo'yicha ===")
    print("  " + "to'plam".ljust(9) + f" {'n':>3}  {'daraja':>6}  {'QIZIL P/R/F1':<17} {'belgilandi F1':>13}  "
          f"{'asossiz':>7}  {'qoida F1':>8}  {'modda F1':>8}  {'vaqt ms':>8}")
    for name, m in rows.items():
        q = m["qizil"]
        print(f"  {name:<9} {m['n']:>3}  {m['daraja_aniqligi']:>6.2f}  "
              f"{q['precision']:.2f}/{q['recall']:.2f}/{q['f1']:.2f}{'':<3} {m['belgilandi']['f1']:>13.2f}  "
              f"{m['asossiz_ayblov']['soni']:>7}  {m['qoidalar']['f1']:>8.2f}  {m['moddalar']['f1']:>8.2f}  "
              f"{(m.get('vaqt_ms') or {}).get('ortacha', 0):>8.0f}")


def _variant_name(llm: str, llm_model: str | None, model) -> str:
    if llm != "none":
        return f"llm:{llm}" + (f":{llm_model}" if llm_model else "")
    return "gibrid" if model is not None else "qoidalar"


def repo_path(p: str | Path) -> str:
    """A path inside the project as repo-relative POSIX text: the reports go to the public repo, so no local folder
    names. A path outside the project stays as given."""
    try:
        return Path(p).resolve().relative_to(ROOT).as_posix()
    except (ValueError, OSError):
        return str(p)


def default_sets_out(llm: str, llm_model: str | None, claude_reads: bool) -> Path:
    name = "eval_toplamlar" + (f"_{llm}" if llm != "none" else "") + (f"_{llm_model}" if llm_model else "") \
        + ("_oqish" if claude_reads else "")
    return ROOT / "models" / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', name)}.json"


def load_set(name: str, golden_dir: Path, image_dir: Path, exclude: set[str], videos: set[str]
             ) -> tuple[list[Item], list[str], list[str]]:
    """Items of a standard set -> (items, missing CSV files, ids moved to the video set)."""
    files, mode = SETS[name]
    paths = [golden_dir / f for f in files]
    missing = [p.name for p in paths if not p.is_file()]
    moved = sorted(csv_ids(paths) & videos) if mode != "video" else []
    drop = set(exclude) | (videos if mode != "video" else set())
    items: list[Item] = []
    for p in paths:
        if p.is_file():
            items += load_items(p, image_dir if mode != "video" else None, drop)
    if mode == "video":
        borrow_source_types(items, golden_dir)
    return items, missing, moved


def check_items(name: str, mode: str, items: list[Item], missing: list[str], moved: list[str]) -> list[str]:
    """--tekshir: files and columns only, nothing is analysed (no labels are compared). -> problems found."""
    problems = [f"{name}: CSV yo'q: {f}" for f in missing]
    line = f"{name:<8} {len(items):>3} ta belgilangan ({SET_MODES[mode]})"
    if moved:
        line += f"; video to'plamiga o'tkazildi: {', '.join(moved)}"
    if mode == "video":
        import cv2

        for it in items:
            if it.video is None:
                ref = it.video_ref or "fayl ustuni bo'sh"
                problems.append(f"{name}: {it.id} video fayli topilmadi ({ref})")
                continue
            cap = cv2.VideoCapture(str(it.video))
            fps = cap.get(cv2.CAP_PROP_FPS) or 0
            frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            cap.release()
            sec = frames / fps if fps else 0
            size = it.video.stat().st_size / 1e6
            if sec > 180 or size > 100:
                problems.append(f"{name}: {it.id} API chegarasidan oshadi ({sec:.0f} s, {size:.0f} MB)")
            if not it.source_type:
                problems.append(f"{name}: {it.id} manba_turi topilmadi")
        line += f"; videolar: {sum(1 for it in items if it.video)}/{len(items)}"
    else:
        no_img = [it.id for it in items if it.image is None]
        line += f"; rasmi bor: {len(items) - len(no_img)}"
        if mode == "faqat_ocr" and no_img:
            problems.append(f"{name}: rasmi yo'q (faqat OCR rejimida bo'sh matn): {', '.join(no_img)}")
    print(line)
    return problems


def run_sets(args, names: list[str], exclude: set[str], model, resolver, image_opts: dict) -> int:
    golden_dir, image_dir = Path(args.golden_dir), Path(args.images)
    videos = video_ids(golden_dir)
    variant = _variant_name(args.llm, args.llm_model, model)
    loaded = {name: load_set(name, golden_dir, image_dir, exclude, videos) for name in names}
    if args.tekshir:
        problems = [p for name, (items, missing, moved) in loaded.items()
                    for p in check_items(name, SETS[name][1], items, missing, moved)]
        print("\n" + ("Muammo yo'q: fayllar va ustunlar joyida (tahlil qilinmadi)." if not problems
                      else "Muammolar:\n  " + "\n  ".join(problems)))
        return 1 if problems else 0
    per_set: dict[str, dict] = {}
    all_items: list[Item] = []
    all_preds: list[Prediction] = []
    details: list[list] = []
    for name, (items, missing, moved) in loaded.items():
        if missing:
            print(f"\n{name}: CSV yo'q ({', '.join(missing)})" + (", o'tkazib yuborildi" if not items else ""))
        if not items:
            continue
        mode = SETS[name][1]
        if moved:
            print(f"\n{name}: video to'plamida baholanadi, bu yerdan chiqarildi: {', '.join(moved)}")
        if mode == "video":
            preds = run_video(items, model_path=args.model, llm=args.llm, llm_model=args.llm_model)
        else:
            preds = run_rules(items, use_ocr=True, ocr_only=(mode == "faqat_ocr"), model=model,
                              hybrid=model is not None, resolver=resolver, image_opts=image_opts)
        rep = score(items, preds, f"{name}: {variant} ({SET_MODES[mode]})")
        print_report(rep)
        per_set[name] = {"fayllar": SETS[name][0], "rejim": mode, "video_toplamiga_otdi": moved, "n": rep.n,
                         **rep.metrics}
        all_items += items
        all_preds += preds
        for it, pr in zip(items, preds):
            details.append([name, it.id, it.category, it.level, pr.level, " ".join(sorted(it.rules)),
                            " ".join(sorted(pr.rules)), pr.category, pr.ad_status, pr.error])
    if not all_items:
        print("Belgilangan yozuv topilmadi")
        return 1
    total = score(all_items, all_preds, f"umumiy: {variant}")
    print_report(total)
    print_sets({**per_set, "umumiy": {"n": total.n, **total.metrics}})
    print()
    print_categories(total.metrics["kategoriya_boyicha"], "Toifa bo'yicha (barcha to'plamlar)")
    out = Path(args.out) if args.out else default_sets_out(args.llm, args.llm_model, args.claude_oqish)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "turi": "toplamlar", "variant": variant, "golden_papka": repo_path(golden_dir), "model": args.model,
        "chiqarildi": sorted(exclude), "video_toplamida": sorted(videos), "llm": args.llm,
        "llm_model": args.llm_model, "tamoyil": args.tamoyil, "mayda_shrift": args.mayda_shrift,
        "claude_oqish": args.claude_oqish, "toplamlar": per_set, "umumiy": {"n": total.n, **total.metrics},
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nHisobot: {out}")
    if args.details:
        with Path(args.details).open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["toplam", "id", "kategoriya", "kutilgan_daraja", "bashorat_daraja", "kutilgan_qoidalar",
                        "bashorat_qoidalar", "bashorat_kategoriya", "reklama_ehtimoli", "xato"])
            w.writerows(details)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Oltin to'plamda baholash")
    ap.add_argument("--golden", default=str(ROOT / "data" / "golden" / "belgilash_shabloni.csv"))
    ap.add_argument("--images", default=str(ROOT / "data" / "golden" / "skrinshotlar"))
    ap.add_argument("--ocr", action="store_true", help="skrinshot bo'lsa OCR matnini ham qo'shish (matn + rasm)")
    ap.add_argument("--ocr-only", action="store_true",
                    help="faqat OCR matni (B-to'plam: `matn` ustuni OCR uchun haqiqat, tizimga berilmaydi)")
    ap.add_argument("--video", action="store_true",
                    help="--golden video CSV: har bir fayl POST /api/analyze/video yo'li bilan, izoh matni bilan")
    ap.add_argument("--toplamlar", help="standart to'plamlar, har biri o'z rejimida: hammasi yoki vergul bilan "
                                        "(" + ", ".join(SETS) + ")")
    ap.add_argument("--golden-dir", default=str(GOLDEN), help="--toplamlar uchun CSV papkasi")
    ap.add_argument("--tekshir", action="store_true",
                    help="faqat fayllar va ustunlarni tekshirish (tahlil qilinmaydi, raqam hisoblanmaydi)")
    ap.add_argument("--model", help="kategoriya klassifikatori (models/*.joblib)")
    ap.add_argument("--exclude", default=DEFAULT_EXCLUDE, help="hisobga olinmaydigan ID'lar, vergul bilan")
    ap.add_argument("--llm", choices=["none", "local", "claude", "claude_only", "rules", "ollama", "deepseek"], default="none",
                    help="noaniq holatlarni kim hal qiladi (docs/10, 5-bo'lim)")
    ap.add_argument("--llm-model", help="Claude: haiku | sonnet | opus (yoki to'liq model ID); lokal: Ollama modeli")
    ap.add_argument("--claude-oqish", action="store_true",
                    help="--llm claude bilan: qiyin kamera fotosini Claude o'qiydi (B-to'plam: zaxira bilan va zaxirasiz)")
    ap.add_argument("--tamoyil", choices=["yangi", "eski", "yoq"], default="yangi",
                    help="mayda ogohlantirish tamoyili: yangi (lider, 2-qaror), eski (1-versiya), yoq (diagnostika)")
    ap.add_argument("--mayda-shrift", choices=["yangi", "eski", "yoq"], default="yangi",
                    help="R-YASHIRIN-SHART mayda shrift: yangi (faqat shart belgisi), eski (har qanday), yoq")
    ap.add_argument("--out", help="hisobot JSON (standart: models/eval_report.json; --toplamlar bilan "
                                  "models/eval_toplamlar[_rejim].json)")
    ap.add_argument("--details", help="har bir yozuv natijasini shu CSV ga yozish (id, kutilgan, bashorat)")
    args = ap.parse_args(argv)
    from app.llm import normalize_mode

    args.llm = normalize_mode(args.llm)  # rules -> none, ollama -> local
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    exclude = {x.strip() for x in (args.exclude or "").split(",") if x.strip()}
    names: list[str] = []
    items: list[Item] = []
    moved: list[str] = []
    use_ocr = args.ocr or args.ocr_only
    if args.toplamlar:
        names = list(SETS) if args.toplamlar.strip() == "hammasi" else \
            [x.strip() for x in args.toplamlar.split(",") if x.strip()]
        unknown = [n for n in names if n not in SETS]
        if unknown:
            print(f"Noma'lum to'plam: {', '.join(unknown)} (bor: {', '.join(SETS)})")
            return 1
        if args.video or use_ocr:
            print("--toplamlar bilan har bir to'plam o'z rejimida ishlaydi: --video, --ocr, --ocr-only berilmaydi")
            return 1
        if args.tekshir:
            return run_sets(args, names, exclude, None, None, {})
    else:
        if args.video and use_ocr:
            print("--video bilan --ocr va --ocr-only berilmaydi")
            return 1
        golden = Path(args.golden)
        items = load_items(golden, Path(args.images) if use_ocr else None, exclude)
        if args.video:
            borrow_source_types(items, golden.parent)
        else:  # video items are scored only in the video set (docs/11)
            moved = sorted(video_ids(golden.parent) & {it.id for it in items})
            items = [it for it in items if it.id not in moved]
        if not items:
            print(f"Belgilangan yozuv topilmadi: {args.golden} (kutilgan_daraja ustuni bo'sh?)")
            return 1
        mode = "video" if args.video else "faqat_ocr" if args.ocr_only else "matn_rasm" if args.ocr else "matn"
        if args.tekshir:
            problems = check_items(golden.name, mode, items, [], moved)
            print("\n" + ("Muammo yo'q: fayllar va ustunlar joyida (tahlil qilinmadi)." if not problems
                          else "Muammolar:\n  " + "\n  ".join(problems)))
            return 1 if problems else 0
        if args.ocr_only:
            missing = [it.id for it in items if it.image is None]
            if missing:
                print(f"Rasmi yo'q yozuvlar (faqat OCR rejimida bo'sh matn): {', '.join(missing)}")
        print(f"{len(items)} ta belgilangan yozuv: {args.golden}"
              + (f", rasmlari bor: {sum(1 for it in items if it.image)}" if use_ocr else "")
              + (f", videolari bor: {sum(1 for it in items if it.video)}" if args.video else "")
              + (f"; chiqarildi: {', '.join(sorted(exclude))}" if exclude else "")
              + (f"; video to'plamida baholanadi: {', '.join(moved)}" if moved else ""))

    model = None
    if args.model:
        from app.classifier import load_model

        model = load_model(args.model)

    if args.llm != "none":  # the report names the model actually used, Claude by full ID (/api/benchmark)
        from app.llm import load_api_key, model_name

        load_api_key()  # .env may set LLM_MODEL, as for the API (nothing is printed)
        args.llm_model = model_name(args.llm, args.llm_model)

    resolver = None
    if args.llm != "none" and not args.video:  # the video path uses the API's own LLM step
        from app.llm import LLMError, make_resolver

        try:
            resolver = make_resolver(args.llm, args.llm_model)
        except LLMError as e:
            print(f"LLM rejimi ishga tushmadi: {e}")
            return 1

    image_opts = {"small_print_policy": args.tamoyil, "small_print_finding": args.mayda_shrift}
    if args.claude_oqish:
        if args.llm != "claude":
            print("--claude-oqish faqat --llm claude bilan ishlaydi")
            return 1
        from app.llm import LLMError, make_image_reader

        try:
            image_opts["reader"] = make_image_reader(args.llm_model)
        except LLMError as e:
            print(f"Claude o'quvchisi ishga tushmadi: {e}")
            return 1
    if names:
        try:
            return run_sets(args, names, exclude, model, resolver, image_opts)
        except RuntimeError as e:
            print(str(e))
            return 1
    reports = []
    if args.video:
        try:
            preds = run_video(items, model_path=args.model, llm=args.llm, llm_model=args.llm_model)
        except RuntimeError as e:
            print(str(e))
            return 1
        variants = [(_variant_name(args.llm, args.llm_model, model), preds)]
    elif args.llm != "none":
        variants = [(_variant_name(args.llm, args.llm_model, model),
                     run_rules(items, use_ocr=use_ocr, ocr_only=args.ocr_only, model=model,
                               hybrid=model is not None, resolver=resolver, image_opts=image_opts))]
    else:
        variants = [("qoidalar", run_rules(items, use_ocr=use_ocr, ocr_only=args.ocr_only, image_opts=image_opts))]
        if model is not None:
            variants.append(("model", run_model(items, model)))
            variants.append(("gibrid", run_rules(items, use_ocr=use_ocr, ocr_only=args.ocr_only, model=model,
                                                 hybrid=True, image_opts=image_opts)))
    for name, preds in variants:
        rep = score(items, preds, name)
        print_report(rep, only_category=(name == "model"))
        reports.append({"variant": name, "n": rep.n, **rep.metrics})
        if args.details and name != "model":
            path = Path(args.details)
            if len(variants) > 1 and name != variants[0][0]:
                path = path.with_name(f"{path.stem}_{name.replace(':', '_')}{path.suffix}")
            with path.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["id", "kutilgan_daraja", "bashorat_daraja", "kutilgan_qoidalar", "bashorat_qoidalar",
                            "kutilgan_kategoriya", "bashorat_kategoriya", "reklama_ehtimoli", "cer", "xato"])
                for it, pr in zip(items, preds):
                    cer = ocr_quality(it.text, pr.ocr_text)["cer"] if pr.ocr_text is not None and it.text else ""
                    w.writerow([it.id, it.level, pr.level, " ".join(sorted(it.rules)), " ".join(sorted(pr.rules)),
                                it.category, pr.category, pr.ad_status, cer, pr.error])
    out = Path(args.out) if args.out else ROOT / "models" / "eval_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"golden": repo_path(args.golden), "ocr": use_ocr, "faqat_ocr": args.ocr_only,
                               "video": args.video,
                               "chiqarildi": sorted(exclude), "video_toplamida": moved, "llm": args.llm,
                               "llm_model": args.llm_model, "tamoyil": args.tamoyil,
                               "mayda_shrift": args.mayda_shrift, "claude_oqish": args.claude_oqish,
                               "natijalar": reports}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nHisobot: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
