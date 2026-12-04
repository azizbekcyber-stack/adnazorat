"""Per-post results of a bulk check (Ommaviy tekshiruv), the same row shape as a link check (Havola tekshiruvi), so
both result pages use one view.

A post seen before (by the monitor, an earlier bulk check or a link check) is not analysed again: its stored result
is shown in the list with "avval tahlil qilingan · date · which check" and is counted in every count. A post whose
result was not stored is listed as "avval ko'rilgan, natija saqlanmagan" and counted only there (not as 0 of a type).
A stored reklama QIZIL/SARIQ result without an alert gets one (bulk checks run on monitored sources only).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LEVEL_RANK = {"QIZIL": 0, "SARIQ": 1}
KIND_RANK = {"reklama": 0, "yashirin_reklama_ehtimoli": 1, "noaniq": 2, "oddiy": 3}
NATIVE = "yashirin_reklama_ehtimoli"  # counted as "yashirin_ehtimol"; not QIZIL/SARIQ in the counts
RESULT_KEYS = ("tur", "sabab", "reklama_shakli", "llm_asl", "hisobot", "daraja", "sarlavha", "material_turi",
               "matn_boshi")


def sort_rows(rows: list[dict]) -> list[dict]:
    """QIZIL -> SARIQ (reklama) -> noaniq -> oddiy -> no stored result -> error; newest first inside a group."""
    def group(r: dict) -> int:
        if r.get("holat") == "xato":
            return 9
        if r.get("holat") == "natijasiz":
            return 8
        if r.get("tur") == "reklama":
            return LEVEL_RANK.get(r.get("daraja"), 2)
        return 2 + KIND_RANK.get(r.get("tur"), 4)  # likely hidden ad (3), noaniq (4), oddiy (5)
    newest = sorted(rows, key=lambda r: r.get("sana") or "", reverse=True)
    return sorted(newest, key=group)  # stable: newest first stays inside a group


def count(c: dict, row: dict) -> None:
    """Add one row to a source's counts (the same keys as before; "natijasiz": seen, result not stored)."""
    if row.get("avval"):
        c["avval_korilgan"] = c.get("avval_korilgan", 0) + 1
    if row.get("holat") == "xato":
        c["xato"] = c.get("xato", 0) + 1
        return
    if row.get("holat") == "natijasiz":
        c["natijasiz"] = c.get("natijasiz", 0) + 1
        return
    c["tekshirildi"] = c.get("tekshirildi", 0) + 1
    t = row.get("tur")
    if t == NATIVE:  # a likely hidden ad: its own count (no level until the payment fact is established)
        c["yashirin_ehtimol"] = c.get("yashirin_ehtimol", 0) + 1
    elif t in KIND_RANK:
        c[t] = c.get(t, 0) + 1
    if row.get("daraja") in LEVEL_RANK and t != NATIVE:
        c[row["daraja"]] = c.get(row["daraja"], 0) + 1
        if t == "noaniq":
            c["noaniq_sariq_qizil"] = c.get("noaniq_sariq_qizil", 0) + 1
    if row.get("bildirishnoma"):
        c["bildirishnoma"] = c.get("bildirishnoma", 0) + 1


def report_title(svc: Any, rid: str | None) -> str | None:
    if not rid:
        return None
    try:
        rep = svc.load(rid)
    except Exception:  # noqa: BLE001 - a removed report: no title
        return None
    tops = sorted(rep.get("topilmalar") or [], key=lambda f: (LEVEL_RANK.get(f.get("daraja"), 2), len(f.get("moddalar") or [])))
    return tops[0].get("nomi") if tops else None


class PreviousResults:
    """Stored results of posts, newest first: link-check and bulk-check records, the monitor's log, the link-check
    cache. Built once per bulk run (or record rebuild)."""

    def __init__(self, checker: Any, mon: Any, exclude: str | None = None):
        self.svc = checker.svc
        self.by_post: dict[tuple[str, str, str], dict] = {}
        rows: list[tuple[tuple, dict]] = []
        for rec in _records(checker.dir):
            if rec.get("id") == exclude:
                continue
            if rec.get("tur") == "tekshiruv":
                for p in rec.get("postlar") or []:
                    if p.get("holat") == "tayyor" and not p.get("keshdan"):
                        rows.append(((rec.get("platforma"), rec.get("manba"), str(p["post_id"])),
                                     {**p, "avval": {"sana": rec.get("tugagan"), "tekshiruv": rec["id"],
                                                     "tekshiruv_turi": "havola"}}))
            elif rec.get("tur") == "ommaviy_tekshiruv":
                for s in rec.get("manbalar") or []:
                    for p in s.get("postlar") or []:
                        if p.get("holat") == "tayyor" and not p.get("avval"):
                            rows.append(((s.get("platforma"), s.get("manba"), str(p["post_id"])),
                                         {**p, "avval": {"sana": rec.get("tugagan"), "tekshiruv": rec["id"],
                                                         "tekshiruv_turi": "ommaviy"}}))
        from .stats import current_types

        corrected = current_types(Path(mon.dir))
        for r in _jsonl(Path(mon.dir) / "postlar.jsonl"):
            if r.get("xato") or not r.get("tasnif"):
                continue
            k = (r.get("platforma", "telegram"), r.get("kanal"), str(r.get("id")))
            if r.get("ommaviy") == exclude and exclude:
                continue
            t = r["tasnif"]
            rows.append((k, {"post_id": k[2], "havola": r.get("havola"), "sana": r.get("sana"), "holat": "tayyor",
                             "tur": corrected.get(k) or t.get("turi"), "sabab": t.get("sabab"),
                             "reklama_shakli": t.get("reklama_shakli"), "llm_asl": t.get("llm_asl"),
                             "hisobot": r.get("hisobot"), "daraja": r.get("daraja"),
                             "bildirishnoma": r.get("bildirishnoma"),
                             "_sarlavha_kerak": True,
                             "avval": {"sana": r.get("vaqt"), "tekshiruv": r.get("ommaviy"),
                                       "tekshiruv_turi": "ommaviy" if r.get("ommaviy") else "kuzatuv"}}))
        reset = mon.cache_reset_times() if hasattr(mon, "cache_reset_times") else {}
        for k, row in rows:
            cleared = reset.get((k[0], k[1]))
            if cleared and (row["avval"].get("sana") or "") < cleared:
                continue  # the source was taken off the monitoring after this result: checked anew
            old = self.by_post.get(k)
            if old is None or (row["avval"].get("sana") or "") >= (old["avval"].get("sana") or ""):
                self.by_post[k] = row
        self.cache = checker._load_cache()

    def get(self, platform: str, name: str, post_id: Any) -> dict | None:
        k = (platform, name, str(post_id))
        row = self.by_post.get(k)
        if row is None:
            hit = next((v for ck, v in self.cache.items() if ck.startswith(f"{platform}/{name}/{post_id}/")), None)
            if hit is None:
                return None
            row = {**{x: hit.get(x) for x in RESULT_KEYS}, "post_id": str(post_id), "holat": "tayyor",
                   "avval": {"sana": None, "tekshiruv": None, "tekshiruv_turi": "havola"}}
        row = dict(row)
        if row.pop("_sarlavha_kerak", False):
            row["sarlavha"] = report_title(self.svc, row.get("hisobot"))
        return row


class AlertIndex:
    """Which posts already have an alert (any state: a cancelled or rejected one is not made again)."""

    def __init__(self, mon: Any):
        self.mon = mon
        self.ids = {(a.get("platforma", "telegram"), a.get("kanal"), str(a.get("post_id"))): a["id"]
                    for a in mon._alerts_raw()}

    def _kind(self, platform: str, name: str) -> str:
        reg = getattr(self.mon, "registry", None)
        return reg.source_type(platform, name) if reg is not None else "bloger"

    def ensure(self, platform: str, name: str, row: dict, bulk_id: str | None, reason: str) -> str | None:
        """-> the post's alert id: the existing one, or a new one for a stored reklama QIZIL/SARIQ result."""
        k = (platform, name, str(row["post_id"]))
        if k in self.ids:
            return self.ids[k]
        native = row.get("tur") == NATIVE
        if not row.get("hisobot") or not (native or (row.get("tur") == "reklama" and row.get("daraja") in LEVEL_RANK)):
            return None
        try:
            rep = self.mon.svc.load(row["hisobot"])
        except Exception:  # noqa: BLE001 - the report is gone: no alert
            return None
        post = {"platforma": platform, "kanal": name, "id": str(row["post_id"]), "sana": row.get("sana"),
                "havola": row.get("havola"), "material_turi": row.get("material_turi"), "_ommaviy": bulk_id,
                "_tasnif": {"turi": row.get("tur"), "reklama_shakli": row.get("reklama_shakli"),
                            "sabab": row.get("sabab"), "llm_asl": row.get("llm_asl"),
                            "brend_qoidasi": row.get("brend_qoidasi"), "manba_turi": self._kind(platform, name)}}
        aid = self.mon._alert(post, rep, [reason])
        self.ids[k] = aid
        return aid


def analysis_kind(post: dict | None = None, report: dict | None = None, analysed: bool = True) -> str | None:
    """What was analysed: "video" (frames + speech), "matn_muqova" (a video whose file Instagram did not give or that
    did not download: caption + cover only), "rasm" (an image post), "matn" (text only), "tasnif" (classified
    "oddiy" from the caption, cover, speech and 4 frames: no full analysis). None: unknown."""
    if post is not None:
        if post.get("video_qolda"):
            return "matn_muqova"
        if not analysed:
            return "tasnif"
        if post.get("video"):
            return "video"
        if post.get("video_qolda"):
            return "matn_muqova"
        return "rasm" if post.get("rasm") else "matn"
    if report is not None:
        d = report.get("dalil") or {}
        if report.get("kirish_turi") == "video":
            return "video"
        if d.get("video_qolda"):
            return "matn_muqova"
        return "rasm" if d.get("fayl") else "matn"
    return None


def with_analysis_kind(svc: Any, rows: list[dict]) -> list[dict]:
    """Rows stored before the field existed: the kind from their report."""
    for r in rows:
        if not r.get("hisobot") and r.get("tur") == "oddiy" and r.get("tahlil_turi") in ("video", "rasm", "matn"):
            r["tahlil_turi"] = "tasnif"  # stored as the media kind, but only the classification ran
        if r.get("tahlil_turi") is None and r.get("hisobot"):
            try:
                r["tahlil_turi"] = analysis_kind(report=svc.load(r["hisobot"]))
            except Exception:  # noqa: BLE001 - a removed report
                pass
    return rows


def previous_row(post: dict, prev: dict | None) -> dict:
    """The list row of a post seen before: its stored result, or "natijasiz"."""
    base = {"post_id": str(post["id"]), "havola": post.get("havola"), "sana": post.get("sana"),
            "material_turi": post.get("material_turi"), "matn_boshi": (post.get("matn") or "")[:160]}
    if prev is None:
        return {**base, "holat": "natijasiz", "avval": {"sana": None, "tekshiruv": None, "tekshiruv_turi": None}}
    return {**base, **{k: v for k, v in prev.items() if v is not None or k not in base}}


def new_row(svc: Any, post: dict, row: dict) -> dict:
    """The list row of a post analysed now (Monitor._handle's log row)."""
    t = row.get("tasnif") or {}
    out = {"post_id": str(post["id"]), "havola": post.get("havola"), "sana": post.get("sana"),
           "material_turi": post.get("material_turi"), "matn_boshi": (post.get("matn") or "")[:160]}
    if row.get("xato"):
        return {**out, "holat": "xato", "xato": row["xato"]}
    return {**out, "holat": "tayyor", "tahlil_turi": analysis_kind(post, analysed=bool(row.get("hisobot"))),
            "tur": t.get("turi"), "sabab": t.get("sabab"),
            "reklama_shakli": t.get("reklama_shakli"), "llm_asl": t.get("llm_asl"), "hisobot": row.get("hisobot"),
            "daraja": row.get("daraja"), "sarlavha": report_title(svc, row.get("hisobot")),
            "bildirishnoma": row.get("bildirishnoma")}


def _records(folder: Path) -> list[dict]:
    out = []
    for p in sorted(Path(folder).glob("*.json")):
        if p.name == "postlar_kesh.json":
            continue
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(r, dict) and r.get("id"):
            out.append(r)
    return out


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


def recount(record: dict) -> dict:
    """A bulk record's counts again from its post lists (after a rebuild or a reclassification)."""
    from .link_check import _zero_counts

    total = _zero_counts()
    for s in record.get("manbalar") or []:
        if s.get("postlar") is None:
            continue
        c = _zero_counts()
        for row in s["postlar"]:
            count(c, row)
        s["sanoqlar"] = c
        s["bildirishnomalar"] = [r["bildirishnoma"] for r in s["postlar"] if r.get("bildirishnoma")]
        s["postlar"] = sort_rows(s["postlar"])
    for s in record.get("manbalar") or []:
        for k in total:
            total[k] += (s.get("sanoqlar") or {}).get(k, 0)
        total["xato"] += 1 if s.get("holat") == "xato" else 0
    record["sanoqlar"] = total
    return record


def rebuild_bulk_record(checker: Any, mon: Any, record: dict) -> bool:
    """An old bulk record without post lists (before they were stored): the lists from the stored results.
    Posts analysed in this check: the monitor's log rows marked with it (or, older, in its time window); posts seen
    before: the newest stored results of the source, up to the number of posts the check fetched. Marked
    "qayta_tiklandi". Alerts for stored reklama QIZIL/SARIQ results are made if missing. -> changed?"""
    if record.get("tur") != "ommaviy_tekshiruv" or all(s.get("postlar") is not None for s in record.get("manbalar") or []):
        return False
    previous, alerts = PreviousResults(checker, mon, exclude=record["id"]), AlertIndex(mon)
    log = _jsonl(Path(mon.dir) / "postlar.jsonl")
    a, b = record.get("boshlangan") or "", record.get("tugagan") or ""
    for s in record.get("manbalar") or []:
        if s.get("postlar") is not None:
            continue
        pl, name = s["platforma"], s["manba"]
        mine = [r for r in log if r.get("platforma", "telegram") == pl and r.get("kanal") == name
                and (r.get("ommaviy") == record["id"] or ("ommaviy" not in r and a <= (r.get("vaqt") or "") <= b))]
        rows, ids = [], set()
        for r in mine:
            row = new_row(checker.svc, {"id": r["id"], "havola": r.get("havola"), "sana": r.get("sana")}, r)
            rows.append(row)
            ids.add(str(r["id"]))
        want = s.get("jami") or len(rows)
        earlier = [v for (p_, n_, pid), v in previous.by_post.items() if p_ == pl and n_ == name and pid not in ids]
        cached = [ck.split("/")[2] for ck in previous.cache if ck.startswith(f"{pl}/{name}/")]
        for pid in cached:
            if pid not in ids and not any(str(v.get("post_id")) == pid for v in earlier):
                hit = previous.get(pl, name, pid)
                if hit:
                    earlier.append(hit)
        earlier.sort(key=lambda v: v.get("sana") or "", reverse=True)
        for v in earlier[:max(0, want - len(rows))]:
            row = previous.get(pl, name, v["post_id"]) or v
            row = {**row, "avval": row.get("avval") or {"sana": None, "tekshiruv": None, "tekshiruv_turi": "havola"}}
            row["bildirishnoma"] = alerts.ensure(pl, name, row, record["id"],
                                                 "ommaviy tekshiruv (avval tahlil qilingan natija)")
            rows.append(row)
        for row in rows:
            if row.get("holat") == "tayyor" and not row.get("bildirishnoma"):
                row["bildirishnoma"] = alerts.ids.get((pl, name, str(row["post_id"])))
        missing = want - len(rows)
        rows += [{"post_id": f"noma'lum-{i + 1}", "havola": None, "sana": None, "holat": "natijasiz",
                  "avval": {"sana": None, "tekshiruv": None, "tekshiruv_turi": None}} for i in range(max(0, missing))]
        s["postlar"] = rows
    record["qayta_tiklandi"] = ("Postlar ro'yxati saqlangan natijalardan qayta tiklandi (bu tekshiruv ro'yxat "
                                "saqlanishidan oldin o'tkazilgan)")
    recount(record)
    return True
