"""Privacy check of a saved model before it goes to the public repo (leader, 8th answer).

Looks for phone numbers, e-mails, handles and URLs in everything a joblib bundle carries (vocabulary,
metadata, metrics file) and lists rare proper nouns from a single channel (possible private names) for a human
to review. Exit code 1 if a phone number, e-mail, handle or URL is found.

    .venv\\Scripts\\python -I scripts/check_model_privacy.py models/category_tfidf.joblib
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PATTERNS = {
    "telefon": re.compile(r"\+?998[\s\-()]*\d{2}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}|\b\d{2}[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}\b"),
    "email": re.compile(r"[\w.\-]+@[\w\-]+\.\w+"),
    "handle": re.compile(r"(?<!\w)@\w{3,}"),
    "url": re.compile(r"https?://|\bt\.me/|\bwww\."),
}


def strings_of(obj, out: list[str]) -> None:
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            strings_of(k, out)
            strings_of(v, out)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            strings_of(v, out)


def main(argv: list[str] | None = None) -> int:
    import joblib

    from app.normalize import fold_key

    ap = argparse.ArgumentParser(description="Model faylida shaxsiy ma'lumot tekshiruvi")
    ap.add_argument("model")
    ap.add_argument("--raw", default=str(ROOT / "data" / "train" / "raw"), help="o'qitish postlari (nomlarni tekshirish)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    bundle = joblib.load(args.model)
    texts: list[str] = []
    strings_of(bundle.get("meta", {}), texts)
    vocab: list[str] = []
    if bundle.get("vectorizer") is not None:
        vocab = [str(n) for n in bundle["vectorizer"].get_feature_names_out()]
        texts += vocab
    metrics = Path(args.model).with_suffix(".metrics.json")
    if metrics.exists():
        strings_of(json.loads(metrics.read_text(encoding="utf-8")), texts)

    bad = 0
    for name, rx in PATTERNS.items():
        # "000000000": digits are zeroed by preprocess(), a run of zeros carries no number
        hits = sorted({t for t in texts for m in [rx.search(t)] if m and (name != "telefon" or re.search(r"[1-9]", m.group()))})
        print(f"{name}: {len(hits)}" + (f"  masalan: {hits[:5]}" if hits else ""))
        bad += len(hits)
    digits = sum(1 for t in vocab if re.search(r"[1-9]", t))
    print(f"0 dan boshqa raqamli belgilar: {digits} (preprocess raqamlarni 0 ga almashtiradi)")
    if digits:
        bad += digits

    # rare proper nouns from a single channel: candidates for a human review (private names)
    words = {w for f in vocab if f.startswith("word__") for w in f[6:].split()}
    cap, low, chans = collections.Counter(), collections.Counter(), collections.defaultdict(set)
    raw = Path(args.raw)
    for f in raw.glob("*.jsonl"):
        for line in f.open(encoding="utf-8"):
            t = json.loads(line).get("matn") or ""
            for m in re.finditer(r"(?<![\w'’ʻ])([A-ZА-ЯЎҚҒҲЁ][\w'’ʻ]+)", t):
                k = fold_key(m.group(1))
                cap[k] += 1
                chans[k].add(f.stem)
            for m in re.finditer(r"(?<![\w'’ʻ])([a-zа-яўқғҳё][\w'’ʻ]+)", t):
                low[fold_key(m.group(1))] += 1
    single = sorted(w for w in words if cap[w] >= 2 and cap[w] > 3 * low[w] and len(chans[w]) == 1)
    print(f"bitta kanaldagi atoqli otlar (qo'lda ko'rib chiqish uchun): {len(single)}")
    by_channel: dict[str, list[str]] = collections.defaultdict(list)
    for w in single:
        by_channel[next(iter(chans[w]))].append(w)
    for ch, ws in sorted(by_channel.items(), key=lambda x: -len(x[1])):
        print(f"  {ch:<16} {len(ws):>3}: {' '.join(ws[:15])}")
    print("NATIJA:", "telefon, email, handle va URL yo'q" if bad == 0 else f"{bad} ta muammo topildi")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
