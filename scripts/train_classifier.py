"""Train the ad category classifier (docs/10, "Model A") on collected Telegram posts.

Data: data/train/raw/*.jsonl (scripts/collect_telegram.py).
Labels, highest priority first:
  1. --labels FILE: JSONL {"havola": ..., "kategoriya": ...} from the LLM teacher or from people;
  2. weak labels: rule engine ("reklama emas" filter, paid-post markers, lexicon categories) plus a
     channel prior (news and sport channels -> "reklama_emas" unless the post is marked as an ad).
Then: dedupe identical texts, drop near-empty posts, keep classes with enough examples, stratified
split (seed 42), train, evaluate on the held-out part, save model + metrics + top features (XAI).
Re-running on the same data gives the same model and numbers.

    .venv\\Scripts\\python -I scripts/train_classifier.py --kind tfidf
    .venv\\Scripts\\python -I scripts/train_classifier.py --kind embedding --encoder intfloat/multilingual-e5-small
    .venv\\Scripts\\python -I scripts/train_classifier.py --kind tfidf --labels data/train/labels_llm.jsonl

Note: metrics on the held-out split measure agreement with the (weak) labels, not truth. The real
benchmark is scripts/eval.py on the golden set.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SEED = 42
MIN_CHARS = 25
MIN_PER_CLASS = 12
# channel groups from data/train/kanallar.txt (docs/11)
CHANNEL_PRIOR = {
    "texnomart": "boshqa", "uzum_market": "boshqa", "asaxiyuz": "boshqa",
    "anorbank": "moliya_kredit",
    "uybor": "kochmas_mulk_avto", "muradbuildings": "kochmas_mulk_avto", "uysot_uz": "kochmas_mulk_avto",
    "avtoelonuz": "kochmas_mulk_avto", "mashina_bozori": "kochmas_mulk_avto",
    "dorixona_uz": "dori", "arzonapteka": "dori", "tabobat": "xalq_tabobati", "salomatlik": None,
    "pdpuz": "boshqa", "najottalim": "boshqa",
    "daryo": "reklama_emas", "gazetauz": "reklama_emas", "spotuz": "reklama_emas", "kunuzofficial": "reklama_emas",
    "kunuz": "reklama_emas", "qalampir": "reklama_emas", "zamonuz": "reklama_emas", "uzreport": "reklama_emas",
    "xushnudbek": "reklama_emas", "stadionuz": "reklama_emas", "futboluz": "reklama_emas",
}


# Masked before training and prediction (app/classifier.preprocess): channel and shop names, and the
# paid-post marker used for weak labelling. Otherwise the model learns "which channel" (XAI showed
# "arzonapteka", "uysot", "anorbank", "reklama" as top features) instead of "what is advertised".
BRAND_MASK = [
    "asaxiy", "texnomart", "uzum", "anorbank", "anor bank", "uysot", "murad", "buildings", "uybor", "pdp",
    "najot", "daryo", "kunuz", "kun.uz", "gazeta", "spot", "qalampir", "zamon", "uzreport", "xushnudbek",
    "stadion", "futboluz", "dorixona_uz", "arzonapteka", "arzon apteka", "salomatlik", "tabobat", "avtoelon",
    "mashina bozori", "moshinabozor", "reklama", "реклама",
    # social-network footers of channels ("Telegram | Instagram | YouTube", app store links)
    "telegram", "instagram", "youtube", "facebook", "tiktok", "playmarket", "play market", "google play",
    "appstore", "app store", "pinned", "rasmiy kanal", "obuna boling",
]
# Telegram service messages are not posts
SERVICE_RE = r"^(?:pinned\b|channel (?:created|photo|name)|kanal (?:yaratildi|rasmi))"


def build_mask(channel_file: Path) -> tuple[str, ...]:
    from app.normalize import fold_key

    names = list(BRAND_MASK)
    if channel_file.exists():
        names += [line.split("#", 1)[0].strip() for line in channel_file.read_text(encoding="utf-8").splitlines()]
    return tuple(sorted({fold_key(n).replace("_", " ").strip() for n in names if n.strip()} |
                        {fold_key(n).strip() for n in names if n.strip()}))


def load_posts(raw_dir: Path) -> list[dict]:
    posts = []
    for path in sorted(raw_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                posts.append(json.loads(line))
    return posts


def weak_label(post: dict, engine) -> tuple[str | None, str]:
    """(label, source) for one post. None = too uncertain, skip."""
    from app.normalize import fold

    text = post.get("matn") or ""
    key = fold(text).key
    prior = CHANNEL_PRIOR.get((post.get("kanal") or "").lower())
    marked = any(rx.search(key) for rx in engine.ad_detection["markers"])
    if prior == "reklama_emas" and not marked:
        return "reklama_emas", "kanal"
    res = engine.analyze(text)
    if res.ad_status == "reklama_emas" and not marked:
        return "reklama_emas", "qoida"
    if res.primary_category not in ("boshqa", "reklama_emas"):
        return res.primary_category, "lugat"
    if prior and prior != "reklama_emas":
        return prior, "kanal"
    if marked or res.ad_status == "reklama":
        return "boshqa", "qoida"
    return None, "noaniq"


def build_dataset(posts: list[dict], labels_file: Path | None) -> tuple[list[str], list[str], dict]:
    from app.classifier import preprocess
    from app.rules import get_engine

    engine = get_engine()
    override = {}
    if labels_file:
        for line in labels_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                override[d["havola"]] = d["kategoriya"]
    texts, labels, seen = [], [], set()
    sources = Counter()
    skipped = Counter()
    import re

    service = re.compile(SERVICE_RE, re.I)
    for p in posts:
        text = (p.get("matn") or "").strip()
        if len(text) < MIN_CHARS:
            skipped["qisqa"] += 1
            continue
        if service.match(text):
            skipped["xizmat_xabari"] += 1
            continue
        k = preprocess(text)
        if k in seen:
            skipped["takror"] += 1
            continue
        seen.add(k)
        if p.get("havola") in override:
            lbl, src = override[p["havola"]], "belgilangan"
        else:
            lbl, src = weak_label(p, engine)
        if lbl is None:
            skipped["noaniq"] += 1
            continue
        texts.append(text)
        labels.append(lbl)
        sources[src] += 1
    counts = Counter(labels)
    keep = {c for c, n in counts.items() if n >= MIN_PER_CLASS}
    dropped = {c: n for c, n in counts.items() if c not in keep}
    pairs = [(t, l) for t, l in zip(texts, labels) if l in keep]
    info = {"manbalar": dict(sources), "tashlandi": dict(skipped), "kam_sinflar_tashlandi": dropped,
            "sinflar": dict(Counter(l for _, l in pairs))}
    return [t for t, _ in pairs], [l for _, l in pairs], info


def make_tfidf():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import FeatureUnion

    return FeatureUnion([
        ("word", TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=2, max_features=50000,
                                 sublinear_tf=True, token_pattern=r"(?u)\b\w\w+\b")),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2, max_features=120000,
                                 sublinear_tf=True)),
    ])


def train(kind: str, texts: list[str], labels: list[str], encoder: str, test_size: float,
          mask: tuple[str, ...] = ()) -> tuple[dict, dict]:
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import classification_report, confusion_matrix
    from sklearn.model_selection import train_test_split

    from app.classifier import mask_raw, preprocess

    x_tr, x_te, y_tr, y_te = train_test_split(texts, labels, test_size=test_size, random_state=SEED,
                                              stratify=labels)
    t0 = time.perf_counter()
    vectorizer = None
    prefix = ""
    if kind == "tfidf":
        vectorizer = make_tfidf()
        f_tr = vectorizer.fit_transform([preprocess(t, mask) for t in x_tr])
        f_te = vectorizer.transform([preprocess(t, mask) for t in x_te])
        clf = LogisticRegression(C=4.0, max_iter=3000, class_weight="balanced", random_state=SEED)
    else:
        from sentence_transformers import SentenceTransformer

        prefix = "query: " if "e5" in encoder.lower() else ""
        enc = SentenceTransformer(encoder, device="cpu")
        f_tr = enc.encode([prefix + mask_raw(t, mask) for t in x_tr], normalize_embeddings=True, batch_size=32,
                          show_progress_bar=True)
        f_te = enc.encode([prefix + mask_raw(t, mask) for t in x_te], normalize_embeddings=True, batch_size=32,
                          show_progress_bar=True)
        clf = LogisticRegression(C=8.0, max_iter=3000, class_weight="balanced", random_state=SEED)
    clf.fit(f_tr, y_tr)
    train_s = time.perf_counter() - t0
    t1 = time.perf_counter()
    pred = clf.predict(f_te)
    per_item_ms = (time.perf_counter() - t1) * 1000 / max(1, len(x_te))
    classes = list(clf.classes_)
    rep = classification_report(y_te, pred, labels=classes, output_dict=True, zero_division=0)
    cm = confusion_matrix(y_te, pred, labels=classes)
    metrics = {
        "n_train": len(x_tr), "n_test": len(x_te), "sinflar": classes,
        "accuracy": round(float(rep["accuracy"]), 4),
        "macro_f1": round(float(rep["macro avg"]["f1-score"]), 4),
        "weighted_f1": round(float(rep["weighted avg"]["f1-score"]), 4),
        "sinf_boyicha": {c: {k: round(float(v), 4) for k, v in rep[c].items()} for c in classes},
        "xatolar_matritsasi": {"qatorlar_kutilgan": classes, "matritsa": cm.tolist()},
        "oqitish_s": round(train_s, 2),
        "bashorat_ms_bitta": round(per_item_ms, 3),
    }
    meta = {"type": kind, "labels": classes, "encoder": encoder if kind == "embedding" else None,
            "encoder_prefix": prefix, "seed": SEED, "mask": list(mask)}
    bundle = {"meta": meta, "clf": clf, "vectorizer": vectorizer}
    if kind == "tfidf":
        names = vectorizer.get_feature_names_out()
        top = {}
        for i, c in enumerate(classes):
            idx = np.argsort(clf.coef_[i])[::-1][:25]
            top[c] = [str(names[j]) for j in idx]
        metrics["top_belgilar"] = top
    # refit on all data for the saved model (metrics above come from the held-out split)
    if kind == "tfidf":
        vectorizer_all = make_tfidf()
        f_all = vectorizer_all.fit_transform([preprocess(t, mask) for t in texts])
        clf_all = LogisticRegression(C=4.0, max_iter=3000, class_weight="balanced", random_state=SEED)
        clf_all.fit(f_all, labels)
        bundle = {"meta": meta, "clf": clf_all, "vectorizer": vectorizer_all}
    else:
        import numpy as np

        f_all = np.vstack([f_tr, f_te])
        clf_all = LogisticRegression(C=8.0, max_iter=3000, class_weight="balanced", random_state=SEED)
        clf_all.fit(f_all, list(y_tr) + list(y_te))
        bundle = {"meta": meta, "clf": clf_all, "vectorizer": None}
    return bundle, metrics


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Reklama kategoriyasi klassifikatorini o'qitish")
    ap.add_argument("--kind", choices=["tfidf", "embedding"], default="tfidf")
    ap.add_argument("--encoder", default="intfloat/multilingual-e5-small")
    ap.add_argument("--raw", default=str(ROOT / "data" / "train" / "raw"))
    ap.add_argument("--labels", help="LLM yoki inson belgilari (JSONL: havola, kategoriya)")
    ap.add_argument("--test-size", type=float, default=0.2)
    ap.add_argument("--out", default=None, help="models/category_<kind>.joblib")
    ap.add_argument("--dump-labels", help="zaif belgilarni JSONL ga yozish (LLM yoki inson tekshiruvi uchun)")
    ap.add_argument("--channel-file", default=str(ROOT / "data" / "train" / "kanallar.txt"))
    ap.add_argument("--no-mask", action="store_true", help="kanal nomlarini niqoblamaslik (solishtirish uchun)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    import joblib
    import sklearn

    posts = load_posts(Path(args.raw))
    if not posts:
        print(f"Post topilmadi: {args.raw}")
        return 1
    texts, labels, info = build_dataset(posts, Path(args.labels) if args.labels else None)
    print(f"Postlar: {len(posts)}, o'qitishga: {len(texts)}")
    print("Belgi manbalari:", info["manbalar"], " tashlandi:", info["tashlandi"])
    print("Sinflar:", info["sinflar"], " kam sinflar:", info["kam_sinflar_tashlandi"])
    if args.dump_labels:
        with open(args.dump_labels, "w", encoding="utf-8") as f:
            for t, l in zip(texts, labels):
                f.write(json.dumps({"matn": t, "kategoriya": l}, ensure_ascii=False) + "\n")

    digest = hashlib.sha256("\n".join(f"{l}\t{t}" for t, l in zip(texts, labels)).encode("utf-8")).hexdigest()[:16]
    mask = () if args.no_mask else build_mask(Path(args.channel_file))
    bundle, metrics = train(args.kind, texts, labels, args.encoder, args.test_size, mask)
    bundle["meta"].update({
        "yaratilgan": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "malumot_xeshi": digest, "n": len(texts), "sklearn": sklearn.__version__,
        "belgilar": "zaif (qoidalar + kanal)" + (" + belgilangan" if args.labels else ""),
    })
    out = Path(args.out or ROOT / "models" / f"category_{args.kind}.joblib")
    out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, out, compress=3)
    report = {"meta": bundle["meta"], "malumot": info, "natija": metrics}
    out.with_suffix(".metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\naccuracy={metrics['accuracy']}  macro_F1={metrics['macro_f1']}  weighted_F1={metrics['weighted_f1']}"
          f"  (test n={metrics['n_test']}, o'qitish {metrics['oqitish_s']} s, bashorat {metrics['bashorat_ms_bitta']} ms)")
    for c, v in metrics["sinf_boyicha"].items():
        print(f"  {c:<20} P={v['precision']:.3f} R={v['recall']:.3f} F1={v['f1-score']:.3f} n={int(v['support'])}")
    if "top_belgilar" in metrics:
        print("\nXAI: har bir sinf uchun eng kuchli belgilar (5 tadan):")
        for c, feats in metrics["top_belgilar"].items():
            print(f"  {c:<20} {', '.join(feats[:5])}")
    print(f"\nModel: {out}  (xesh {digest})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
