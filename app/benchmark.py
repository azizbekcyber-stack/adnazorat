"""4-mode benchmark table for the UI (GET /api/benchmark; format: docs/14, 5-bo'lim `Benchmark`).

Source: the evaluation reports of scripts/eval.py in models/.
  * The final measurement (scripts/eval.py --toplamlar, "turi": "toplamlar"; models/eval_toplamlar*.json): one row
    per report. The row numbers are the report's total ("umumiy", all sets together); `toplamlar` has the same
    numbers per set (C_eski, C_yangi, B, B2, video) in the report's order. When such reports exist, the older
    single-set reports are not used.
  * Older single-set reports (C and B only): for every mode and model the C-set and B-set runs are combined
    (summed tp/fp/fn; level accuracy and time weighted by the number of items).
Only runs with the current small-print rules ("tamoyil" and "mayda_shrift": "yangi"). Numbers of a row or a set:
  * qizil_f1, modda_f1, daraja_aniqligi; belgilandi_f1 = a violation found at all (QIZIL or SARIQ);
  * toqima_modda = articles and quotes the LLM invented (rejected by app/guard.py, never shown in a report);
  * vaqt_ms = mean time per ad; narx_1000_usd = measured cost per 1000 ads; chetga_chiqadi = data leaves the
    country (Claude modes);
  * asossiz_ayblov = unfounded accusations: QIZIL verdicts whose gold label is SARIQ or YASHIL (count, share of
    all ads, share of QIZIL verdicts). SARIQ is "tekshiring", not an accusation. Older reports without the field:
    derived from the QIZIL false positives (the same thing).
Extra fields (not in the docs/14 draft): id (unique per row: one mode can have several models), n, fayl (the
report), holat ("tayyor" | "kutilmoqda": no run yet, numbers null), toplamlar (per set, with `nomi`). The "none"
mode uses the hybrid variant (OCR + rules + our classifier). Several models in one mode: the mode's standard model
(app/llm.py) comes first under the plain mode name, the others carry the model in the name.
"""
from __future__ import annotations

import datetime as dt
import json
from collections import Counter
from pathlib import Path

MODE_NAMES = {"none": "LLM'siz (qoidalar)", "local": "+ Ollama (lokal)", "claude": "+ Claude", "claude_only": "Faqat Claude",
              "deepseek": "+ DeepSeek"}
# LLM_MODE names (.env): rules / ollama / claude
ENV_NAMES = {"none": "rules", "local": "ollama", "claude": "claude", "claude_only": "claude_only", "deepseek": "deepseek"}
ABROAD = {"none": False, "local": False, "claude": True, "claude_only": True, "deepseek": True}
SETS = {"nomzodlar_claude": "C", "nomzodlar_banner": "B"}  # older single-set reports: CSV name -> set
SET_TITLES = {"C": "Telegram posti", "B": "ko'cha banneri", "C_eski": "Telegram posti", "C_yangi": "Telegram posti",
              "B2": "internet banneri", "video": "video"}
SET_NAMES = {"C_eski": "Telegram postlari (eski)", "C_yangi": "Telegram postlari (yangi)",
             "B": "Ko'cha bannerlari (foto)", "B2": "Internet bannerlari", "video": "Videolar"}
READS = " (qiyin fotoni Claude o'qiydi)"


def _set_of(golden: str) -> str | None:
    """Set name of a single-set report by the CSV file name (exact: "nomzodlar_banner2.csv" is not B). Reports of
    scripts/eval.py --toplamlar have no "golden" field and are read by collect_set_reports."""
    return SETS.get(Path(golden).stem) if golden else None


def _f1(tp: int, fp: int, fn: int) -> float | None:
    if tp + fp + fn == 0:
        return None
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return round(2 * p * r / (p + r), 3) if p + r else 0.0


def _load(path: Path) -> dict | None:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return d if isinstance(d, dict) else None


def collect_set_reports(models_dir: Path) -> dict[tuple[str, str | None, bool], tuple[dict, str, float]]:
    """Final-measurement reports: (mode, model, Claude reads hard photos) -> (report, file name, mtime). In the
    "none" mode the hybrid variant goes before rules-only; otherwise the newest file wins."""
    best: dict[tuple[str, str | None, bool], tuple[int, float, dict, str]] = {}
    for path in sorted(Path(models_dir).glob("eval_*.json")):
        d = _load(path)
        if d is None or d.get("turi") != "toplamlar" or not (d.get("umumiy") or {}).get("n"):
            continue
        if d.get("tamoyil", "yangi") != "yangi" or d.get("mayda_shrift", "yangi") != "yangi":
            continue
        mode = d.get("llm") or "none"
        key = (mode, d.get("llm_model") if mode != "none" else None, bool(d.get("claude_oqish")))
        rank = 1 if mode == "none" and d.get("variant") != "gibrid" else 0
        mtime = path.stat().st_mtime
        prev = best.get(key)
        if prev is None or (rank, -mtime) < (prev[0], -prev[1]):
            best[key] = (rank, mtime, d, path.name)
    return {key: (d, name, mtime) for key, (_, mtime, d, name) in best.items()}


def collect_runs(models_dir: Path) -> dict[tuple[str, str | None, bool], dict[str, tuple[dict, float]]]:
    """Older single-set reports: (mode, model, Claude reads hard photos) -> set -> (metrics of the chosen variant,
    file mtime)."""
    runs: dict[tuple[str, str | None, bool], dict[str, tuple[dict, float]]] = {}
    for path in sorted(Path(models_dir).glob("eval_*.json")):
        d = _load(path)
        if d is None:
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


def _invented(m: dict) -> int:
    llm = m.get("llm") or {}
    return int(llm.get("oylab_topilgan_moddalar", 0)) + int(llm.get("tasdiqlanmagan_iqtiboslar", 0))


def _mean_ms(m: dict) -> float:
    return float((m.get("vaqt_ms") or {}).get("ortacha", 0.0))


def _numbers(m: dict) -> dict:
    """The table numbers of one evaluation: one set, or the total of a report."""
    q = m["qizil"]
    return {"n": int(m["n"]), "qizil_f1": _f1(q["tp"], q["fp"], q["fn"]), "modda_f1": m["moddalar"]["f1"],
            "daraja_aniqligi": m["daraja_aniqligi"], "belgilandi_f1": (m.get("belgilandi") or {}).get("f1"),
            "toqima_modda": _invented(m), "vaqt_ms": round(_mean_ms(m), 1),
            "asossiz_ayblov": _unfounded_dict(*_unfounded(m))}


def _head(mode: str, model: str | None, reads: bool) -> dict:
    return {"id": mode + (f":{model}" if model else "") + (":oqish" if reads else ""), "rejim": mode,
            "llm_mode": ENV_NAMES.get(mode, mode),
            "nomi": MODE_NAMES.get(mode, mode) + (f": {model}" if mode == "local" and model else "")
            + (READS if reads else ""), "model": model, "holat": "tayyor", "claude_oqish": reads}


def _set_row(mode: str, model: str | None, reads: bool, d: dict, fayl: str) -> dict:
    """A row from one final-measurement report: the total, and every set under `toplamlar`."""
    total = _numbers(d["umumiy"])
    llm = d["umumiy"].get("llm") or {}
    cost = llm.get("narx_1000_reklama_usd")
    if cost is None:
        cost = float(llm.get("narx_usd", 0.0)) / total["n"] * 1000
    return {**_head(mode, model, reads), **total, "narx_1000_usd": round(float(cost), 2),
            "chetga_chiqadi": ABROAD.get(mode, True), "fayl": fayl,
            "toplamlar": {name: {"nomi": SET_NAMES.get(name, name), **_numbers(m)}
                          for name, m in (d.get("toplamlar") or {}).items()}}


def _row(mode: str, model: str | None, sets: dict[str, tuple[dict, float]], reads: bool = False) -> dict:
    """A row from older single-set reports: C and B combined."""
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
        u = _unfounded(m)
        unf = [unf[0] + u[0], unf[1] + u[1], unf[2] + u[2]]
        n += k
        acc += m["daraja_aniqligi"] * k
        ms += _mean_ms(m) * k
        cost += float((m.get("llm") or {}).get("narx_usd", 0.0))
        invented += _invented(m)
        per[st] = _numbers(m)
    return {
        **_head(mode, model, reads), "n": int(n),
        "qizil_f1": _f1(*tot["q"]), "modda_f1": _f1(*tot["m"]),
        "daraja_aniqligi": round(acc / n, 3) if n else None,
        "belgilandi_f1": None,  # not summed for the older reports
        "toqima_modda": int(invented),
        "vaqt_ms": round(ms / n, 1) if n else None,
        "asossiz_ayblov": _unfounded_dict(*unf),
        "narx_1000_usd": round(cost / n * 1000, 2) if n else None,
        "chetga_chiqadi": ABROAD.get(mode, True),
        "fayl": None,
        "toplamlar": per,
    }


def _waiting(mode: str) -> dict:
    """A mode without a run yet (Claude: waiting for the API key)."""
    return {"id": mode, "rejim": mode, "llm_mode": ENV_NAMES[mode], "nomi": MODE_NAMES[mode], "model": None,
            "holat": "kutilmoqda",
            "claude_oqish": False, "n": None, "qizil_f1": None, "modda_f1": None, "daraja_aniqligi": None,
            "belgilandi_f1": None, "toqima_modda": None, "vaqt_ms": None, "asossiz_ayblov": None,
            "narx_1000_usd": None, "chetga_chiqadi": ABROAD[mode], "fayl": None, "toplamlar": {}}


def _order(rows: list[dict]) -> list[dict]:
    """Mode order; in a mode the standard model first. Other models of the same mode get the model in the name."""
    from .llm import model_name

    order = list(MODE_NAMES)

    def standard(r: dict) -> bool:
        return r["model"] is None or model_name(r["rejim"], r["model"]) == model_name(r["rejim"])

    rows.sort(key=lambda r: (order.index(r["rejim"]) if r["rejim"] in order else 99, r["claude_oqish"],
                             not standard(r), r["model"] or ""))
    groups = Counter((r["rejim"], r["claude_oqish"]) for r in rows)
    for r in rows:
        if groups[(r["rejim"], r["claude_oqish"])] > 1 and not standard(r) and r["model"] not in r["nomi"]:
            r["nomi"] += f" ({r['model']})"
    return rows


def build_benchmark(models_dir: Path) -> dict:
    reports = collect_set_reports(models_dir)
    if reports:
        rows = [_set_row(mode, model, reads, d, name) for (mode, model, reads), (d, name, _) in reports.items()]
        ref = max((d for d, _, _ in reports.values()), key=lambda d: d["umumiy"]["n"])  # the most complete run
        parts = "; ".join(f"{name}: {m['n']} ta {SET_TITLES.get(name, '')}".rstrip()
                          for name, m in (ref.get("toplamlar") or {}).items())
        toplam = f"{ref['umumiy']['n']} ta reklama" + (f" ({parts})" if parts else "")
        mtimes = [mtime for _, _, mtime in reports.values()]
    else:
        runs = collect_runs(models_dir)
        rows = [_row(mode, model, sets, reads) for (mode, model, reads), sets in runs.items()]
        sizes: dict[str, int] = {}
        for sets in runs.values():
            for st, (m, _) in sets.items():
                sizes[st] = max(sizes.get(st, 0), m["n"])
        toplam = "; ".join(f"{st}: {sizes[st]} ta {SET_TITLES.get(st, '')}" for st in ("C", "B") if st in sizes)
        mtimes = [mt for sets in runs.values() for (_, mt) in sets.values()]
    present = {r["rejim"] for r in rows}
    rows += [_waiting(mode) for mode in MODE_NAMES if mode not in present]
    return {
        "toplam": toplam,
        "yangilangan": (dt.datetime.fromtimestamp(max(mtimes), dt.timezone.utc).isoformat(timespec="seconds")
                        if mtimes else None),
        "rejimlar": _order(rows),
    }
