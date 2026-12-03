"""Re-evaluate the open alerts with the current rules (scripts/qayta_baholash.py), without calling the LLM again.

Uses what is stored: the alert's post classification (tasnif: type, form, advertiser, signals) and the report
(findings, text, ad segments). When the rules change (e.g. R-IDENT now needs commercial evidence and is never applied
to the account owner's own product), an alert that no longer stands is not deleted: it goes to the state
"bekor_qilindi" with the reason "Tizim tomonidan bekor qilindi (qoida <version>)" and an audit row. An alert where only
some findings fall is kept, with a note of what fell.

Checked:
  * the classification (when stored): own product of the account owner, commercial evidence for a blogger's
    "reklama" (app/post_turi.own_product / require_evidence). No longer "reklama" -> the alert falls.
  * R-IDENT (hidden ad): with a classification -> ident_applies(); without one (an alert from before the
    classification) -> commercial evidence in the report's text and the advertiser is not the account owner.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

RULES_VERSION = "v5 (2026-12-03)"  # R-IDENT: commercial evidence, not the owner's own product; noaniq: no alert
PREVIOUS_RULES = "v4"  # a report from before the version was stored in it (report["qoidalar_versiyasi"])


def rules_version(report: dict) -> str:
    return report.get("qoidalar_versiyasi") or PREVIOUS_RULES
OPEN_STATES = ("yangi", "korilmoqda")  # not decided by an inspector yet
CANCELLED = "bekor_qilindi"
HIDDEN_AD = "R-IDENT"


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def judge(alert: dict, report: dict, owner: list[str]) -> dict:
    """-> {"turadi": bool, "olib_tashlanadi": [rule ids], "sabab": str}. Pure: no files, no LLM."""
    from .post_turi import commercial, ident_applies, own_product, require_evidence, signals
    from .video_ads import advertiser_is_owner

    t = alert.get("tasnif")
    fall: list[str] = []
    reasons: list[str] = []
    t2 = None
    if t and t.get("turi"):
        t2 = require_evidence(own_product(dict(t), owner), t.get("manba_turi") or "bloger", t.get("belgilar") or [])
        if t2["turi"] != "reklama":
            return {"turadi": False, "olib_tashlanadi": [f["qoida_id"] for f in report.get("topilmalar", [])],
                    "sabab": f"post tasnifi endi «{t2['turi']}»: {t2.get('sabab') or ''}".strip()}
    findings = report.get("topilmalar", [])
    if any(f["qoida_id"] == HIDDEN_AD for f in findings):
        if t2 is not None:
            ok = bool(ident_applies(t2.get("manba_turi") or t.get("manba_turi") or "bloger", t2))
            why = "yashirin reklama shartlari yo'q (tijoriy dalil, boshqa brend homiyligi, belgisiz)"
        else:
            evidence = commercial(signals(report.get("matn") or ""))
            segs = (report.get("video") or {}).get("reklama_qismlari") or []
            owner_ad = any(advertiser_is_owner(s.get("reklama_beruvchi"), owner) for s in segs)
            ok = bool(evidence) and not owner_ad
            why = ("reklama beruvchi akkaunt egasining o'zi" if owner_ad
                   else "tijoriy dalil yo'q (promokod, havola, narx, homiylik belgisi, xarid chaqirig'i)")
        if not ok:
            fall.append(HIDDEN_AD)
            reasons.append(f"{HIDDEN_AD}: {why}")
    rest = [f for f in findings if f["qoida_id"] not in fall and f.get("daraja") in ("QIZIL", "SARIQ")]
    if not rest:
        return {"turadi": False, "olib_tashlanadi": fall, "sabab": "; ".join(reasons) or "qoidabuzarlik qolmadi"}
    return {"turadi": True, "olib_tashlanadi": fall, "sabab": "; ".join(reasons)}


def reevaluate(monitor: Any, svc: Any, dry_run: bool = False, who: str = "tizim") -> list[dict]:
    """Every open alert -> judge(); falling ones -> bekor_qilindi (+ audit), partly falling -> a note (+ audit).
    -> one row per alert: {id, kanal, oldin, keyin, olib_tashlanadi, sabab}."""
    out = []
    for p in sorted((Path(monitor.dir) / "alerts").glob("*.json")):
        a = json.loads(p.read_text(encoding="utf-8"))
        if a.get("holat") not in OPEN_STATES:
            continue
        try:
            report = svc.load(a["hisobot_id"])
        except Exception:  # noqa: BLE001 - a missing report: left as it is
            continue
        name = (monitor.meta.get(a["kanal"] if a.get("platforma", "telegram") == "telegram" else f"ig:{a['kanal']}")
                or {}).get("nomi")
        v = judge(a, report, [a["kanal"], name] if name else [a["kanal"]])
        row = {"id": a["id"], "kanal": a["kanal"], "oldin": a["holat"], "keyin": a["holat"],
               "olib_tashlanadi": v["olib_tashlanadi"], "sabab": v["sabab"]}
        if not v["turadi"]:
            row["keyin"] = CANCELLED
            if not dry_run:
                before = {"holat": a["holat"]}
                a.update({"holat": CANCELLED, "oqilgan": True, "ozgartirilgan": _now(),
                          "tizim_sababi": f"Tizim tomonidan bekor qilindi (qoida {RULES_VERSION}): {v['sabab']}"})
                monitor._save(f"alerts/{a['id']}.json", a)
                _audit(monitor, "tizim_bekor_qildi", a["id"], who, before,
                       {"holat": CANCELLED, "sabab": a["tizim_sababi"], "olib_tashlandi": v["olib_tashlanadi"]})
        elif v["olib_tashlanadi"] and not dry_run:
            a["qayta_baholash"] = {"versiya": RULES_VERSION, "olib_tashlandi": v["olib_tashlanadi"],
                                   "sabab": v["sabab"], "vaqt": _now()}
            monitor._save(f"alerts/{a['id']}.json", a)
            _audit(monitor, "tizim_qayta_baholadi", a["id"], who, None, a["qayta_baholash"])
        out.append(row)
    return out


def _audit(monitor: Any, action: str, aid: str, who: str, before: dict | None, after: dict) -> None:
    row = {"vaqt": _now(), "kim": who, "ip": None, "amal": action, "manba": f"bildirishnoma/{aid}",
           "oldin": before, "keyin": after}
    with open(Path(monitor.dir) / "audit.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
