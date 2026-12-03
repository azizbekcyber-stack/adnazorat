"""Checked-post statistics for the dashboard ("Tekshirilgan postlar"), counted from the stored records only.

Where a checked post is recorded:
  * kuzatuv  - monitoring/postlar.jsonl, a row per post the monitor checked (not the ones with an error);
  * ommaviy  - the same file: the bulk check runs posts through the monitor. A row has "ommaviy": <check id>
               (rows from before that field: the bulk check's time window and source list in tekshiruvlar/<id>.json);
  * havola   - tekshiruvlar/<id>.json with tur "tekshiruv": its posts (not the ones from the cache: checked earlier);
  * qo'lda   - reports/<id>.json not made by the monitor (dalil.manba "kuzatuv") or the citizen bot ("fuqaro").
Type: the post classification (reklama / noaniq / oddiy), the inspector's correction first (tasnif_postlar.jsonl).
A manual check and an old monitor row (before the classification) have none: "tasnifsiz".
Periods: today (Tashkent time), the last 7 days, all.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

TZ = dt.timezone(dt.timedelta(hours=5))  # Asia/Tashkent, no DST
SOURCES = ("kuzatuv", "ommaviy", "havola", "qolda")
KINDS = ("reklama", "yashirin_reklama_ehtimoli", "noaniq", "oddiy", "tasnifsiz")


def _time(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _json_files(d: Path) -> list[dict]:
    out = []
    for p in sorted(d.glob("*.json")) if d.exists() else []:
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def current_types(mon_dir: Path) -> dict[tuple[str, str, str], str]:
    """(platform, channel, post id) -> the post's current type in the monitor's list (tasnif_postlar.jsonl): the
    inspector's correction first, then the stored classification (a rule change, e.g. the brand rule, updates it)."""
    out = {}
    for r in _jsonl(Path(mon_dir) / "tasnif_postlar.jsonl"):
        t = r.get("inspektor_turi") or (r.get("tasnif") or {}).get("turi")
        if t:
            out[(r.get("platforma"), r.get("kanal"), str(r.get("post_id")))] = t
    return out


def checked_posts(data_dir: Path) -> list[dict]:
    """-> one row per checked post: {vaqt: datetime, manba: SOURCES, turi: KINDS}."""
    mon, checks = data_dir / "monitoring", data_dir / "tekshiruvlar"
    records = _json_files(checks)
    bulks = [(r["id"], _time(r.get("boshlangan")), _time(r.get("tugagan")),
              {(s.get("platforma"), s.get("manba")) for s in r.get("manbalar") or []})
             for r in records if r.get("tur") == "ommaviy_tekshiruv"]
    corrected = current_types(mon)
    rows = []
    for r in _jsonl(mon / "postlar.jsonl"):
        t = _time(r.get("vaqt"))
        if t is None or r.get("xato"):
            continue
        pl = r.get("platforma", "telegram")
        source = "ommaviy" if r.get("ommaviy") else "kuzatuv"
        if source == "kuzatuv" and "ommaviy" not in r:  # a row from before the field: the bulk check's window
            if any(a and b and a <= t <= b and (pl, r.get("kanal")) in names for _, a, b, names in bulks):
                source = "ommaviy"
        kind = corrected.get((pl, r.get("kanal"), str(r.get("id")))) or (r.get("tasnif") or {}).get("turi")
        rows.append({"vaqt": t, "manba": source, "turi": kind if kind in KINDS else "tasnifsiz"})
    for rec in records:
        if rec.get("tur") != "tekshiruv":
            continue
        t = _time(rec.get("tugagan")) or _time(rec.get("boshlangan"))
        for p in rec.get("postlar") or []:
            if t is None or p.get("holat") != "tayyor" or p.get("keshdan"):
                continue
            rows.append({"vaqt": t, "manba": "havola", "turi": p.get("tur") if p.get("tur") in KINDS else "tasnifsiz"})
    for rep in _json_files(data_dir / "reports"):
        if ((rep.get("dalil") or {}).get("manba")) in ("kuzatuv", "fuqaro"):
            continue
        t = _time(rep.get("yaratilgan"))
        if t is not None:
            rows.append({"vaqt": t, "manba": "qolda", "turi": "tasnifsiz"})
    return rows


def summary(data_dir: Path, now: dt.datetime | None = None) -> dict:
    """-> {"bugun"|"hafta"|"jami": {"jami": n, "manba": {SOURCES: n}, "turi": {KINDS: n}}, "vaqt": iso}."""
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(TZ)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    starts = {"bugun": today, "hafta": now - dt.timedelta(days=7), "jami": None}
    out: dict = {}
    rows = checked_posts(data_dir)
    for name, start in starts.items():
        sel = [r for r in rows if start is None or r["vaqt"] >= start]
        out[name] = {"jami": len(sel), "manba": {s: sum(r["manba"] == s for r in sel) for s in SOURCES},
                     "turi": {k: sum(r["turi"] == k for r in sel) for k in KINDS}}
    out["vaqt"] = now.isoformat(timespec="seconds")
    return out


# -- alert counts: the one place the Sources list, the Panel and the queue take their numbers from --
OPEN_STATES = ("yangi", "korilmoqda")  # not decided by the inspector: "tekshiruv kutilmoqda"
CONFIRMED = "tasdiqlangan"  # only these are "qoidabuzarlik"
NOT_COUNTED = ("rad_etilgan", "bekor_qilindi")  # "Asossiz" and cancelled by the system: in no count
LEVELS = ("QIZIL", "SARIQ")
NATIVE = "yashirin_reklama_ehtimoli"  # a likely hidden ad: its own count, never QIZIL/SARIQ, no fine


def source_key(platform: str | None, channel: str | None) -> str:
    return f"{platform or 'telegram'}/{channel}"


def _empty() -> dict:
    return {"ochiq_qizil": 0, "ochiq_sariq": 0, "ochiq": 0, "tasdiqlangan": 0, "material": 0, "bildirishnomasiz": 0,
            "ehtimol": 0}


def alert_rules(alert: dict, report: dict) -> list[dict]:
    """The report's QIZIL/SARIQ findings, without the ones a rule re-evaluation removed (scripts/qayta_baholash.py)."""
    gone = set((alert.get("qayta_baholash") or {}).get("olib_tashlandi") or [])
    return [f for f in report.get("topilmalar") or [] if f.get("daraja") in LEVELS and f.get("qoida_id") not in gone]


def is_open(alert: dict, level: str | None) -> bool:
    """An open QIZIL/SARIQ case (a likely hidden ad waiting for the payment fact is not one: is_likely)."""
    return alert.get("holat") in OPEN_STATES and level in LEVELS and alert.get("toifa") != NATIVE


def is_likely(alert: dict) -> bool:
    """"Yashirin reklama ehtimoli — to'lov faktini aniqlash kerak": open, waiting for the inspector."""
    return alert.get("holat") in OPEN_STATES and alert.get("toifa") == NATIVE


def case_counts(alerts: list[tuple[dict, dict]], reports: list[dict], now: dt.datetime | None = None) -> dict:
    """alerts: (alert, its report); reports: history rows {id, yaratilgan, daraja, kanal, platforma, manba}.
    -> {"manbalar": {source_key: {ochiq_qizil, ochiq_sariq, ochiq, tasdiqlangan, material, bildirishnomasiz}},
        "navbat": {ochiq_qizil, ochiq_sariq, ochiq, tasdiqlangan},
        "moddalar_7kun": [{modda, shubha, tasdiqlangan}] (most first)}.
    ochiq: an open alert with a QIZIL/SARIQ report; tasdiqlangan: confirmed by the inspector; rejected ("Asossiz")
    and cancelled alerts count nowhere. material: the source's analyses in the history (30 days), the same reports
    the Tarix page lists; bildirishnomasiz: those of them that are QIZIL/SARIQ without an alert (a "noaniq" post)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    since30 = (now - dt.timedelta(days=30)).isoformat()
    since7 = (now - dt.timedelta(days=7)).isoformat()
    per: dict[str, dict] = {}
    queue = {"ochiq_qizil": 0, "ochiq_sariq": 0, "ochiq": 0, "tasdiqlangan": 0, "ehtimol": 0}
    articles: dict[int, dict] = {}
    with_alert = set()
    for a, rep in alerts:
        with_alert.add(a.get("hisobot_id"))
        st = a.get("holat")
        if st in NOT_COUNTED:
            continue
        level = rep.get("daraja")
        row = per.setdefault(source_key(a.get("platforma"), a.get("kanal")), _empty())
        kind = None
        if is_likely(a):
            row["ehtimol"] += 1
            queue["ehtimol"] += 1
        elif is_open(a, level):
            kind = "shubha"
            for c in (row, queue):
                c["ochiq"] += 1
                c["ochiq_qizil" if level == "QIZIL" else "ochiq_sariq"] += 1
        elif st == CONFIRMED:
            kind = "tasdiqlangan"
            row["tasdiqlangan"] += 1
            queue["tasdiqlangan"] += 1
        if kind and (a.get("yaratilgan") or "") >= since7:
            for m in sorted({m for f in alert_rules(a, rep) for m in f.get("moddalar") or []}):
                articles.setdefault(m, {"modda": m, "shubha": 0, "tasdiqlangan": 0})[kind] += 1
    for r in reports:
        if r.get("manba") != "kuzatuv" or not r.get("kanal") or (r.get("yaratilgan") or "") < since30:
            continue
        row = per.setdefault(source_key(r.get("platforma"), r.get("kanal")), _empty())
        row["material"] += 1
        if r.get("daraja") in LEVELS and r.get("id") not in with_alert:
            row["bildirishnomasiz"] += 1
    top = sorted(articles.values(), key=lambda x: (-(x["shubha"] + x["tasdiqlangan"]), x["modda"]))
    return {"manbalar": per, "navbat": queue, "moddalar_7kun": top}
