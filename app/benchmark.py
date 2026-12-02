"""4-mode benchmark table for the UI (GET /api/benchmark; format: docs/14, 5-bo'lim `Benchmark`).

Source: the evaluation reports written by scripts/eval.py (models/eval_*.json). For every mode (none, local,
claude, claude_only) and model, the C-set (Telegram posts) and B-set (street banners) runs with the current
small-print rules ("tamoyil": "yangi") are combined:
  * qizil_f1, modda_f1 from the summed tp/fp/fn of both sets; daraja_aniqligi weighted by the number of items;
  * toqima_modda = articles and quotes the LLM invented (rejected by app/guard.py);
  * vaqt_ms = mean time per ad; narx_1000_usd = measured cost per 1000 ads; chetga_chiqadi = data leaves the
    country (Claude modes);
  * asossiz_ayblov = unfounded accusations: QIZIL verdicts whose gold label is SARIQ or YASHIL (count, share of
    all ads, share of QIZIL verdicts). SARIQ is "tekshiring", not an accusation. Older reports without the field:
    derived from the QIZIL false positives (the same thing).
Extra fields (not in the docs/14 draft): holat ("tayyor" | "kutilmoqda": no run yet, numbers null), toplamlar
(the same numbers per set). The "none" mode uses the hybrid variant (OCR + rules + our classifier) on C.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

MODE_NAMES = {"none": "LLM'siz", "local": "+ lokal LLM", "claude": "+ Claude", "claude_only": "Faqat Claude"}
ABROAD = {"none": False, "local": False, "claude": True, "claude_only": True}
SETS = {"nomzodlar_claude": "C", "nomzodlar_banner": "B"}
SET_TITLES = {"C": "Telegram posti", "B": "ko'cha banneri"}


def _set_of(golden: str) -> str | None:
    """Set name of a single-set report by the CSV file name (exact: "nomzodlar_banner2.csv" is not B). Reports of
    scripts/eval.py --toplamlar have no "golden" field and are not read here."""
    return SETS.get(Path(golden).stem) if golden else None


def _f1(tp: int, fp: int, fn: int) -> float | None:
    if tp + fp + fn == 0:
        return None
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return round(2 * p * r / (p + r), 3) if p + r else 0.0


def collect_runs(models_dir: Path) -> dict[tuple[str, str | None, bool], dict[str, tuple[dict, float]]]:
    """(mode, model, Claude reads hard photos) -> set -> (metrics of the chosen variant, file mtime)."""
    runs: dict[tuple[str, str | None, bool], dict[str, tuple[dict, float]]] = {}
    for path in sorted(Path(models_dir).glob("eval_*.json")):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        st = _set_of(d.get("golden", ""))
        if st is None or not d.get("ocr") or d.get("tamoyil", "yangi") != "yangi" or "tamoyil" not in d:
            continue
        mode = d.get("llm") or "none"
        model = d.get("llm_model") if mode != "none" else None
        variants = {r["variant"]: r for r in d.get("natijalar", [])}
        if mode == "none":
            chosen = variants.get("gibrid") or variants.get("qoidalar")
        else:
            chosen = next((r for name, r in variants.items() if name.startswith("llm:")), None)
        if chosen is None:
            continue
        mtime = path.stat().st_mtime
        key = (mode, model, bool(d.get("claude_oqish")))
        prev = runs.setdefault(key, {}).get(st)
        if prev is None or mtime > prev[1]:
            runs[key][st] = (chosen, mtime)
    return runs


def _unfounded(m: dict) -> tuple[int, int, int]:
    """(unfounded QIZIL, all items, QIZIL verdicts) of one evaluation."""
    u = m.get("asossiz_ayblov")
    if u:
        return int(u["soni"]), int(u["jami"]), int(u["qizil_hukmlar"])
    q = m["qizil"]
    return int(q["fp"]), int(m["n"]), int(q["tp"]) + int(q["fp"])


def _unfounded_dict(wrong: int, total: int, red: int) -> dict:
    return {"soni": wrong, "jami": total, "ulushi": round(wrong / total, 3) if total else None,
            "qizil_hukmlar": red, "qizil_ichida_ulushi": round(wrong / red, 3) if red else 0.0}


def _row(mode: str, model: str | None, sets: dict[str, tuple[dict, float]], reads: bool = False) -> dict:
    tot = {"q": [0, 0, 0], "m": [0, 0, 0]}
    unf = [0, 0, 0]
    n = acc = ms = cost = invented = 0.0
    per = {}
    for st, (m, _) in sorted(sets.items()):
        k = m["n"]
        q, a = m["qizil"], m["moddalar"]
        for key, src in (("q", q), ("m", a)):
            tot[key][0] += src["tp"]
            tot[key][1] += src["fp"]
            tot[key][2] += src["fn"]
        llm = m.get("llm") or {}
        inv = int(llm.get("oylab_topilgan_moddalar", 0)) + int(llm.get("tasdiqlanmagan_iqtiboslar", 0))
        t = float((m.get("vaqt_ms") or {}).get("ortacha", 0.0))
        u = _unfounded(m)
        unf = [unf[0] + u[0], unf[1] + u[1], unf[2] + u[2]]
        n += k
        acc += m["daraja_aniqligi"] * k
        ms += t * k
        cost += float(llm.get("narx_usd", 0.0))
        invented += inv
        per[st] = {"n": k, "qizil_f1": _f1(q["tp"], q["fp"], q["fn"]), "modda_f1": a["f1"],
                   "daraja_aniqligi": m["daraja_aniqligi"], "belgilandi_f1": m["belgilandi"]["f1"],
                   "toqima_modda": inv, "vaqt_ms": round(t, 1), "asossiz_ayblov": _unfounded_dict(*u)}
    return {
        "rejim": mode, "nomi": MODE_NAMES.get(mode, mode) + (" (qiyin fotoni Claude o'qiydi)" if reads else ""),
        "model": model, "holat": "tayyor", "claude_oqish": reads,
        "qizil_f1": _f1(*tot["q"]), "modda_f1": _f1(*tot["m"]),
        "daraja_aniqligi": round(acc / n, 3) if n else None,
        "toqima_modda": int(invented),
        "vaqt_ms": round(ms / n, 1) if n else None,
        "narx_1000_usd": round(cost / n * 1000, 2) if n else None,
        "chetga_chiqadi": ABROAD.get(mode, True),
        "asossiz_ayblov": _unfounded_dict(*unf),
        "toplamlar": per,
    }


def build_benchmark(models_dir: Path) -> dict:
    runs = collect_runs(models_dir)
    rows = [_row(mode, model, sets, reads) for (mode, model, reads), sets in runs.items()]
    order = list(MODE_NAMES)
    rows.sort(key=lambda r: (order.index(r["rejim"]) if r["rejim"] in order else 99, r["model"] or "",
                             r.get("claude_oqish", False)))
    present = {r["rejim"] for r in rows}
    for mode in order:  # modes without a run yet (Claude: waiting for the API key)
        if mode not in present:
            rows.append({"rejim": mode, "nomi": MODE_NAMES[mode], "model": None, "holat": "kutilmoqda",
                         "claude_oqish": False,
                         "qizil_f1": None, "modda_f1": None, "daraja_aniqligi": None, "toqima_modda": None,
                         "vaqt_ms": None, "narx_1000_usd": None, "chetga_chiqadi": ABROAD[mode],
                         "asossiz_ayblov": None, "toplamlar": {}})
    rows.sort(key=lambda r: (order.index(r["rejim"]) if r["rejim"] in order else 99, r["model"] or "",
                             r.get("claude_oqish", False)))
    sizes = {}
    for sets in runs.values():
        for st, (m, _) in sets.items():
            sizes[st] = max(sizes.get(st, 0), m["n"])
    mtimes = [mt for sets in runs.values() for (_, mt) in sets.values()]
    return {
        "toplam": "; ".join(f"{st}: {sizes[st]} ta {SET_TITLES.get(st, '')}" for st in ("C", "B") if st in sizes),
        "yangilangan": (dt.datetime.fromtimestamp(max(mtimes), dt.timezone.utc).isoformat(timespec="seconds")
                        if mtimes else None),
        "rejimlar": rows,
    }
