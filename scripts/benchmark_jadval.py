"""One table: rules / ollama / claude (scripts/eval.py results in models/, the same data as GET /api/benchmark).

    .venv/bin/python -I scripts/benchmark_jadval.py [--models models] [--json natija.json]

Columns: QIZIL F1, article F1, level accuracy, unfounded accusations (YASHIL/legal ads marked QIZIL), invented
articles/quotes stopped by the guard, time of one analysis, cost of one analysis (Ollama: 0, the time is measured).
A mode without a run yet is shown as "kutilmoqda" (e.g. Claude until the API key).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def fmt(x, nd=2):
    return "—" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


def table(bench: dict) -> str:
    head = ("| Rejim (LLM_MODE) | Model | QIZIL F1 | Modda F1 | Daraja aniqligi | Asossiz ayblov | To'qima modda "
            "(ushlangan) | 1 tahlil vaqti | 1 tahlil narxi | Holat |")
    lines = [head, "|" + "---|" * 10]
    for r in bench["rejimlar"]:
        if r["rejim"] == "claude_only":
            continue  # comparison only; the table compares the three operating modes
        a = r.get("asossiz_ayblov") or {}
        unf = f"{a['soni']}/{a['jami']}" if a else "—"
        ms = r.get("vaqt_ms")
        t = "—" if ms is None else (f"{ms / 1000:.1f} s" if ms >= 1000 else f"{ms:.0f} ms")
        price = r.get("narx_1000_usd")
        cost = "—" if price is None else ("0 $" if price == 0 else f"{price / 1000:.4f} $")
        lines.append(f"| {r.get('llm_mode', r['rejim'])} | {r.get('model') or '—'} | {fmt(r.get('qizil_f1'))} | "
                     f"{fmt(r.get('modda_f1'))} | {fmt(r.get('daraja_aniqligi'))} | {unf} | {fmt(r.get('toqima_modda'))} | "
                     f"{t} | {cost} | {r['holat']} |")
    lines.append(f"\nTo'plam: {bench.get('toplam')}. Yangilangan: {bench.get('yangilangan')}.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from app.benchmark import build_benchmark

    ap = argparse.ArgumentParser(description="rules / ollama / claude bo'yicha bitta benchmark jadvali")
    ap.add_argument("--models", default=str(ROOT / "models"))
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    bench = build_benchmark(Path(args.models))
    print(table(bench))
    if args.json:
        Path(args.json).write_text(json.dumps(bench, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
