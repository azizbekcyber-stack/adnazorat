"""Build knowledge/common_words.txt: frequent ordinary words of the Telegram corpus.

The rule engine never treats such a word as a fuzzy (misspelled) brand: e.g. "bajardi" (Uzbek "did")
is one letter away from "bacardi". Words that are lexicon entries themselves, or start with one, are
never listed (so real brands stay detectable).

    .venv\\Scripts\\python -I scripts/build_common_words.py --min-count 3
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(ROOT / "data" / "train" / "raw"))
    ap.add_argument("--min-count", type=int, default=3)
    ap.add_argument("--out", default=str(ROOT / "knowledge" / "common_words.txt"))
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from app.normalize import fold
    from app.rules import get_engine

    eng = get_engine()
    entries = {e.key for g in eng._groups for e in g.entries if " " not in e.key} | {
        t for g in eng._groups for t in g.fuzzy}
    counts: Counter = Counter()
    for path in sorted(Path(args.raw).glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            key = fold(json.loads(line).get("matn") or "").key
            counts.update(t for t in re.findall(r"[a-z]{5,}", key))
    words = sorted(w for w, c in counts.items()
                   if c >= args.min_count and not any(w.startswith(e) for e in entries))
    header = ("# Telegram korpusidagi keng tarqalgan oddiy so'zlar (fold qilingan). Fuzzy brend moslashuvidan\n"
              "# himoya: bu so'zlar hech qachon xato yozilgan brend deb topilmaydi. scripts/build_common_words.py\n")
    Path(args.out).write_text(header + "\n".join(words) + "\n", encoding="utf-8")
    print(f"{len(words)} so'z -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
