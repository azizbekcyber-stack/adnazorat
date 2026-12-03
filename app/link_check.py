"""Link check (the "Havola" tab): one link, its type detected automatically; a page or channel -> its last N posts.

    t.me/<kanal>/<id>                              -> tg_post: one post (the existing /api/analyze/url path)
    t.me/<kanal>, @kanal                           -> tg_kanal: the last N posts (public web preview / Telethon)
    instagram.com/<username>[/]                    -> ig_akkaunt: the last N media (Business Discovery, media.limit(N))
    instagram.com/[<username>/](reel|p|tv)/<code>  -> ig_post: one post, found by shortcode among the account's last
                                                      100 media (the username is needed: Business Discovery has no
                                                      lookup by shortcode)

Every post goes the monitor's way (app/monitoring.Monitor._classify / _analyze): classification -> analysis of
reklama / noaniq posts. The source is NOT added to the monitor and nothing goes to the alert queue: the results are
one "Tekshiruv" record (data/.../tekshiruvlar/<id>.json) shown in the history. Two posts at a time; a post already
checked (same platform/channel/id) is taken from the cache, not analysed again. One failing post does not stop the
batch: it is marked "xato" with its reason.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

CACHE_VERSION = "v2"  # v2: the advertiser = the account owner is never a hidden ad
N_CHOICES = (5, 10, 20, 30)
N_DEFAULT, N_MAX = 10, 30
IG_SEARCH_LIMIT = 100  # a single Instagram post is looked up among the account's last 100 media
WORKERS = 2

IG_RESERVED = {"p", "reel", "reels", "tv", "stories", "explore", "accounts", "direct", "about", "developer"}
TG_POST_RE = re.compile(r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/(?:s/)?([A-Za-z0-9_]{4,64})/(\d+)/?(?:\?.*)?$", re.I)
TG_CHANNEL_RE = re.compile(r"^(?:(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/(?:s/)?|@)([A-Za-z0-9_]{4,64})/?(?:\?.*)?$", re.I)
IG_POST_RE = re.compile(r"^(?:https?://)?(?:www\.)?instagram\.com/(?:([A-Za-z0-9._]{1,30})/)?(reel|reels|p|tv)/"
                        r"([A-Za-z0-9_-]{5,})/?(?:\?.*)?$", re.I)
IG_ACCOUNT_RE = re.compile(r"^(?:https?://)?(?:www\.)?instagram\.com/([A-Za-z0-9._]{1,30})/?(?:\?.*)?$", re.I)

IG_PRIVATE = ("Bu akkaunt Business yoki Creator emas: Instagram API orqali uning postlarini olib bo'lmaydi. "
              "Videoni yuklab olib, Tekshirish → Video bo'limida tekshiring.")
IG_POST_NOT_FOUND = ("Post akkauntning oxirgi {n} ta media'si ichida topilmadi (eski post yoki boshqa akkaunt). "
                     "Videoni yuklab olib, Tekshirish → Video bo'limida tekshiring.")


class LinkError(ValueError):
    """A link that cannot be checked; the message is for the inspector (Uzbek)."""


def detect(raw: str) -> dict:
    """-> {"tur": tg_post | tg_kanal | ig_akkaunt | ig_post, "platforma", "kanal" | "username", "post_id" |
    "shortcode"}. LinkError for anything else."""
    s = (raw or "").strip()
    if not s:
        raise LinkError("Havola bo'sh")
    m = TG_POST_RE.match(s)
    if m:
        return {"tur": "tg_post", "platforma": "telegram", "kanal": m.group(1), "post_id": int(m.group(2))}
    m = IG_POST_RE.match(s)
    if m:
        user = m.group(1)
        if user and user.lower() in IG_RESERVED:
            user = None
        return {"tur": "ig_post", "platforma": "instagram", "username": user.lower() if user else None,
                "shortcode": m.group(3)}
    m = IG_ACCOUNT_RE.match(s)
    if m and m.group(1).lower() not in IG_RESERVED:
        return {"tur": "ig_akkaunt", "platforma": "instagram", "username": m.group(1).lower()}
    m = TG_CHANNEL_RE.match(s)
    if m:
        return {"tur": "tg_kanal", "platforma": "telegram", "kanal": m.group(1)}
    raise LinkError("Havola tanilmadi. Misollar: https://t.me/kanal/12345, https://t.me/kanal (yoki @kanal), "
                    "https://www.instagram.com/akkaunt/, https://www.instagram.com/reel/KOD/")


def clamp_n(n: Any) -> int:
    """The number of posts for a page or channel: 1..N_MAX (default N_DEFAULT)."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return N_DEFAULT
    return max(1, min(N_MAX, n))


def _ig_error(e: Exception) -> LinkError:
    text = str(e)
    if "(kod 110)" in text or "Invalid user" in text or "kod 100)" in text:
        return LinkError(IG_PRIVATE)
    return LinkError(f"Instagram postlari olinmadi: {text[:200]}")


class LinkChecker:
    """Runs link checks in the background (the service's job store) and keeps the finished "Tekshiruv" records."""

    def __init__(self, svc: Any, folder: Path, ig_source_factory: Callable[[int], Any] | None = None,
                 tg_source_factory: Callable[[int], Any] | None = None):
        self.svc = svc
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ig_source_factory = ig_source_factory or self._ig_source
        self.tg_source_factory = tg_source_factory or self._tg_source
        self.lock = threading.Lock()
        self.cache_path = self.dir / "postlar_kesh.json"

    # -- sources --
    @staticmethod
    def _ig_source(limit: int):
        import os

        from .monitoring import InstagramSource, SourceError

        try:
            return InstagramSource(os.environ.get("IG_USER_ID", "").strip(), os.environ.get("IG_ACCESS_TOKEN", "").strip(),
                                   limit=limit)
        except SourceError as e:
            raise LinkError(f"Instagram API sozlanmagan ({e}): videoni Tekshirish → Video bo'limida tekshiring") from None

    @staticmethod
    def _tg_source(limit: int):
        from .monitoring import WebSource

        return WebSource(limit=limit)

    # -- estimate --
    def estimate(self, platforma: str, n: int) -> dict:
        """Before starting: time and cost from the stored reports (mean per post), two posts at a time."""
        times, costs = [], []
        reports_dir = Path(self.svc.data_dir) / "reports"
        files = sorted(reports_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:200] \
            if reports_dir.exists() else []
        for p in files:
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            v = r.get("video") or {}
            ms = (v.get("bosqichlar_ms") or {}).get("jami_ms") or r.get("vaqt_ms")
            if ms:
                times.append(float(ms) / 1000)
            costs.append(float((r.get("llm") or {}).get("narx_usd") or 0.0))
        per_post_s = (sum(times) / len(times) if times else 40.0) + (15.0 if platforma == "instagram" else 5.0)
        per_post_usd = (sum(costs) / len(costs) if costs else 0.002) + 0.0002  # + the classification call
        n = clamp_n(n)
        return {"n": n, "vaqt_s": round(per_post_s * n / WORKERS), "narx_usd": round(per_post_usd * n, 3),
                "asos": f"oxirgi {len(times)} ta tahlil o'rtachasi" if times else "taxminiy qiymat (tahlil tarixi yo'q)"}

    # -- the batch --
    def start(self, raw: str, n: Any = N_DEFAULT, akkaunt: str | None = None, turi: str | None = None) -> dict:
        """-> the job (also the future record's id). LinkError for a bad link or a single Telegram post (that one
        goes the existing /api/analyze/url way)."""
        link = detect(raw)
        if link["tur"] == "tg_post":
            raise LinkError("Bitta Telegram post: odatdagi havola tekshiruvi ishlatiladi (/api/analyze/url)")
        if link["tur"] == "ig_post" and not link.get("username"):
            user = (akkaunt or "").strip().lstrip("@").lower()
            if not re.fullmatch(r"[a-z0-9._]{1,30}", user):
                raise LinkError("Bu havolada akkaunt nomi yo'q: \"Akkaunt nomi\" maydonini to'ldiring")
            link["username"] = user
        if turi is not None and turi not in ("brend", "bloger", "ommaviy_kanal"):
            raise LinkError("Akkaunt turi: brend yoki bloger")
        n = 1 if link["tur"] == "ig_post" else clamp_n(n)
        job = {"id": uuid.uuid4().hex[:12], "tur": "havola", "holat": "kutilmoqda", "bosqich": "postlar olinmoqda…",
               "havola": raw.strip(), "manba": link, "n": n, "manba_turi": turi, "boshlangan": _now(), "tugagan": None,
               "jarayon": {"jami": 0, "tayyor": 0}, "xato": None}
        self.svc.jobs[job["id"]] = job
        threading.Thread(target=self._run, args=(job,), name=f"havola-{job['id']}", daemon=True).start()
        return job

    def _fetch(self, job: dict) -> tuple[list[dict], Any]:
        link = job["manba"]
        if link["platforma"] == "instagram":
            limit = IG_SEARCH_LIMIT if link["tur"] == "ig_post" else job["n"]
            src = self.ig_source_factory(limit)
            try:
                posts = src.fetch(link["username"])
            except Exception as e:  # noqa: BLE001 - not Business/Creator, token, network
                raise _ig_error(e) from None
            if link["tur"] == "ig_post":
                code = link["shortcode"]
                posts = [p for p in posts if f"/{code}" in (p.get("havola") or "")]
                if not posts:
                    raise LinkError(IG_POST_NOT_FOUND.format(n=IG_SEARCH_LIMIT))
            return posts[-job["n"]:], src
        src = self.tg_source_factory(job["n"])
        try:
            posts = src.fetch(link["kanal"], 0)
        except Exception as e:  # noqa: BLE001
            raise LinkError(f"Telegram kanali o'qilmadi ({str(e)[:150]}): kanal ochiqligini tekshiring") from None
        if not posts:
            raise LinkError("Kanalda post topilmadi (kanal yopiq, mavjud emas yoki internet yo'q)")
        return posts[-job["n"]:], src

    def _run(self, job: dict) -> None:
        from .monitoring import Feed, Monitor

        job["holat"] = "ishlamoqda"
        t0 = time.perf_counter()
        try:
            posts, src = self._fetch(job)
        except LinkError as e:
            job.update({"holat": "xato", "xato": str(e), "tugagan": _now()})
            return
        except Exception as e:  # noqa: BLE001
            job.update({"holat": "xato", "xato": f"Postlar olinmadi: {e}", "tugagan": _now()})
            return
        link = job["manba"]
        name = link.get("kanal") or link.get("username")
        posts = sorted(posts, key=lambda p: (str(p.get("sana") or ""), str(p["id"])), reverse=True)  # newest first
        job["jarayon"] = {"jami": len(posts), "tayyor": 0}
        job["postlar"] = [{"post_id": str(p["id"]), "havola": p.get("havola"), "sana": p.get("sana"),
                           "holat": "navbatda"} for p in posts]
        # the monitor's way, in a folder of its own: no registry, no alerts, no seen.json of the real monitor
        feed = Feed(link["platforma"], src, [name])
        mon = Monitor(self.svc, self.dir / "_kuzatuvchi", feeds=[feed])
        kind = job.get("manba_turi") or self._source_kind(link["platforma"], name)  # the form, else the registry
        job["manba_turi_amalda"] = kind
        mon._source_type = lambda post: kind  # brend / bloger / ommaviy_kanal from the registry, else bloger
        cache = self._load_cache()
        stage: dict[int, str] = {}

        def progress(i: int, text: str) -> None:
            stage[i] = text
            done = job["jarayon"]["tayyor"]
            job["bosqich"] = f"{min(done + 1, len(posts))}/{len(posts)}: {text}"

        def one(i: int, post: dict) -> None:
            row = job["postlar"][i]
            key = f"{link['platforma']}/{name}/{post['id']}/{kind}/{CACHE_VERSION}"  # a new type or rule: new run
            try:
                hit = cache.get(key)
                if hit and (hit.get("hisobot") is None or self._report_exists(hit["hisobot"])):
                    row.update({**hit, "holat": "tayyor", "keshdan": True})
                    return
                post.setdefault("platforma", link["platforma"])
                post["_feed"] = feed
                row["holat"] = "ishlamoqda"
                progress(i, "video yuklanmoqda…" if post.get("video_bor") else "post yuklanmoqda…")
                src.load_media(post)
                progress(i, "tasniflanmoqda…")
                tasnif, _kirish = mon._classify(post)
                res = {"tur": tasnif["turi"], "sabab": tasnif.get("sabab"), "reklama_shakli": tasnif.get("reklama_shakli"),
                       "hisobot": None, "daraja": None, "sarlavha": None,
                       "material_turi": post.get("material_turi"), "matn_boshi": (post.get("matn") or "")[:160]}
                if tasnif["turi"] != "oddiy":
                    progress(i, "tahlil qilinmoqda…")
                    post["_tasnif"] = tasnif
                    rep = mon._analyze(post)
                    tops = sorted(rep.get("topilmalar", []), key=lambda f: {"QIZIL": 0, "SARIQ": 1}.get(f["daraja"], 2))
                    res.update({"hisobot": rep["id"], "daraja": rep["daraja"],
                                "sarlavha": tops[0]["nomi"] if tops else None})
                row.update({**res, "holat": "tayyor"})
                with self.lock:
                    cache[key] = res
                    self._save_cache(cache)
            except Exception as e:  # noqa: BLE001 - one post does not stop the batch
                row.update({"holat": "xato", "xato": f"{type(e).__name__}: {str(e)[:200]}"})
            finally:
                with self.lock:
                    job["jarayon"]["tayyor"] += 1
                stage.pop(i, None)
                rest = [s for s in stage.values()]
                job["bosqich"] = (f"{min(job['jarayon']['tayyor'] + 1, len(posts))}/{len(posts)}: {rest[0]}" if rest
                                  else f"{job['jarayon']['tayyor']}/{len(posts)}")

        with ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="havola-post") as pool:
            list(pool.map(lambda a: one(*a), enumerate(posts)))
        record = self._record(job, time.perf_counter() - t0)
        self._save(record)
        job.update({"holat": "tayyor", "bosqich": "tayyor", "tugagan": record["tugagan"], "natija": record["id"]})

    def _source_kind(self, platform: str, name: str) -> str:
        """The source type if the inspector registered this source (brend matters: its own posts are ads)."""
        try:
            reg = self.svc.get_monitor().registry
            return reg.source_type(platform, name) if reg is not None else "bloger"
        except Exception:  # noqa: BLE001 - no monitor: a blogger by default
            return "bloger"

    # -- records --
    def _record(self, job: dict, seconds: float) -> dict:
        rows = job["postlar"]
        order = {"QIZIL": 0, "SARIQ": 1}
        kind = {"reklama": 0, "noaniq": 1, "oddiy": 2}
        rows = sorted(rows, key=lambda r: (r["holat"] == "xato", order.get(r.get("daraja"), 2) if r.get("tur") == "reklama"
                                           else 3 + kind.get(r.get("tur"), 3), r.get("sana") or ""))
        ok = [r for r in rows if r["holat"] == "tayyor"]
        counts = {"tekshirildi": len(ok), "reklama": sum(r.get("tur") == "reklama" for r in ok),
                  "noaniq": sum(r.get("tur") == "noaniq" for r in ok), "oddiy": sum(r.get("tur") == "oddiy" for r in ok),
                  "QIZIL": sum(r.get("daraja") == "QIZIL" for r in ok), "SARIQ": sum(r.get("daraja") == "SARIQ" for r in ok),
                  "xato": sum(r["holat"] == "xato" for r in rows), "keshdan": sum(bool(r.get("keshdan")) for r in rows)}
        link = job["manba"]
        return {"id": job["id"], "tur": "tekshiruv", "havola": job["havola"], "platforma": link["platforma"],
                "manba_turi": job.get("manba_turi_amalda"),
                "manba": link.get("kanal") or link.get("username"), "havola_turi": link["tur"], "n": job["n"],
                "boshlangan": job["boshlangan"], "tugagan": _now(), "vaqt_s": round(seconds, 1), "sanoqlar": counts,
                "postlar": rows}

    def _save(self, record: dict) -> None:
        p = self.dir / f"{record['id']}.json"
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)

    def get(self, cid: str) -> dict | None:
        """A finished record, or the running job (holat ishlamoqda, bosqich "7/10: video yuklanmoqda…")."""
        if not re.fullmatch(r"[0-9a-f]{12}", cid or ""):
            return None
        p = self.dir / f"{cid}.json"
        if p.exists():
            return {**json.loads(p.read_text(encoding="utf-8")), "holat": "tayyor"}
        job = self.svc.jobs.get(cid)
        return job if job and job.get("tur") == "havola" else None

    def list(self, limit: int = 50) -> list[dict]:
        out = []
        for p in sorted(self.dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            if p.name == self.cache_path.name:
                continue
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            out.append({k: r.get(k) for k in ("id", "havola", "platforma", "manba", "havola_turi", "n", "tugagan",
                                              "vaqt_s", "sanoqlar")})
            if len(out) >= limit:
                break
        return out

    # -- cache --
    def _load_cache(self) -> dict:
        try:
            return json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_cache(self, cache: dict) -> None:
        tmp = self.cache_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.cache_path)

    def _report_exists(self, rid: str) -> bool:
        return (Path(self.svc.data_dir) / "reports" / f"{rid}.json").exists()


def _now() -> str:
    import datetime as dt

    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
