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
KINDS = ("reklama", "noaniq", "oddiy", "tasnifsiz")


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


def checked_posts(data_dir: Path) -> list[dict]:
    """-> one row per checked post: {vaqt: datetime, manba: SOURCES, turi: KINDS}."""
    mon, checks = data_dir / "monitoring", data_dir / "tekshiruvlar"
    records = _json_files(checks)
    bulks = [(r["id"], _time(r.get("boshlangan")), _time(r.get("tugagan")),
              {(s.get("platforma"), s.get("manba")) for s in r.get("manbalar") or []})
             for r in records if r.get("tur") == "ommaviy_tekshiruv"]
    corrected = {(r.get("platforma"), r.get("kanal"), str(r.get("post_id"))): r.get("inspektor_turi")
                 for r in _jsonl(mon / "tasnif_postlar.jsonl") if r.get("inspektor_turi")}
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
