"""Re-evaluate the open alerts with the current rules (scripts/qayta_baholash.py), without calling the LLM again.

Uses what is stored: the alert's post classification (tasnif: type, form, advertiser, signals) and the report
(findings, text, ad segments). When the rules change (e.g. R-IDENT now needs commercial evidence and is never applied
to the account owner's own product), an alert that no longer stands is not deleted: it goes to the state
"bekor_qilindi" with the reason "Tizim tomonidan bekor qilindi (qoida <version>)" and an audit row. An alert where only
some findings fall is kept, with a note of what fell.

Checked:
  * the classification (when stored): own product of the account owner, commercial evidence for a blogger's
    "reklama" (app/post_turi.own_product / require_evidence). No longer "reklama" -> the alert falls.
  * R-SHAXS-ROZILIK: not when the person shown is the account owner (name / username, phonetic + translit match).
  * R-IDENT (hidden ad): with a classification -> ident_applies(); without one (an alert from before the
    classification) -> commercial evidence in the report's text and the advertiser is not the account owner.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

RULES_VERSION = "v7 (2026-12-03)"  # v5: R-IDENT needs commercial evidence, not the owner's own product; noaniq: no
# alert. v6: a brand's own account: a "noaniq" post is its own ad (reklama / oz_mahsuloti). v7: R-SHAXS-ROZILIK
# is not applied when the person shown is the account owner (app/owner_match)
PREVIOUS_RULES = "v4"  # a report from before the version was stored in it (report["qoidalar_versiyasi"])


def rules_version(report: dict) -> str:
    return report.get("qoidalar_versiyasi") or PREVIOUS_RULES
OPEN_STATES = ("yangi", "korilmoqda")  # not decided by an inspector yet
CANCELLED = "bekor_qilindi"
HIDDEN_AD = "R-IDENT"
NATIVE = "yashirin_reklama_ehtimoli"  # app/native_ad.CATEGORY


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def judge(alert: dict, report: dict, owner: list[str], source_type: str | None = None) -> dict:
    """-> {"turadi": bool, "olib_tashlanadi": [rule ids], "sabab": str}. Pure: no files, no LLM.
    source_type: the source's type from the registry (wins over the one stored in the alert)."""
    from .post_turi import brand_rule, commercial, ident_applies, own_product, require_evidence, signals
    from .video_ads import advertiser_is_owner

    t = alert.get("tasnif")
    fall: list[str] = []
    reasons: list[str] = []
    t2 = None
    if t and t.get("turi"):
        st = source_type or t.get("manba_turi") or "bloger"
        t2 = brand_rule(require_evidence(own_product(dict(t), owner), st, t.get("belgilar") or []), st)
        if t2["turi"] not in ("reklama", NATIVE):  # NATIVE: a likely hidden ad, an alert by design (no level)
            return {"turadi": False, "olib_tashlanadi": [f["qoida_id"] for f in report.get("topilmalar", [])],
                    "sabab": f"post tasnifi endi «{t2['turi']}»: {t2.get('sabab') or ''}".strip()}
    native = bool(t2) and t2["turi"] == NATIVE
    findings = report.get("topilmalar", [])
    if any(f["qoida_id"] == HIDDEN_AD for f in findings) and not native:
        if t2 is not None:
            ok = bool(ident_applies(st, t2))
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
    from .owner_match import PERSON_RULE, finding_is_owner

    for f in findings:
        hit = finding_is_owner(f, owner)
        if hit and PERSON_RULE not in fall:
            fall.append(PERSON_RULE)
            reasons.append(f"{PERSON_RULE}: tasvirlangan shaxs («{hit}») akkaunt egasining o'zi")
    rest = [f for f in findings if f["qoida_id"] not in fall and f.get("daraja") in ("QIZIL", "SARIQ")]
    if not rest and not native:
        return {"turadi": False, "olib_tashlanadi": fall, "sabab": "; ".join(reasons) or "qoidabuzarlik qolmadi"}
    return {"turadi": True, "olib_tashlanadi": fall, "sabab": "; ".join(reasons)}


def reevaluate(monitor: Any, svc: Any, dry_run: bool = False, who: str = "tizim") -> list[dict]:
    """Every open alert -> judge(); falling ones -> bekor_qilindi (+ audit), partly falling -> a note (+ audit).
    -> one row per alert: {id, kanal, oldin, keyin, olib_tashlanadi, sabab}."""
    out = []
    reg = getattr(monitor, "registry", None)
    for p in sorted((Path(monitor.dir) / "alerts").glob("*.json")):
        a = json.loads(p.read_text(encoding="utf-8"))
        by_system = a.get("holat") == CANCELLED and a.get("tizim_sababi")  # cancelled by the system, not an inspector
        if a.get("holat") not in OPEN_STATES and not by_system:
            continue
        try:
            report = svc.load(a["hisobot_id"])
        except Exception:  # noqa: BLE001 - a missing report: left as it is
            continue
        name = (monitor.meta.get(a["kanal"] if a.get("platforma", "telegram") == "telegram" else f"ig:{a['kanal']}")
                or {}).get("nomi")
        st = reg.source_type(a.get("platforma", "telegram"), a["kanal"]) if reg is not None else None
        v = judge(a, report, [a["kanal"], name] if name else [a["kanal"]], st)
        row = {"id": a["id"], "kanal": a["kanal"], "oldin": a["holat"], "keyin": a["holat"],
               "olib_tashlanadi": v["olib_tashlanadi"], "sabab": v["sabab"]}
        if by_system:
            if v["turadi"]:  # the current rules say it stands: the system's own cancellation is undone
                row["keyin"] = "yangi"
                if not dry_run:
                    before = {"holat": a["holat"], "tizim_sababi": a.get("tizim_sababi")}
                    a.update({"holat": "yangi", "oqilgan": False, "ozgartirilgan": _now()})
                    a.pop("tizim_sababi", None)
                    monitor._save(f"alerts/{a['id']}.json", a)
                    _audit(monitor, "tizim_qayta_ochdi", a["id"], who, before,
                           {"holat": "yangi", "sabab": f"qoida {RULES_VERSION} bo'yicha bildirishnoma turadi"})
                out.append(row)
            continue
        if not v["turadi"]:
            row["keyin"] = CANCELLED
            if not dry_run:
                before = {"holat": a["holat"]}
                a.update({"holat": CANCELLED, "oqilgan": True, "ozgartirilgan": _now(),
                          "tizim_sababi": f"Tizim tomonidan bekor qilindi (qoida {RULES_VERSION}): {v['sabab']}"})
                monitor._save(f"alerts/{a['id']}.json", a)
                _audit(monitor, "tizim_bekor_qildi", a["id"], who, before,
                       {"holat": CANCELLED, "sabab": a["tizim_sababi"], "olib_tashlandi": v["olib_tashlanadi"]})
        elif v["olib_tashlanadi"] and not dry_run and ((a.get("qayta_baholash") or {}).get("versiya"),
                                                       (a.get("qayta_baholash") or {}).get("olib_tashlandi")) \
                != (RULES_VERSION, v["olib_tashlanadi"]):  # already noted with this version: no second audit row
            a["qayta_baholash"] = {"versiya": RULES_VERSION, "olib_tashlandi": v["olib_tashlanadi"],
                                   "sabab": v["sabab"], "vaqt": _now()}
            monitor._save(f"alerts/{a['id']}.json", a)
            _audit(monitor, "tizim_qayta_baholadi", a["id"], who, None, a["qayta_baholash"])
        out.append(row)
    return out


def _audit(monitor: Any, action: str, aid: str, who: str, before: dict | None, after: dict,
           manba: str | None = None) -> None:
    row = {"vaqt": _now(), "kim": who, "ip": None, "amal": action, "manba": manba or f"bildirishnoma/{aid}",
           "oldin": before, "keyin": after}
    with open(Path(monitor.dir) / "audit.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _brand_patch(row: dict, kind_key: str = "tur") -> dict | None:
    """A stored "noaniq" result of a brand's own account -> reklama / oz_mahsuloti (app/post_turi.brand_rule).
    -> the model's original answer (llm_asl), or None if nothing changes."""
    from .post_turi import BRAND_REASON

    if row.get(kind_key) != "noaniq":
        return None
    asl = {"turi": "noaniq", "reklama_shakli": row.get("reklama_shakli"), "sabab": row.get("sabab")}
    row.update({kind_key: "reklama", "reklama_shakli": "oz_mahsuloti", "sabab": BRAND_REASON, "llm_asl": asl,
                "brend_qoidasi": True})
    return asl


def _report_note(svc: Any, rid: str | None, asl: dict) -> None:
    """The report keeps the classification and the model's original answer (dalil.post_tasnifi)."""
    if not rid:
        return
    try:
        rep = svc.load(rid)
    except Exception:  # noqa: BLE001
        return
    from .post_turi import BRAND_REASON

    rep.setdefault("dalil", {})["post_tasnifi"] = {"turi": "reklama", "reklama_shakli": "oz_mahsuloti",
                                                   "sabab": BRAND_REASON, "llm_asl": asl, "brend_qoidasi": True,
                                                   "qoidalar": RULES_VERSION}
    svc.save(rep)


def apply_brand_rule(checker: Any, monitor: Any, svc: Any, dry_run: bool = False, who: str = "tizim") -> list[dict]:
    """Stored results (link checks, bulk checks, the link-check cache, the monitor's noaniq list) of brand accounts:
    "noaniq" -> reklama / oz_mahsuloti, without calling the LLM. The reports get the model's original answer; a
    QIZIL/SARIQ result of a monitored source gets its alert if it has none. -> one row per changed post."""
    from .bulk_results import AlertIndex, recount

    reg = monitor.registry
    kind = (lambda pl, name: reg.source_type(pl, name)) if reg is not None else (lambda pl, name: "bloger")
    monitored = {(i["platforma"], i["username"]) for i in reg.all()} if reg is not None else set()
    alerts = AlertIndex(monitor)
    out: list[dict] = []

    def changed(pl: str, name: str, row: dict, asl: dict, where: str, bulk_id: str | None = None) -> None:
        r = {"platforma": pl, "kanal": name, "post_id": str(row["post_id"]), "joy": where, "daraja": row.get("daraja"),
             "hisobot": row.get("hisobot"), "bildirishnoma": None}
        if not dry_run:
            _report_note(svc, row.get("hisobot"), asl)
            if (pl, name) in monitored:
                row["bildirishnoma"] = r["bildirishnoma"] = alerts.ensure(
                    pl, name, row, bulk_id, f"brend akkaunti qoidasi (qayta baholash, qoida {RULES_VERSION})")
            _audit(monitor, "tizim_brend_qoidasi", f"{pl}/{name}/{row['post_id']}", who, {"turi": "noaniq"},
                   {"turi": "reklama", "reklama_shakli": "oz_mahsuloti", "joy": where, "qoidalar": RULES_VERSION},
                   manba=f"post/{pl}/{name}/{row['post_id']}")
        out.append(r)

    seen: set[tuple] = set()
    for p in sorted(Path(checker.dir).glob("*.json")):
        if p.name == "postlar_kesh.json":
            continue
        rec = json.loads(p.read_text(encoding="utf-8"))
        hit = False
        if rec.get("tur") == "tekshiruv" and (rec.get("manba_turi") == "brend"
                                              or kind(rec.get("platforma"), rec.get("manba")) == "brend"):
            for row in rec.get("postlar") or []:
                asl = _brand_patch(row)
                if asl:
                    hit = True
                    k = (rec["platforma"], rec["manba"], str(row["post_id"]))
                    changed(*k[:2], row, asl, f"havola tekshiruvi #{rec['id']}")
                    seen.add(k)
            if hit:
                ok = [r for r in rec["postlar"] if r.get("holat") == "tayyor"]
                rec["sanoqlar"].update({t: sum(r.get("tur") == t for r in ok) for t in ("reklama", "noaniq", "oddiy")})
        elif rec.get("tur") == "ommaviy_tekshiruv":
            for s in rec.get("manbalar") or []:
                if kind(s["platforma"], s["manba"]) != "brend":
                    continue
                for row in s.get("postlar") or []:
                    asl = _brand_patch(row)
                    if asl:
                        hit = True
                        k = (s["platforma"], s["manba"], str(row["post_id"]))
                        if k not in seen:
                            changed(*k[:2], row, asl, f"ommaviy tekshiruv #{rec['id']}", rec["id"])
                            seen.add(k)
                        else:
                            row["bildirishnoma"] = alerts.ids.get(k)
            if hit:
                recount(rec)
        if hit and not dry_run:
            from .atomic import write_text

            write_text(p, json.dumps(rec, ensure_ascii=False, indent=1))
    cache_p = Path(checker.dir) / "postlar_kesh.json"
    cache = checker._load_cache()
    cache_hit = False
    for ck, v in cache.items():
        parts = ck.split("/")
        if len(parts) >= 4 and parts[3] == "brend" and _brand_patch(v):
            cache_hit = True
    if cache_hit and not dry_run:
        checker._save_cache(cache)
    posts_p = Path(monitor.dir) / "tasnif_postlar.jsonl"
    if posts_p.exists():
        rows = [json.loads(x) for x in posts_p.read_text(encoding="utf-8").splitlines() if x.strip()]
        hit = False
        for r in rows:
            t = r.get("tasnif") or {}
            if r.get("inspektor_turi") or kind(r["platforma"], r["kanal"]) != "brend" or t.get("turi") != "noaniq":
                continue
            asl = _brand_patch(t, "turi")
            hit = True
            k = (r["platforma"], r["kanal"], str(r["post_id"]))
            row = {"post_id": r["post_id"], "tur": "reklama", "reklama_shakli": "oz_mahsuloti", "sabab": t["sabab"],
                   "llm_asl": asl, "hisobot": (r.get("hisobot") or {}).get("id"),
                   "daraja": (r.get("hisobot") or {}).get("daraja"), "sana": r.get("sana"), "havola": r.get("havola"),
                   "material_turi": r.get("material_turi")}
            if k not in seen:
                changed(*k[:2], row, asl, "kuzatuv (noaniq ro'yxati)")
                seen.add(k)
        if hit and not dry_run:
            from .atomic import write_text

            write_text(posts_p, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return out
