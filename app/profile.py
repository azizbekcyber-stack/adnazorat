"""Source profile page (#/manba/<id>): the account as the platform shows it, and what we found on it.

remote()  - Instagram Business Discovery (name, avatar, followers, follows, media count, bio, website, the newest 30
            posts with covers and views) or the public Telegram page (title, subscribers, description, avatar);
            cached for CACHE_H hours in monitoring/profillar/<id>.json, the avatar as <id>.jpg.
posts()   - the post grid: the platform's newest posts and every post we checked, with its state on the card
            (qizil / sariq / ehtimol / oddiy / tekshirilmagan) and where a click goes.
brands()  - brands found in the account's posts (how many posts, last date, marked as an ad or not). The native check's
            signal f ("the brand comes back") reads the same stored reports (native_ad.history_texts).
history() - the audit rows of the source, its alerts and its posts.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

CACHE_H = 6.0
GRID_LIMIT = 60
OPEN = ("yangi", "korilmoqda")


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _dir(mon: Any) -> Path:
    d = Path(mon.dir) / "profillar"
    d.mkdir(parents=True, exist_ok=True)
    return d


def avatar_path(mon: Any, sid: str) -> Path:
    return _dir(mon) / f"{sid}.jpg"


def remote(mon: Any, item: dict, refresh: bool = False) -> dict:
    """{"vaqt", "profil": {...}, "postlar": [...], "xato"?} from the cache when younger than CACHE_H hours."""
    p = _dir(mon) / f"{item['id']}.json"
    if p.exists() and not refresh:
        cached = json.loads(p.read_text(encoding="utf-8"))
        good = cached.get("oldingi_vaqt") if cached.get("xato") else cached.get("vaqt")
        # the page never asks again within CACHE_H hours of the last good fetch (also after a failed retry)
        if good and dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(good) < dt.timedelta(hours=CACHE_H):
            return cached
    out: dict[str, Any] = {"vaqt": _now(), "profil": {}, "postlar": []}
    pl, user = item["platforma"], item["username"]
    try:
        if pl == "instagram":
            from .monitoring import IG_LIMITER

            src = mon.platform_sources.get("instagram")
            if not hasattr(src, "profile"):
                raise RuntimeError("Instagram API sozlanmagan (IG_USER_ID / IG_ACCESS_TOKEN)")
            if IG_LIMITER.percent() >= 90 and not refresh:  # a page view never spends the last 10 % of the quota
                raise RuntimeError(f"Instagram API sarfi {IG_LIMITER.percent()}%: kuzatuv uchun saqlab qolindi")
            got = src.profile(user)
            out["profil"], out["postlar"] = got["profil"], got["postlar"]
            url = out["profil"].get("profile_picture_url")
            if url:
                avatar_path(mon, item["id"]).write_bytes(src.avatar(url))
        else:
            from .telegram import client, fetch_channel_info

            info = fetch_channel_info(user) or {}
            out["profil"] = {"name": info.get("nomi"), "username": user, "followers_count": info.get("obunachilar"),
                             "biography": info.get("tavsif"), "profile_picture_url": info.get("rasm_url")}
            if info.get("rasm_url"):
                with client() as c:
                    r = c.get(info["rasm_url"])
                    if r.status_code == 200:
                        avatar_path(mon, item["id"]).write_bytes(r.content)
    except Exception as e:  # noqa: BLE001 - no API / network: the page shows what we have
        out["xato"] = f"{type(e).__name__}: {str(e)[:160]}"
        if p.exists():  # keep the last good data, with the error
            old = json.loads(p.read_text(encoding="utf-8"))
            # the time of the last successful fetch (a failed attempt's own time is not it)
            good = old.get("oldingi_vaqt") if old.get("xato") else old.get("vaqt")
            out.update({"profil": old.get("profil") or {}, "postlar": old.get("postlar") or [], "oldingi_vaqt": good})
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def _report_kind(mon: Any, rid: str) -> str | None:
    try:
        r = mon.svc.load(rid)
    except Exception:  # noqa: BLE001
        return None
    if r.get("kirish_turi") == "video":
        return "video"
    return "rasm" if (r.get("dalil") or {}).get("fayl") else None


def _alerts_by_post(mon: Any, pl: str, user: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for a in mon._alerts_raw():
        if a.get("kanal") != user or a.get("platforma", "telegram") != pl:
            continue
        k = str(a.get("post_id"))
        cur = out.get(k)
        if cur is None or (a.get("holat") in OPEN and cur.get("holat") not in OPEN):
            out[k] = a
    return out


def state(alert: dict | None, record: dict | None, level: str | None) -> str:
    """The card's corner mark: qizil / sariq / ehtimol (likely hidden ad) / oddiy (checked, nothing open) /
    tekshirilmagan."""
    if alert and alert.get("holat") in OPEN:
        if alert.get("toifa") == "yashirin_reklama_ehtimoli":
            return "ehtimol"
        if level in ("QIZIL", "SARIQ"):
            return level.lower()
    if alert and alert.get("holat") == "tasdiqlangan" and level in ("QIZIL", "SARIQ"):
        return level.lower()
    return "oddiy" if record else "tekshirilmagan"


def posts(mon: Any, item: dict, remote_posts: list[dict]) -> list[dict]:
    from .bulk_results import PreviousResults

    pl, user = item["platforma"], item["username"]
    try:
        prev = PreviousResults(mon.svc.link_checker, mon)
    except Exception:  # noqa: BLE001 - no link checker: the monitor's records only
        prev = None
    alerts = _alerts_by_post(mon, pl, user)
    by_id: dict[str, dict] = {}
    for p in remote_posts:
        by_id[str(p["id"])] = {"post_id": str(p["id"]), "sana": p.get("sana"), "havola": p.get("havola"),
                               "material_turi": p.get("material_turi"), "video": bool(p.get("video_bor")),
                               "muqova": p.get("thumbnail_url") or (None if p.get("video_bor") else p.get("media_url")),
                               "korishlar": p.get("korishlar"), "layklar": p.get("layklar")}
    known = {k[2]: v for k, v in (prev.by_post.items() if prev else []) if k[0] == pl and k[1] == user}
    for pid in set(known) | set(alerts):
        by_id.setdefault(pid, {"post_id": pid})
    out = []
    for pid, row in by_id.items():
        rec = prev.get(pl, user, pid) if prev and pid in known else None
        a = alerts.get(pid)
        rid = (a or {}).get("hisobot_id") or (rec or {}).get("hisobot")
        level = None
        if rid:
            try:
                level = mon.svc.load(rid).get("daraja")
            except Exception:  # noqa: BLE001
                level = (rec or {}).get("daraja")
        row = {**row, "holat": state(a, rec, level), "daraja": level, "tur": (rec or {}).get("tur"),
               "hisobot": rid, "bildirishnoma": (a or {}).get("id"),
               "tasdiqlangan": (a or {}).get("holat") == "tasdiqlangan",
               "ochiq": bool(a and a.get("holat") in OPEN)}
        row["sana"] = row.get("sana") or (rec or {}).get("sana") or (a or {}).get("post_sanasi")
        row["havola"] = row.get("havola") or (rec or {}).get("havola") or ((a or {}).get("material") or {}).get("havola")
        if not row.get("muqova") and rid:  # our own copy: the report's frame or image
            kind = _report_kind(mon, rid)
            row["muqova"] = f"/api/reports/{rid}/kadr/0" if kind == "video" else (
                f"/api/reports/{rid}/rasm" if kind == "rasm" else ((a or {}).get("material") or {}).get("rasm"))
            row["video"] = row.get("video") or kind == "video"
        if row.get("korishlar") is None and a:
            row["korishlar"] = (a.get("material") or {}).get("korishlar")
        row["ochish"] = f"/kuzatuv/{a['id']}" if a else (f"/natija/{rid}" if rid else None)
        out.append(row)
    out.sort(key=lambda r: str(r.get("sana") or ""), reverse=True)
    return out[:GRID_LIMIT]


def brands(mon: Any, item: dict) -> list[dict]:
    """Brands found in the account's posts: the classification's advertiser and the native check's brand, from the
    stored reports, alerts and the monitor's lists. The account itself and platforms are left out."""
    from .native_ad import _is_platform, _owned, phon

    pl, user = item["platforma"], item["username"]
    owner = [user, item.get("nom") or ""]
    seen: dict[str, dict] = {}

    def add(name: str | None, post: str | None, date: str | None, marked: bool | None):
        if not name or _owned(name, owner) or _is_platform(name) or len(name.strip()) < 2:
            return
        key = phon(re.split(r"[\s_.]+", name.strip())[0]) or name.lower()  # "MODAILY" = "modaily_cis"
        b = seen.setdefault(key, {"brend": name, "postlar": set(), "oxirgi": "", "belgi": {"bor": 0, "yoq": 0,
                                                                                          "nomalum": 0}, "_seen": set()})
        if "_" in b["brend"] and "_" not in name:  # the brand's name, not its handle
            b["brend"] = name
        if post and post in b["_seen"]:  # one post counted once (an alert and its report are the same post)
            if marked is not None and b["belgi"]["nomalum"]:
                b["belgi"]["nomalum"] -= 1
                b["belgi"]["bor" if marked else "yoq"] += 1
            return
        if post:
            b["_seen"].add(post)
            b["postlar"].add(post)
        b["oxirgi"] = max(b["oxirgi"], date or "")
        b["belgi"]["bor" if marked else "yoq" if marked is False else "nomalum"] += 1

    for a in mon._alerts_raw():
        if a.get("kanal") == user and a.get("platforma", "telegram") == pl:
            t = a.get("tasnif") or {}
            add(t.get("reklama_beruvchi"), (a.get("material") or {}).get("havola") or str(a.get("post_id")),
                a.get("post_sanasi") or a.get("yaratilgan"), t.get("belgi_bor"))
    plain = Path(mon.dir) / "tasnif_postlar.jsonl"
    for line in plain.read_text(encoding="utf-8").splitlines() if plain.exists() else []:
        r = json.loads(line)
        if r.get("kanal") == user and r.get("platforma") == pl:
            t = r.get("tasnif") or {}
            add(t.get("reklama_beruvchi"), r.get("havola") or str(r.get("post_id")), r.get("sana"), t.get("belgi_bor"))
    for p in (Path(mon.svc.data_dir) / "reports").glob("*.json"):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        d = r.get("dalil") or {}
        if r.get("kanal") != user or d.get("manba") != "kuzatuv" or (d.get("platforma") or pl) != pl:
            continue
        key = d.get("havola") or r["id"]
        add((d.get("post_tasnifi") or {}).get("reklama_beruvchi"), key, d.get("post_sanasi") or r.get("yaratilgan"), None)
        add((r.get("yashirin_reklama") or {}).get("brend"), key, d.get("post_sanasi") or r.get("yaratilgan"), False
            if (r.get("yashirin_reklama") or {}).get("xulosa") else None)
    out = [{"brend": b["brend"], "postlar": len(b["postlar"]), "oxirgi": b["oxirgi"] or None, "belgi": b["belgi"]}
           for b in seen.values()]
    out.sort(key=lambda b: (-b["postlar"], -(len(b["oxirgi"] or "")), b["brend"].lower()))
    return out


def _brands(mon: Any, item: dict) -> list[dict]:
    """TARMOQ=1: the "Brendlar" tab from the advertiser network (aliases grouped, a link to the advertiser);
    otherwise as before (brands())."""
    import os

    if os.environ.get("TARMOQ", "0") == "1":
        try:
            from .tarmoq import source_brands

            return source_brands(mon, item["platforma"], item["username"])
        except Exception:  # noqa: BLE001 - the old list
            pass
    return brands(mon, item)


def history(mon: Any, item: dict, alert_ids: set[str], limit: int = 50) -> list[dict]:
    pl, user = item["platforma"], item["username"]
    keys = {item["id"]} | {f"bildirishnoma/{a}" for a in alert_ids}
    prefixes = (f"post/{'ig' if pl == 'instagram' else 'tg'}-{user}/", f"post/{pl}/{user}/")
    p = Path(mon.dir) / "audit.jsonl"
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines() if p.exists() else []:
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        m = str(r.get("manba") or "")
        if m in keys or m.startswith(prefixes):
            rows.append({k: r.get(k) for k in ("vaqt", "kim", "amal", "manba", "oldin", "keyin")})
    return rows[::-1][:limit]


def build(mon: Any, sid: str, refresh: bool = False) -> dict | None:
    item = mon.registry.get(sid) if mon.registry is not None else None
    if item is None:
        return None
    rem = remote(mon, item, refresh)
    counts = mon.case_counts()
    row = mon._registry_row(item, None, counts)
    grid = posts(mon, item, rem.get("postlar") or [])
    alerts = [a for a in mon._alerts_raw() if a.get("kanal") == item["username"]
              and a.get("platforma", "telegram") == item["platforma"]]
    open_rows = []
    for a in alerts:
        if a.get("holat") in OPEN:
            try:
                open_rows.append(mon.row(a, counts=counts))
            except Exception:  # noqa: BLE001 - a report was removed
                continue
    open_rows.sort(key=lambda r: ({"QIZIL": 0, "SARIQ": 1}.get(r["daraja"], 2), r["yaratilgan"]))
    prof = rem.get("profil") or {}
    avatar = avatar_path(mon, sid)
    return {
        "manba": row,
        "profil": {"nomi": prof.get("name") or row.get("nomi"), "username": item["username"],
                   "platforma": item["platforma"], "turi": item.get("turi") or "bloger",
                   "obunachilar": prof.get("followers_count") if prof.get("followers_count") is not None
                   else row.get("auditoriya"),
                   "kuzatadi": prof.get("follows_count"), "postlar": prof.get("media_count"),
                   "bio": prof.get("biography"), "website": prof.get("website"),
                   "avatar": f"/api/monitoring/sources/{sid}/avatar" if avatar.exists() else None,
                   "havola": row.get("havola"), "tasdiqlangan_akkaunt": prof.get("is_verified")},
        "korsatkichlar": {"tekshirilgan_postlar": sum(1 for g in grid if g["holat"] != "tekshirilmagan"),
                          "ochiq_qizil": row.get("ochiq_qizil", 0), "ochiq_sariq": row.get("ochiq_sariq", 0),
                          "ehtimol": row.get("ehtimol", 0), "tasdiqlangan": row.get("qoidabuzarlik", 0),
                          "oxirgi_tekshiruv": row.get("oxirgi_tekshiruv") or None},
        "postlar": grid, "ochiq_ishlar": open_rows, "brendlar": _brands(mon, item),
        "tarix": history(mon, item, {a["id"] for a in alerts}),
        # with an API error the platform data is the last saved one: its own time (None: never fetched)
        "yangilangan": rem.get("oldingi_vaqt") if rem.get("xato") else rem.get("vaqt"), "xato": rem.get("xato"),
    }
