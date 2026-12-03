"""Advertiser <-> source network: which brands advertise through which bloggers and channels.

Behind the feature flag TARMOQ=1 (default 0: the page, the API and the profile/native hooks are off).

Advertiser names come from the post classification's advertiser (LLM), the native check's brand (screen text / OCR)
and the caption's @mentions that sound like one of them. A canonical key (lower case, Latin, no spaces or signs,
look-alike digits 1->i and 0->o, country / "official" tails dropped) groups the names: keys with a similarity >= 0.85
or one key starting with the other (5+ letters) are one advertiser ("1XBET", "IXBET OATANS", "1xBet Özbekiston"
-> 1xBet). Every alias is kept. A key once given to an advertiser stays there (tarmoq/beruvchilar.json), so a
manual merge or split (audited) is not undone by the next computation.

An edge advertiser -> source: posts, posts without an ad marker, open / confirmed cases, total reach, last date,
relation (o'z akkaunti / homiylik / noaniq). Nothing stored by the monitor is changed.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
from collections import Counter
from pathlib import Path
from typing import Any

FLAG = "TARMOQ"
SIMILAR = 0.85
PREFIX_MIN = 5
TAIL_WORDS = {"ozbekiston", "uzbekistan", "uzbekiston", "uzb", "uz", "official", "rasmiy", "oficial", "cis", "kz",
              "ru", "com", "tashkent", "toshkent"}
LIKELY = "yashirin_reklama_ehtimoli"
_lock = threading.RLock()


def enabled() -> bool:
    return os.environ.get(FLAG, "0") == "1"


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------------------------------------------
# names
# ---------------------------------------------------------------------------------------------------------------

def _words(name: str) -> list[str]:
    from .normalize import fold_key

    t = fold_key((name or "").replace("@", " ").replace("_", " ").replace(".", " ")).replace("'", "")
    return re.findall(r"[a-z0-9]+", t)


def canon(name: str | None) -> str:
    """"1xBet Özbekiston" -> "ixbet"; "MODAILY" -> "modaily"; "modaily_cis" -> "modaily"."""
    ws = _words(re.sub(r"\(.*?\)|\(.*$", " ", name or ""))  # "TECNO (TECNO SPARK 50 Pro)" -> TECNO
    while len(ws) > 1 and ws[-1] in TAIL_WORDS:
        ws.pop()
    k = "".join(ws)
    k = k.replace("1", "i").replace("0", "o")  # OCR / typing look-alikes: 1XBET = IXBET
    return k


def similar(a: str, b: str) -> bool:
    from rapidfuzz import fuzz

    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    if len(short) >= PREFIX_MIN and long_.startswith(short):
        return True
    return fuzz.ratio(a, b) / 100 >= SIMILAR


def display(aliases: dict[str, int]) -> str:
    """The advertiser's shown name: the most used alias, its country / "official" tail dropped; a mixed-case
    spelling ("1xBet") before an all-caps one ("1XBET"); the shortest key first."""
    def clean(a: str) -> str:
        parts = re.sub(r"\(.*?\)|\(.*$", " ", a).strip().lstrip("@").split()
        while len(parts) > 1 and canon(parts[-1]) in TAIL_WORDS | {""}:
            parts.pop()
        return " ".join(parts)

    def rank(a: str):
        c = clean(a)
        return (len(canon(a)), -aliases[a], c.isupper() or c.islower(), "_" in c, c)

    best = min(aliases, key=rank)
    return clean(best)


# An operating system / phone interface is not an advertiser (HiOS is TECNO's interface: the post advertises TECNO)
OS_NAMES = ("hios", "hyperos", "miui", "oneui", "ios", "ipados", "android", "coloros", "emui", "harmonyos",
            "oxygenos", "funtouchos", "funtouch", "realmeui", "magicos", "xos", "originos", "windows", "macos",
            "linux", "wearos", "tizen", "hongmeng")
# Common words read on screen are not brands unless the LLM, the caption or the speech names them
COMMON_WORDS = {"new", "sale", "top", "hit", "best", "super", "mega", "free", "promo", "bonus", "shop", "store",
                "market", "yangi", "aksiya", "aktsiya", "chegirma", "skidka", "skidki", "novinka", "novinki",
                "sotuv", "sotuvda", "bepul", "reklama", "xit", "lux", "premium", "original", "official", "uz",
                "akciya", "rasprodazha", "sovga", "sovgʻa", "tekin", "arzon"}
# where a name comes from, most trusted first: the alert's classification (after the native check), the first
# classification, a video ad segment, the screen (OCR: native brand, cheap check), a caption @tag
RANK = {"akkaunt": 0, "tasnif": 0, "tasnif_asl": 1, "qism": 2, "ocr": 3, "teg": 4}
STRONG = {"akkaunt", "tasnif", "tasnif_asl", "qism"}


def is_os_name(name: str | None) -> bool:
    from rapidfuzz import fuzz

    k = canon(name)
    return any(k == o or (len(o) >= 4 and len(k) >= 4 and fuzz.ratio(k, o) >= 85) for o in OS_NAMES)


def _bad(name: str | None, owner: list[str]) -> bool:
    """Never an advertiser: empty, a platform (Telegram, Instagram), an operating system or interface (HiOS)."""
    from .native_ad import _is_platform

    k = canon(name)
    return len(k) < 2 or _is_platform(name) or k in {"nomalum", "none", "null"} or is_os_name(name)


def _weak_word(name: str) -> bool:
    k = canon(name)
    return len(k) < 3 or k in COMMON_WORDS


def _said(name: str, text: str) -> bool:
    """The name as a whole word (or joined words) of the caption / speech."""
    k = canon(name)
    words = _words(text)
    joined = {"".join(words[i:i + n]) for n in (1, 2, 3) for i in range(len(words) - n + 1)}
    return bool(k) and (k in {w.replace("1", "i").replace("0", "o") for w in joined})


def resolve(r: dict, rejected: set[str] | None = None) -> list[tuple[str, str]]:
    """One post's advertiser names -> the ones kept: the most trusted name and its aliases (one product = one
    advertiser); another advertiser only from another ad segment of the video. A rejected advertiser's names
    (the inspector's "Bu reklama beruvchi emas"), platforms, operating systems / interfaces and common or very
    short words read only on screen (not confirmed by the LLM, the caption or the speech) are dropped."""
    rejected = rejected or set()
    text = f"{r.get('matn') or ''}\n{r.get('nutq') or ''}"
    cands = [(n, src) for n, src in r["nomlar"] if canon(n) not in rejected and not _bad(n, [])]

    def confirmed(n: str) -> bool:
        if any(src in STRONG and similar(canon(x), canon(n)) for x, src in cands):  # the LLM names it too
            return True
        if canon(n) in COMMON_WORDS:  # "new" in "creating new opportunities" is a word, not a brand: only a tag counts
            return any(canon(m.group(1)) == canon(n) for m in re.finditer(r"[@#]([\w.]{2,30})", r.get("matn") or ""))
        return _said(n, text)

    cands = [(n, src) for n, src in cands if src in STRONG or not _weak_word(n) or confirmed(n)]
    if not cands:
        return []
    primary = min(cands, key=lambda x: RANK.get(x[1], 9))
    keep = [x for x in cands if similar(canon(x[0]), canon(primary[0]))]
    others = []  # another product: only a different ad segment of the same video
    for n, src in cands:
        if src == "qism" and r.get("qismlar_soni", 0) > 1 and not any(similar(canon(n), canon(k)) for k, _s in keep + others):
            others.append((n, src))
    for n, src in cands:  # the aliases of those segment advertisers
        if (n, src) not in keep and (n, src) not in others and any(similar(canon(n), canon(o)) for o, _s in others):
            others.append((n, src))
    return keep + others


# ---------------------------------------------------------------------------------------------------------------
# posts: every analysed or classified post with its advertiser names
# ---------------------------------------------------------------------------------------------------------------

def collect(mon: Any, rejected: set[str] | None = None) -> list[dict]:
    """One row per post (platform, source, link): advertiser names (resolve()), ad marker, form, reach, the alert
    (state). rejected: alias keys of advertisers the inspector marked "not an advertiser"."""
    from .stats import is_likely, is_open

    data = Path(mon.svc.data_dir)
    posts: dict[tuple, dict] = {}

    def row(pl, ch, link, **kw) -> dict:
        key = (pl or "telegram", ch, link)
        r = posts.setdefault(key, {"platforma": pl or "telegram", "kanal": ch, "havola": link, "nomlar": [],
                                   "belgi_bor": None, "reklama_shakli": None, "turi": None, "sana": None,
                                   "qamrov": None, "bildirishnoma": None, "holat": None, "daraja": None,
                                   "hisobot": None, "matn": "", "nutq": "", "qismlar_soni": 0,
                                   "sabab": None, "post_id": None})
        for k, v in kw.items():
            if v is not None and r.get(k) in (None, "", []):
                r[k] = v
        return r

    def names(r: dict, *items):
        for n, src in items:
            if n and n not in [x[0] for x in r["nomlar"]]:
                r["nomlar"].append((n, src))

    reports: dict[str, dict] = {}
    for p in (data / "reports").glob("*.json"):
        try:
            rep = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (rep.get("dalil") or {}).get("manba") == "kuzatuv":
            reports[rep["id"]] = rep
    linked = set()
    for a in mon._alerts_raw():
        if a.get("holat") == "bekor_qilindi":
            continue
        rep = reports.get(a.get("hisobot_id")) or {}
        d = rep.get("dalil") or {}
        t = a.get("tasnif") or d.get("post_tasnifi") or {}
        link = (a.get("material") or {}).get("havola") or d.get("havola") or str(a.get("post_id"))
        level = rep.get("daraja")
        state = "binafsha" if is_likely(a) else ({"QIZIL": "qizil", "SARIQ": "sariq"}.get(level) if is_open(a, level)
                                                 else ("tasdiqlangan" if a.get("holat") == "tasdiqlangan" else None))
        r = row(a.get("platforma"), a.get("kanal"), link, belgi_bor=t.get("belgi_bor"),
                reklama_shakli=t.get("reklama_shakli"), turi=t.get("turi"), sana=a.get("post_sanasi") or a.get("yaratilgan"),
                sabab=t.get("sabab"), post_id=str(a.get("post_id")) if a.get("post_id") is not None else None,
                qamrov=(a.get("material") or {}).get("korishlar"), bildirishnoma=a.get("id"), holat=state,
                daraja=level, hisobot=a.get("hisobot_id"), matn=d.get("izoh_matn") or "",
                nutq=" ".join(x.get("matn") or "" for x in (((rep.get("video") or {}).get("nutq") or {}).get("segmentlar") or [])))
        segs = (rep.get("video") or {}).get("reklama_qismlari") or []
        r["qismlar_soni"] = max(r["qismlar_soni"], len(segs))
        names(r, (t.get("reklama_beruvchi"), "tasnif"), ((d.get("post_tasnifi") or {}).get("reklama_beruvchi"), "tasnif_asl"),
              *[(q.get("reklama_beruvchi"), "qism") for q in segs],
              ((rep.get("yashirin_reklama") or {}).get("brend"), "ocr"))
        linked.add(a.get("hisobot_id"))
    for rid, rep in reports.items():
        if rid in linked:
            continue
        d = rep.get("dalil") or {}
        t = d.get("post_tasnifi") or {}
        r = row(d.get("platforma"), rep.get("kanal"), d.get("havola") or rid, belgi_bor=t.get("belgi_bor"),
                reklama_shakli=t.get("reklama_shakli"), turi=t.get("turi"), sana=d.get("post_sanasi") or rep.get("yaratilgan"),
                sabab=t.get("sabab"),
                qamrov=d.get("korishlar"), daraja=rep.get("daraja"), hisobot=rid, matn=d.get("izoh_matn") or "",
                nutq=" ".join(x.get("matn") or "" for x in (((rep.get("video") or {}).get("nutq") or {}).get("segmentlar") or [])))
        segs = (rep.get("video") or {}).get("reklama_qismlari") or []
        r["qismlar_soni"] = max(r["qismlar_soni"], len(segs))
        names(r, (t.get("reklama_beruvchi"), "tasnif_asl"), *[(q.get("reklama_beruvchi"), "qism") for q in segs],
              ((rep.get("yashirin_reklama") or {}).get("brend"), "ocr"))
    for fname in ("tasnif_postlar.jsonl", "postlar.jsonl"):
        p = Path(mon.dir) / fname
        for line in p.read_text(encoding="utf-8").splitlines() if p.exists() else []:
            try:
                x = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = x.get("tasnif") or {}
            if not t.get("reklama_beruvchi") or t.get("turi") == "oddiy":
                continue
            r = row(x.get("platforma"), x.get("kanal"), x.get("havola") or str(x.get("post_id") or x.get("id")),
                    belgi_bor=t.get("belgi_bor"), reklama_shakli=t.get("reklama_shakli"), turi=t.get("turi"),
                    sana=x.get("sana"), qamrov=x.get("korishlar"), hisobot=x.get("hisobot"), sabab=t.get("sabab"),
                    post_id=str(x.get("post_id") or x.get("id") or "") or None)
            names(r, (t.get("reklama_beruvchi"), "tasnif_asl"), ((t.get("arzon_tekshiruv") or {}).get("brend"), "ocr"))
    reg = getattr(mon, "registry", None)
    out = []
    for r in posts.values():
        main = [n for n, _s in r["nomlar"]]
        for m in re.finditer(r"@([\w.]{3,30})", r.get("matn") or ""):  # a caption @tag that sounds like one of them
            if any(similar(canon(m.group(1)), canon(n)) for n in main):
                r["nomlar"].append((m.group(0), "teg"))
        r["nomlar"] = resolve(r, rejected)
        if not r["nomlar"] and reg is not None and reg.source_type(r["platforma"], r["kanal"]) == "brend":
            # a brand's own account: its posts are its own ads (the brand rule), the advertiser is the account
            meta = mon.meta.get(("ig:" if r["platforma"] == "instagram" else "") + r["kanal"]) or {}
            r["nomlar"].append((meta.get("nomi") or r["kanal"], "akkaunt"))
            r["reklama_shakli"] = r.get("reklama_shakli") or "oz_mahsuloti"
        for k in ("matn", "nutq", "qismlar_soni"):
            r.pop(k, None)
        if r["nomlar"]:
            out.append(r)
    return out


# ---------------------------------------------------------------------------------------------------------------
# advertisers (sticky key assignment + manual merge / split)
# ---------------------------------------------------------------------------------------------------------------

def _store_path(mon: Any) -> Path:
    return Path(mon.svc.data_dir) / "tarmoq" / "beruvchilar.json"


def _load(mon: Any) -> dict:
    p = _store_path(mon)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"beruvchilar": {}}


def _save(mon: Any, data: dict) -> None:
    from .atomic import write_text

    p = _store_path(mon)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_text(p, json.dumps(data, ensure_ascii=False, indent=1))


def _new_id(key: str, taken: set[str]) -> str:
    base = "B-" + (key[:24] or "x")
    i, out = 2, base
    while out in taken:
        out, i = f"{base}-{i}", i + 1
    return out


def assign(mon: Any, posts: list[dict]) -> dict[str, str]:
    """alias key -> advertiser id. Known keys keep their advertiser; a new key joins the first similar advertiser
    (by any of its keys) or starts a new one. Saved."""
    with _lock:
        data = _load(mon)
        adv = data["beruvchilar"]
        key_to = {k: bid for bid, b in adv.items() for k in b.get("kalitlar", [])}
        counts = Counter(canon(n) for p in posts for n, src in p["nomlar"] if src != "teg")
        counts.update(canon(n) for p in posts for n, src in p["nomlar"] if src == "teg")
        changed = False
        for k, _c in sorted(counts.items(), key=lambda x: (-x[1], len(x[0]), x[0])):
            if not k or k in key_to:
                continue
            bid = next((b for kk, b in key_to.items() if similar(k, kk)
                        and k not in (adv[b].get("ajratilgan") or [])), None)
            if bid is None:
                bid = _new_id(k, set(adv))
                adv[bid] = {"id": bid, "kalitlar": [], "yaratildi": _now()}
            adv[bid]["kalitlar"].append(k)
            key_to[k] = bid
            changed = True
        if changed:
            _save(mon, data)
        return key_to


def _audit(mon: Any, action: str, who: str, ip: str | None, before: Any, after: Any) -> None:
    with open(Path(mon.dir) / "audit.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"vaqt": _now(), "kim": who, "ip": ip, "amal": action, "manba": "tarmoq",
                            "oldin": before, "keyin": after}, ensure_ascii=False) + "\n")


def merge(mon: Any, source: str, into: str, who: str = "admin", ip: str | None = None) -> dict:
    """The inspector: advertiser `source` is the same as `into` (all its aliases move). Audited."""
    with _lock:
        data = _load(mon)
        adv = data["beruvchilar"]
        if source not in adv or into not in adv or source == into:
            raise ValueError("reklama beruvchi topilmadi")
        moved = adv.pop(source)
        adv[into]["kalitlar"] += [k for k in moved["kalitlar"] if k not in adv[into]["kalitlar"]]
        adv[into]["qolda"] = True
        _save(mon, data)
        _audit(mon, "beruvchi_birlashtirildi", who, ip, {"manba": source, "kalitlar": moved["kalitlar"]},
               {"ichiga": into})
        return adv[into]


def split(mon: Any, bid: str, keys: list[str], who: str = "admin", ip: str | None = None) -> dict:
    """The inspector: these aliases are another advertiser (a new one). They are never merged back by themselves.
    Audited."""
    with _lock:
        data = _load(mon)
        adv = data["beruvchilar"]
        b = adv.get(bid)
        keys = [canon(k) for k in keys]
        if b is None or not keys or any(k not in b["kalitlar"] for k in keys) or len(keys) >= len(b["kalitlar"]):
            raise ValueError("ajratiladigan aliaslar shu reklama beruvchida bo'lishi va hammasi bo'lmasligi kerak")
        b["kalitlar"] = [k for k in b["kalitlar"] if k not in keys]
        nid = _new_id(keys[0], set(adv))
        adv[nid] = {"id": nid, "kalitlar": keys, "yaratildi": _now(), "qolda": True,
                    "ajratilgan": list(b["kalitlar"])}
        b["ajratilgan"] = sorted(set((b.get("ajratilgan") or []) + keys))
        b["qolda"] = True
        _save(mon, data)
        _audit(mon, "beruvchi_ajratildi", who, ip, {"beruvchi": bid, "kalitlar": keys}, {"yangi": nid})
        return adv[nid]


def reject(mon: Any, bid: str, not_advertiser: bool = True, who: str = "admin", ip: str | None = None) -> dict:
    """The inspector: "Bu reklama beruvchi emas" (a common word, an interface name...): its names are dropped from
    every post; not_advertiser=False restores it. Audited."""
    with _lock:
        data = _load(mon)
        b = data["beruvchilar"].get(bid)
        if b is None:
            raise ValueError("reklama beruvchi topilmadi")
        before = bool(b.get("emas"))
        if not_advertiser:
            b["emas"] = {"kim": who, "vaqt": _now()}
        else:
            b.pop("emas", None)
        _save(mon, data)
        if before != not_advertiser:
            _audit(mon, "beruvchi_emas" if not_advertiser else "beruvchi_tiklandi", who, ip,
                   {"beruvchi": bid, "emas": before}, {"beruvchi": bid, "emas": not_advertiser, "kalitlar": b["kalitlar"]})
        return b


# ---------------------------------------------------------------------------------------------------------------
# the network
# ---------------------------------------------------------------------------------------------------------------

def _relation(name_keys: set[str], post: dict, source_names: list[str], source_type: str | None) -> str:
    from .post_turi import HIDDEN_AD_FORMS

    own = {canon(n) for n in source_names if n}
    if any(similar(k, o) for k in name_keys for o in own) or post.get("reklama_shakli") == "oz_mahsuloti":
        return "o'z akkaunti"
    if post.get("reklama_shakli") in HIDDEN_AD_FORMS:
        return "homiylik"
    return "noaniq"


def build(mon: Any) -> dict:
    """-> {"beruvchilar": [table rows], "manbalar": [...], "boglanishlar": [edges], "postlar": [posts]}."""
    store = _load(mon)["beruvchilar"]
    rejected = {k for b in store.values() if b.get("emas") for k in b.get("kalitlar", [])}
    posts = collect(mon, rejected)
    key_to = assign(mon, posts)
    reg = getattr(mon, "registry", None)
    rows: dict[str, dict] = {}
    edges: dict[tuple, dict] = {}
    src_info: dict[str, dict] = {}
    for p in posts:
        bids = []
        for n, src in p["nomlar"]:
            bid = key_to.get(canon(n))
            if not bid or store.get(bid, {}).get("emas"):
                continue
            b = rows.setdefault(bid, {"id": bid, "aliaslar": Counter(), "manbalar": set(), "postlar": [],
                                      "kalitlar": set()})
            b["aliaslar"][n] += 1
            b["kalitlar"].add(canon(n))
            if bid not in bids:
                bids.append(bid)
        sid = f"{p['platforma']}/{p['kanal']}"
        for bid in bids:
            b = rows[bid]
            b["postlar"].append(p)
            b["manbalar"].add(sid)
            st = reg.source_type(p["platforma"], p["kanal"]) if reg is not None else None
            info = src_info.setdefault(sid, {"id": sid, "platforma": p["platforma"], "kanal": p["kanal"], "turi": st})
            e = edges.setdefault((bid, sid), {"beruvchi": bid, "manba": sid, "postlar": 0, "belgisiz": 0,
                                              "ochiq_qizil": 0, "ochiq_sariq": 0, "binafsha": 0, "tasdiqlangan": 0,
                                              "qamrov": 0, "oxirgi": "", "munosabatlar": Counter(), "havolalar": []})
            e["postlar"] += 1
            e["belgisiz"] += p.get("belgi_bor") is False
            if p.get("holat") in ("qizil", "sariq"):
                e[f"ochiq_{p['holat']}"] += 1
            elif p.get("holat") in ("binafsha", "tasdiqlangan"):
                e[p["holat"]] += 1
            e["qamrov"] += int(p.get("qamrov") or 0)
            e["oxirgi"] = max(e["oxirgi"], str(p.get("sana") or ""))
            e["munosabatlar"][_relation(rows[bid]["kalitlar"], p, [p["kanal"], (mon.meta.get(
                ("ig:" if p["platforma"] == "instagram" else "") + p["kanal"]) or {}).get("nomi")], info["turi"])] += 1
            e["havolalar"].append(p["havola"])
    out_edges = []
    for e in edges.values():
        rel = e.pop("munosabatlar")
        e["munosabat"] = "o'z akkaunti" if rel.get("o'z akkaunti") else ("homiylik" if rel.get("homiylik") else "noaniq")
        e["holat"] = ("qizil" if e["ochiq_qizil"] else "sariq" if e["ochiq_sariq"] else
                      "binafsha" if e["binafsha"] else "kulrang")
        e["oxirgi"] = e["oxirgi"] or None
        out_edges.append(e)
    table = []
    for bid, b in rows.items():
        es = [e for e in out_edges if e["beruvchi"] == bid]
        known = [p for p in b["postlar"] if p.get("belgi_bor") is not None]
        table.append({
            "id": bid, "nomi": display(dict(b["aliaslar"])),
            "aliaslar": [{"nom": n, "soni": c} for n, c in b["aliaslar"].most_common()],
            "blogerlar": len({e["manba"] for e in es if e["munosabat"] != "o'z akkaunti"}),
            "manbalar": len(b["manbalar"]), "postlar": len(b["postlar"]),
            "belgisiz_foiz": round(100 * sum(p.get("belgi_bor") is False for p in known) / len(known)) if known else None,
            "ochiq_qizil": sum(e["ochiq_qizil"] for e in es), "ochiq_sariq": sum(e["ochiq_sariq"] for e in es),
            "binafsha": sum(e["binafsha"] for e in es), "tasdiqlangan": sum(e["tasdiqlangan"] for e in es),
            "qamrov": sum(int(p.get("qamrov") or 0) for p in b["postlar"]),  # its posts, each once
            "oxirgi": max((e["oxirgi"] or "" for e in es), default="") or None})
    table.sort(key=lambda r: (-(r["ochiq_qizil"] + r["ochiq_sariq"] + r["binafsha"]), -r["qamrov"], -r["postlar"],
                              r["nomi"].lower()))
    # source nodes: name, followers, reach (its linked posts, each once), the heaviest open state
    by_src: dict[str, dict] = {}
    for b in rows.values():
        for p in b["postlar"]:
            by_src.setdefault(f"{p['platforma']}/{p['kanal']}", {})[p["havola"]] = p
    worst = {"qizil": 0, "sariq": 1, "binafsha": 2, "kulrang": 3}
    for sid, info in src_info.items():
        meta = mon.meta.get(("ig:" if info["platforma"] == "instagram" else "") + info["kanal"]) or {}
        ps = list(by_src.get(sid, {}).values())
        states = [e["holat"] for e in out_edges if e["manba"] == sid]
        info.update({"nomi": meta.get("nomi") or info["kanal"], "obunachilar": meta.get("auditoriya"),
                     "postlar": len(ps), "qamrov": sum(int(p.get("qamrov") or 0) for p in ps),
                     "holat": min(states, key=lambda x: worst[x]) if states else "kulrang"})
    sources = sorted(src_info.values(), key=lambda s: s["id"])
    # the network's totals: every post once, even when it is linked to several advertisers
    linked = {(p["platforma"], p["kanal"], p["havola"]): p for b in rows.values() for p in b["postlar"]}
    lp = list(linked.values())
    totals = {"beruvchilar": len(table), "manbalar": len(sources), "postlar": len(lp),
              "belgisiz": sum(p.get("belgi_bor") is False for p in lp),
              "ochiq_qizil": sum(p.get("holat") == "qizil" for p in lp),
              "ochiq_sariq": sum(p.get("holat") == "sariq" for p in lp),
              "binafsha": sum(p.get("holat") == "binafsha" for p in lp),
              "tasdiqlangan": sum(p.get("holat") == "tasdiqlangan" for p in lp),
              "qamrov": sum(int(p.get("qamrov") or 0) for p in lp)}
    rejected_rows = [{"id": bid, "kalitlar": b.get("kalitlar", []), **{k: b["emas"].get(k) for k in ("kim", "vaqt")}}
                     for bid, b in store.items() if b.get("emas")]
    return {"beruvchilar": table, "manbalar": sources, "boglanishlar": out_edges, "jami": totals,
            "rad_etilganlar": rejected_rows,
            "postlar": [{**p, "beruvchilar": sorted({key_to[canon(n)] for n, _s in p["nomlar"] if canon(n) in key_to})}
                        for p in posts]}


LEVEL_RANK = {"QIZIL": 0, "SARIQ": 1, "YASHIL": 2}
CARD_STATE = {"qizil": "qizil", "sariq": "sariq", "binafsha": "ehtimol"}
NO_EVIDENCE_PREFIX = "Tijoriy manfaat dalili yo'q"


def _unmarked_pct(posts: list[dict]) -> int | None:
    """Unmarked share over the posts whose marker is known (None: not known for any: "0%" would be a guess)."""
    known = [p for p in posts if p.get("belgi_bor") is not None]
    return round(100 * sum(p.get("belgi_bor") is False for p in known) / len(known)) if known else None


def _load_report(mon: Any, rid: str | None) -> dict | None:
    if not rid:
        return None
    try:
        return mon.svc.load(rid)
    except Exception:  # noqa: BLE001 - a removed report
        return None


def _post_card(mon: Any, p: dict) -> dict:
    """A post for the advertiser page grid: cover, state mark, the most important finding (with its article) or why
    no case was opened, whether the inspector can open one by hand."""
    rep = _load_report(mon, p.get("hisobot"))
    kind = (rep or {}).get("kirish_turi")
    has_file = bool(((rep or {}).get("dalil") or {}).get("fayl"))
    cover = (f"/api/reports/{p['hisobot']}/kadr/0" if kind == "video" else
             f"/api/reports/{p['hisobot']}/rasm" if rep and has_file else None)
    level = (rep or {}).get("daraja") or p.get("daraja")
    tops = sorted((f for f in (rep or {}).get("topilmalar") or [] if f.get("daraja") in ("QIZIL", "SARIQ")),
                  key=lambda f: (LEVEL_RANK.get(f["daraja"], 3), f.get("qoida_id") or ""))
    finding = None
    if tops:
        f = tops[0]
        finding = {"nomi": f.get("nomi"), "daraja": f["daraja"], "moddalar": f.get("moddalar") or [],
                   "qoida_id": f.get("qoida_id")}
    reason = None
    if not p.get("bildirishnoma"):
        unmarked = p.get("belgi_bor") is False
        if not rep:
            reason = "Tahlil qilinmagan (faqat post tasnifi)"
        elif str(p.get("sabab") or "").startswith(NO_EVIDENCE_PREFIX) or (p.get("turi") == "noaniq" and not tops):
            reason = ("Belgisiz, lekin tijoriy dalil topilmadi — ish ochilmagan" if unmarked
                      else "Tijoriy dalil topilmadi — ish ochilmagan")
        elif tops:
            reason = "Topilma bor, lekin post «noaniq» deb tasniflangan — ish ochilmagan"
        else:
            reason = "Qoidabuzarlik topilmadi"
    state = CARD_STATE.get(p.get("holat") or "") or ("tasdiqlangan" if p.get("holat") == "tasdiqlangan" else
                                                      "oddiy" if rep else "tekshirilmagan")
    return {**{k: p.get(k) for k in ("platforma", "kanal", "havola", "sana", "qamrov", "belgi_bor", "bildirishnoma",
                                     "hisobot", "turi", "post_id")},
            "muqova": cover, "video": kind == "video", "holat": state, "daraja": level, "topilma": finding,
            "sabab": reason, "ish_ochish": bool(rep and not p.get("bildirishnoma")),
            "ochish": f"/kuzatuv/{p['bildirishnoma']}" if p.get("bildirishnoma") else (
                f"/natija/{p['hisobot']}" if p.get("hisobot") else None)}


def _summary(row: dict, edges: list[dict], posts: list[dict], cards: list[dict]) -> tuple[str, str | None]:
    """One line about the advertiser and its heaviest open state (qizil / sariq / binafsha / None)."""
    bloggers = [e for e in edges if e["munosabat"] != "o'z akkaunti"]
    own = [e for e in edges if e["munosabat"] == "o'z akkaunti"]
    n = len(posts)
    known = [p for p in posts if p.get("belgi_bor") is not None]
    unmarked = sum(p.get("belgi_bor") is False for p in known)
    q, s_, e = row["ochiq_qizil"], row["ochiq_sariq"], row["binafsha"]
    risk = "qizil" if q else "sariq" if s_ else "binafsha" if e else None
    head = []
    if bloggers:
        head.append(f"{len(bloggers)} bloger orqali {n} ta post" if len(bloggers) == 1 and not own
                    else f"{len(bloggers)} bloger, {n} post")
    if own:
        head.append(f"o'z akkaunti{'da' if not bloggers else ''} @{own[0]['manba'].split('/', 1)[1]}"
                    + ("" if bloggers else f": {n} ta post"))
    if known:
        if unmarked == len(known) and len(known) > 1:
            head.append("hammasi belgisiz")
        elif unmarked == len(known):
            head.append("belgisiz")
        elif unmarked:
            head.append(f"{round(100 * unmarked / len(known))}% belgisiz")
        else:
            head.append("hammasi belgili")
    text = ", ".join(head) if head else f"{n} ta post"
    opened = [f"{x} ta ochiq {name}" for x, name in ((q, "QIZIL"), (s_, "SARIQ"), (e, "yashirin reklama ehtimoli"))
              if x]
    if opened:
        text += ", " + ", ".join(opened)
    else:
        reasons = [c.get("sabab") or "" for c in cards if c.get("sabab")]
        why = ("tijoriy dalil yetarli emas" if any("tijoriy dalil" in r for r in reasons) else
               "topilmalar bor, lekin postlar «noaniq» deb tasniflangan" if any("noaniq" in r for r in reasons) else
               "qoidabuzarlik topilmadi" if any("topilmadi" in r for r in reasons) else
               "postlar tahlil qilinmagan" if reasons else "ishlar yopilgan")
        text += f". Ochiq ish yo'q: {why}"
    if row.get("tasdiqlangan"):
        text += f"; {row['tasdiqlangan']} ta tasdiqlangan"
    return text[0].upper() + text[1:] + ("" if text.endswith(".") else "."), risk


def _own_account(mon: Any, row: dict, edges: list[dict]) -> dict | None:
    """The brand's own account: a linked source with the "o'z akkaunti" relation, or an alias that looks like a
    handle (modaily_cis, alifshop.uz) -> {username, platforma, kuzatuvda, manba_id}."""
    reg = getattr(mon, "registry", None)
    for e in edges:
        if e["munosabat"] == "o'z akkaunti":
            pl, user = e["manba"].split("/", 1)
            return {"platforma": pl, "username": user, "kuzatuvda": True,
                    "manba_id": f"{'ig' if pl == 'instagram' else 'tg'}-{user}"}
    for a in row["aliaslar"]:
        h = a["nom"].strip().lstrip("@")
        if re.fullmatch(r"[A-Za-z0-9_.]{3,30}", h) and ("_" in h or "." in h):
            pl = "instagram"
            known = False
            if reg is not None:
                try:
                    known = any(x.get("username") == h for x in reg.active(pl))
                except Exception:  # noqa: BLE001
                    known = False
            return {"platforma": pl, "username": h, "kuzatuvda": known, "manba_id": f"ig-{h}"}
    return None


def _weeks(posts: list[dict]) -> list[dict]:
    rows: dict[str, dict] = {}
    for p in posts:
        try:
            d = dt.datetime.fromisoformat(str(p.get("sana") or "").replace("Z", "+00:00").replace("+0000", "+00:00"))
        except ValueError:
            continue
        y, w, _ = d.isocalendar()
        k = f"{y}-W{w:02d}"
        r = rows.setdefault(k, {"hafta": k, "boshlanish": (d - dt.timedelta(days=d.weekday())).date().isoformat(),
                                "postlar": 0, "ochiq": 0})
        r["postlar"] += 1
        r["ochiq"] += p.get("holat") in ("qizil", "sariq", "binafsha")
    return [rows[k] for k in sorted(rows)]


def profile(mon: Any, bid: str, net: dict | None = None) -> dict | None:
    """One advertiser's page: category, a one-line summary and its risk, posts with covers and their most important
    finding (or why no case was opened), the linked sources (avatar, followers, relation), repeated creatives
    (KREATIV data, >= 2 placements), a weekly timeline, the brand's own account if found."""
    net = net or build(mon)
    row = next((r for r in net["beruvchilar"] if r["id"] == bid), None)
    if row is None:
        return None
    edges = sorted((e for e in net["boglanishlar"] if e["beruvchi"] == bid), key=lambda e: (-e["postlar"], e["manba"]))
    posts = sorted((p for p in net["postlar"] if bid in p["beruvchilar"]), key=lambda p: str(p.get("sana") or ""),
                   reverse=True)
    sources = {s_["id"]: s_ for s_ in net["manbalar"]}
    data = Path(mon.svc.data_dir)
    for e in edges:  # the source's face: avatar, name, followers, unmarked share
        info = sources.get(e["manba"]) or {}
        pl, user = e["manba"].split("/", 1)
        sid = f"{'ig' if pl == 'instagram' else 'tg'}-{user}"
        e.update({"manba_id": sid, "platforma": pl, "username": user, "nomi": info.get("nomi") or user,
                  "obunachilar": info.get("obunachilar"),
                  "avatar": f"/api/monitoring/sources/{sid}/avatar"
                  if (Path(mon.dir) / "profillar" / f"{sid}.jpg").exists() else None,
                  "belgisiz_foiz": _unmarked_pct([p for p in posts if f"{p['platforma']}/{p['kanal']}" == e["manba"]])})
    cards = [_post_card(mon, p) for p in posts]
    cats = Counter()
    durations: dict[str, float] = {}
    for c in cards:
        rep = _load_report(mon, c.get("hisobot"))
        if rep and rep.get("kategoriya") and rep.get("kategoriya") not in ("boshqa", "nomalum"):
            cats[rep["kategoriya"]] += 1
        if rep and rep.get("video"):
            durations[rep["id"]] = (rep.get("video") or {}).get("davomiylik_s")
    names = {c.id: c.title for c in getattr(mon.svc.engine, "categories", [])}
    category = None
    if cats:
        cid = cats.most_common(1)[0][0]
        category = {"id": cid, "nomi": names.get(cid, cid)}
    summary, risk = _summary(row, edges, posts, cards)
    creatives, total_creatives = [], 0
    try:
        from .kreativ import KreativStore

        store = KreativStore(data)
        mine = {p.get("hisobot") for p in posts if p.get("hisobot")}
        for cid, c in store.creatives().items():
            if not mine & set(c.get("hisobotlar") or []):
                continue
            total_creatives += 1
            v = store.view(cid)
            if not v or v["soni"] < 2:
                continue
            first = v["joylashuvlar"][0]["hisobot"]
            rep = _load_report(mon, first)
            creatives.append({**{k: v[k] for k in ("id", "soni", "manbalar", "birinchi", "oxirgi", "jami_qamrov")},
                              "muqova": f"/api/reports/{first}/kadr/0" if (rep or {}).get("kirish_turi") == "video"
                              else f"/api/reports/{first}/rasm",
                              "davomiylik_s": ((rep or {}).get("video") or {}).get("davomiylik_s"),
                              "blogerlar": sorted({p.get("kanal") for p in v["joylashuvlar"] if p.get("kanal")})})
    except Exception:  # noqa: BLE001 - no creative data (KREATIV off)
        pass
    dates = sorted(str(p["sana"]) for p in posts if p.get("sana"))
    return {**row, "kategoriya": category, "xulosa": summary, "xavf": risk, "boglanishlar": edges,
            "postlar_royxati": cards, "kreativlar": creatives, "kreativlar_jami": total_creatives,
            "haftalar": _weeks(posts), "birinchi": dates[0] if dates else None, "oxirgi": dates[-1] if dates else None,
            "oz_akkaunt": _own_account(mon, row, edges)}


def open_case(mon: Any, rid: str, who: str = "admin", ip: str | None = None, reason: str | None = None) -> dict:
    """The inspector opens a case by hand for an analysed post without one (e.g. unmarked, no commercial evidence).
    QIZIL/SARIQ findings -> an ordinary alert; otherwise a likely hidden ad (the payment fact to establish).
    The report is not changed. Audited."""
    rep = mon.svc.load(rid)
    for a in mon._alerts_raw():
        if a.get("hisobot_id") == rid and a.get("holat") in ("yangi", "korilmoqda"):
            raise ValueError("Bu post bo'yicha ochiq ish bor")
    post = next((p for p in collect(mon) if p.get("hisobot") == rid), None)
    d = rep.get("dalil") or {}
    tasnif = dict(d.get("post_tasnifi") or {})
    severe = rep.get("daraja") in ("QIZIL", "SARIQ")
    tasnif["turi"] = "reklama" if severe else LIKELY
    tasnif["inspektor_turi"] = tasnif["turi"]
    p = post or {}
    item = {"kanal": p.get("kanal") or rep.get("kanal"), "platforma": p.get("platforma") or d.get("platforma") or "telegram",
            "id": p.get("post_id") or p.get("havola") or d.get("havola") or rid, "sana": p.get("sana") or d.get("post_sanasi"),
            "havola": p.get("havola") or d.get("havola"), "korishlar": p.get("qamrov"), "_tasnif": tasnif}
    aid = mon._alert(item, rep, ["Inspektor qo'lda ochdi"])
    a = mon._load(f"alerts/{aid}.json", {})
    note = {"kim": who, "vaqt": _now(), "sabab": (reason or "").strip() or None}
    a["qolda_ochildi"] = note
    a["izoh"] = "Inspektor qo'lda ochdi" + (f": {note['sabab']}" if note["sabab"] else "")
    mon._save(f"alerts/{aid}.json", a)
    mon._audit_alert("ish_qolda_ochildi", aid, who, ip, None, {"hisobot": rid, "toifa": a.get("toifa"),
                                                                "sabab": note["sabab"], "manba": "reklama beruvchi sahifasi"})
    return {"id": aid, "toifa": a.get("toifa"), "holat": a["holat"]}


def source_brands(mon: Any, platform: str, user: str, net: dict | None = None) -> list[dict]:
    """The source profile's "Brendlar" tab from the network: [{brend, postlar, oxirgi, belgi, beruvchi}]."""
    net = net or build(mon)
    names = {r["id"]: r["nomi"] for r in net["beruvchilar"]}
    sid = f"{platform}/{user}"
    out = []
    for e in net["boglanishlar"]:
        if e["manba"] != sid or e["munosabat"] == "o'z akkaunti":
            continue
        ps = [p for p in net["postlar"] if e["beruvchi"] in p["beruvchilar"] and f"{p['platforma']}/{p['kanal']}" == sid]
        out.append({"brend": names.get(e["beruvchi"], e["beruvchi"]), "beruvchi": e["beruvchi"], "postlar": e["postlar"],
                    "oxirgi": e["oxirgi"],
                    "belgi": {"bor": sum(p.get("belgi_bor") is True for p in ps),
                              "yoq": sum(p.get("belgi_bor") is False for p in ps),
                              "nomalum": sum(p.get("belgi_bor") is None for p in ps)}})
    out.sort(key=lambda b: (-b["postlar"], -(len(b["oxirgi"] or "")), b["brend"].lower()))
    return out


def recurring_posts(mon: Any, platform: str | None, user: str | None, brand: str | None,
                    exclude: set[str]) -> list[dict]:
    """Native signal "f": the source's other posts of the same advertiser (the network's alias grouping, so "MODAILY"
    in one post and "modaily_cis" in another count together). -> [{havola}]."""
    if not brand or not user:
        return []
    net = build(mon)
    k = canon(brand)
    bids = {r["id"] for r in net["beruvchilar"] if any(similar(k, canon(a["nom"])) for a in r["aliaslar"])}
    return [{"havola": p["havola"]} for p in net["postlar"]
            if p["kanal"] == user and (platform is None or p["platforma"] == platform)
            and set(p["beruvchilar"]) & bids and p["havola"] not in exclude and p.get("hisobot") not in exclude]
