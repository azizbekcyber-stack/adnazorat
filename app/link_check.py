"""Link check (the "Havola" tab): one link, its type detected automatically; a page or channel -> its last N posts.

    t.me/<kanal>/<id>                              -> tg_post: one post (the existing /api/analyze/url path)
    t.me/<kanal>, @kanal                           -> tg_kanal: the last N posts (public web preview / Telethon)
    instagram.com/<username>[/]                    -> ig_akkaunt: the last N media (Business Discovery, media.limit(N))
    instagram.com/[<username>/](reel|p|tv)/<code>  -> ig_post: one post, found by shortcode among the account's last
                                                      100 media (Business Discovery has no lookup by shortcode). No
                                                      username in the link or the form: the post is looked up among the
                                                      monitored Instagram accounts (find_ig_post).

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
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any, Callable

CACHE_VERSION = "v5"  # v2: the advertiser = the account owner is never a hidden ad; v3: native integration; v4: R-SHAXS-ROZILIK not for the owner; v5: classification on the whole video's speech
NATIVE_TITLE = "Yashirin reklama ehtimoli — to'lov faktini aniqlash kerak"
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
IG_POST_NOT_MONITORED = ("Post kuzatuvdagi Instagram akkauntlari ichida topilmadi: \"Akkaunt nomi\" maydoniga postning "
                         "akkauntini yozing (Instagram API postni faqat akkaunt bo'yicha topadi).")


def find_ig_post(src: Any, code: str, users: list[str]) -> tuple[str, list[dict]] | None:
    """The post with this shortcode among the accounts' last media: -> (username, that account's posts) or None.
    An account that fails (not Business/Creator, removed) is skipped: the others may still have the post."""
    for user in dict.fromkeys(u.lower() for u in users if u):
        try:
            posts = src.fetch(user)
        except Exception:  # noqa: BLE001 - one account's error does not stop the lookup
            continue
        if any(f"/{code}" in (p.get("havola") or "") for p in posts):
            return user, posts
    return None


class PostSlots:
    """The shared worker slots for every post analysis (the monitor, link checks, bulk checks): at most `n` at a
    time; a waiting priority-0 post (the monitor's new post) goes before any priority-1 post (checks)."""

    def __init__(self, n: int = WORKERS):
        self.n, self.busy = n, 0
        self.cond = threading.Condition()
        self.waiting = {0: 0, 1: 0}

    @contextmanager
    def slot(self, priority: int = 1):
        priority = 0 if priority <= 0 else 1
        with self.cond:
            self.waiting[priority] += 1
            while self.busy >= self.n or (priority == 1 and self.waiting[0] > 0):
                self.cond.wait()
            self.waiting[priority] -= 1
            self.busy += 1
        try:
            yield
        finally:
            with self.cond:
                self.busy -= 1
                self.cond.notify_all()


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
                 tg_source_factory: Callable[[int], Any] | None = None,
                 tg_bulk_factory: Callable[[], tuple[Any, str | None]] | None = None):
        self.svc = svc
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ig_source_factory = ig_source_factory or self._ig_source
        self.tg_source_factory = tg_source_factory or self._tg_source
        self.tg_bulk_factory = tg_bulk_factory or self._tg_bulk_source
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
            if user and not re.fullmatch(r"[a-z0-9._]{1,30}", user):
                raise LinkError("Akkaunt nomi noto'g'ri: faqat harf, raqam, nuqta va pastki chiziq")
            link["username"] = user or None  # None: looked up among the monitored accounts (_fetch)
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
            if link["tur"] == "ig_post" and not link.get("username"):
                job["bosqich"] = "post kuzatuvdagi akkauntlar ichidan qidirilmoqda…"
                found = find_ig_post(src, link["shortcode"], self.monitored_ig())
                if found is None:
                    raise LinkError(IG_POST_NOT_MONITORED)
                link["username"], posts = found
            else:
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
                slots = getattr(self.svc, "post_slots", None)
                with slots.slot(1) if slots else nullcontext():  # the monitor's new posts go first
                    row["holat"] = "ishlamoqda"
                    res = self._check_post(mon, src, post, lambda t: progress(i, t))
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

    def monitored_ig(self) -> list[str]:
        """The Instagram accounts of the monitor's registry, active ones first (paused ones are still known accounts):
        where a post without an account is looked up."""
        try:
            reg = self.svc.get_monitor().registry
            items = [i for i in reg.all() if i["platforma"] == "instagram"] if reg is not None else []
        except Exception:  # noqa: BLE001 - no monitor: nothing to look in
            return []
        return [i["username"] for i in sorted(items, key=lambda i: not i.get("faol"))]

    def _source_kind(self, platform: str, name: str) -> str:
        """The source type if the inspector registered this source (brend matters: its own posts are ads)."""
        try:
            reg = self.svc.get_monitor().registry
            return reg.source_type(platform, name) if reg is not None else "bloger"
        except Exception:  # noqa: BLE001 - no monitor: a blogger by default
            return "bloger"

    @staticmethod
    def _check_post(mon, src, post: dict, progress: Callable[[str], None]) -> dict:
        """Link check of one post, the monitor's way without an alert: media -> classification -> analysis."""
        from .bulk_results import analysis_kind

        progress("video yuklanmoqda…" if post.get("video_bor") else "post yuklanmoqda…")
        src.load_media(post)
        progress("tasniflanmoqda…")
        tasnif, _kirish = mon._classify(post)
        res = {"tur": tasnif["turi"], "sabab": tasnif.get("sabab"), "reklama_shakli": tasnif.get("reklama_shakli"),
               "llm_asl": tasnif.get("llm_asl"),
               "hisobot": None, "daraja": None, "sarlavha": None, "tahlil_turi": analysis_kind(post),
               "material_turi": post.get("material_turi"), "matn_boshi": (post.get("matn") or "")[:160]}
        if tasnif["turi"] == "oddiy":
            res["tahlil_turi"] = analysis_kind(post, analysed=False)  # classified only: no full analysis
        if tasnif["turi"] != "oddiy":
            progress("tahlil qilinmoqda…")
            post["_tasnif"] = tasnif
            rep = mon._analyze(post)
            tops = sorted(rep.get("topilmalar", []), key=lambda f: {"QIZIL": 0, "SARIQ": 1}.get(f["daraja"], 2))
            res.update({"hisobot": rep["id"], "daraja": rep["daraja"], "sarlavha": tops[0]["nomi"] if tops else None})
            from .monitoring import NATIVE, likely_hidden_ad

            if tasnif["turi"] == "noaniq" and likely_hidden_ad(rep):  # native integration (app/native_ad.py)
                res.update({"tur": NATIVE, "sarlavha": NATIVE_TITLE, "belgilar_soni": rep["yashirin_reklama"]["soni"]})
        return res

    # -- records --
    def _record(self, job: dict, seconds: float) -> dict:
        rows = job["postlar"]
        order = {"QIZIL": 0, "SARIQ": 1}
        kind = {"reklama": 0, "noaniq": 1, "oddiy": 2}
        rows = sorted(rows, key=lambda r: (r["holat"] == "xato", order.get(r.get("daraja"), 2) if r.get("tur") == "reklama"
                                           else 3 + kind.get(r.get("tur"), 3), r.get("sana") or ""))
        ok = [r for r in rows if r["holat"] == "tayyor"]
        counts = {"tekshirildi": len(ok), "reklama": sum(r.get("tur") == "reklama" for r in ok),
                  "yashirin_ehtimol": sum(r.get("tur") == "yashirin_reklama_ehtimoli" for r in ok),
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
            from .bulk_results import with_analysis_kind

            r = json.loads(p.read_text(encoding="utf-8"))
            for rows in [r.get("postlar") or []] + [m.get("postlar") or [] for m in r.get("manbalar") or []]:
                with_analysis_kind(self.svc, rows)  # "Tahlil turi" for rows stored before the field
            return {**r, "holat": "tayyor"}
        job = self.svc.jobs.get(cid)
        return job if job and job.get("tur") in ("havola", "ommaviy") else None

    def list(self, limit: int = 50) -> list[dict]:
        out = []
        for p in sorted(self.dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            if p.name == self.cache_path.name:
                continue
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            out.append({k: r.get(k) for k in ("id", "tur", "havola", "platforma", "manba", "havola_turi", "n", "tugagan",
                                              "vaqt_s", "sanoqlar", "rejim")}
                       | ({"manbalar_soni": len(r["manbalar"]), "manbalar_nomi": [m["manba"] for m in r["manbalar"]][:5]}
                          if r.get("tur") == "ommaviy_tekshiruv" else {}))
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


# ================================================================================================ bulk checks
# The monitored sources, many at once (the Manbalar page): the same jobs, threads, slots, records and PDF as the link
# check, but every post goes the monitor's full way (Monitor._handle): alerts in the inspector queue, marked
# "Ommaviy tekshiruv #id", the monitor's seen.json (a post seen or analysed before is counted, never re-analysed).

BULK_N = (5, 10, 100)
BULK_MAX_SOURCES = 50
IG_PAGE = 50
IG_RANGE_ESTIMATE_CAP = 1000  # an Instagram date range is counted by paging timestamps, at most this many
TG_WEB_CAP = 300  # without a Telethon login: t.me/s paging, at most this many posts per channel
TG_WEB_NOTE = (f"Telegram: Telethon sessiyasi yo'q, ochiq t.me/s sahifalari orqali (sekinroq, ko'pi bilan "
               f"{TG_WEB_CAP} ta oxirgi post; sana oralig'i shu ichida)")


def bulk_mode(rejim: str, n: Any = None, dan: str | None = None, gacha: str | None = None) -> dict:
    """5 / 10 / 100 / Hammasi / Sana oralig'i (dan-gacha, YYYY-MM-DD). LinkError for anything else."""
    import datetime as dt

    if rejim == "n":
        try:
            n = int(n)
        except (TypeError, ValueError):
            n = None
        if n not in BULK_N:
            raise LinkError("Postlar soni: 5, 10 yoki 100 (yoki Hammasi / Sana oralig'i)")
        return {"rejim": "n", "n": n, "dan": None, "gacha": None}
    if rejim == "hammasi":
        return {"rejim": "hammasi", "n": None, "dan": None, "gacha": None}
    if rejim == "oraliq":
        try:
            a = dt.date.fromisoformat(dan or "")
            b = dt.date.fromisoformat(gacha or "")
        except ValueError:
            raise LinkError("Sana oralig'i: dan va gacha YYYY-MM-DD ko'rinishida") from None
        if a > b:
            raise LinkError("Sana oralig'i: «dan» «gacha»dan keyin bo'lmasin")
        if a > dt.date.today():
            raise LinkError("Sana oralig'i kelajakda")
        return {"rejim": "oraliq", "n": None, "dan": a.isoformat(), "gacha": b.isoformat()}
    raise LinkError("Rejim: n, hammasi yoki oraliq")


def _in_range(post: dict, mode: dict) -> str:
    """-> "ha" (inside), "yangi" (after gacha: skip), "eski" (before dan: stop, posts come newest first)."""
    day = str(post.get("sana") or "")[:10]
    if mode.get("gacha") and day > mode["gacha"]:
        return "yangi"
    if mode.get("dan") and day < mode["dan"]:
        return "eski"
    return "ha"


class _TgWebRange:
    """Telegram without a login: the public t.me/s pages (newest first), filtered by date, at most TG_WEB_CAP."""

    name = "web"

    def __init__(self):
        from .monitoring import WebSource

        self.web = WebSource(limit=TG_WEB_CAP)

    def fetch_range(self, channel: str, limit: int | None = None, since: str | None = None,
                    until: str | None = None) -> list[dict]:
        from . import telegram

        cap = min(limit or TG_WEB_CAP, TG_WEB_CAP)
        raw = telegram.fetch_recent(channel, cap if not (since or until) else TG_WEB_CAP,
                                    max_pages=TG_WEB_CAP // 20 + 2)
        self.web.limit = len(raw) or 1
        posts = sorted(self.web.fetch(channel, 0), key=lambda p: p["id"], reverse=True)
        out = []
        for p in posts:
            r = _in_range(p, {"dan": since, "gacha": until})
            if r == "yangi":
                continue
            if r == "eski":
                break
            out.append(p)
            if limit and len(out) >= limit:
                break
        return out

    def count(self, channel: str) -> int | None:
        from . import telegram

        got = telegram.fetch_recent(channel, 1, max_pages=1)
        return int(got[0]["id"]) if got else None  # ids are sequential: about the number of posts

    def load_media(self, post: dict) -> None:
        self.web.load_media(post)


def _bulk_methods(cls):
    """Bulk-check methods of LinkChecker (kept together below the link check)."""

    def _tg_bulk_source(self) -> tuple[Any, str | None]:
        import os

        from .monitoring import SourceError, TelethonSource

        try:
            return TelethonSource(os.environ.get("TG_API_ID", ""), os.environ.get("TG_API_HASH", ""),
                                  os.environ.get("TG_SESSION") or str(Path(self.svc.data_dir) / "monitoring" / "kuzatuv"),
                                  limit=TG_WEB_CAP), None
        except (SourceError, Exception):  # noqa: BLE001 - no login: the public pages
            return _TgWebRange(), TG_WEB_NOTE

    def bulk_sources(self, ids: list[str]) -> list[dict]:
        reg = self.svc.get_monitor().registry
        if reg is None:
            raise LinkError("Kuzatuvchi qat'iy ro'yxat rejimida: manbalar registri yo'q")
        ids = list(dict.fromkeys(ids or []))
        if not ids:
            raise LinkError("Kamida bitta manba tanlang")
        if len(ids) > BULK_MAX_SOURCES:
            raise LinkError(f"Bir tekshiruvda ko'pi bilan {BULK_MAX_SOURCES} ta manba")
        out = []
        for sid in ids:
            item = reg.get(sid)
            if item is None:
                raise LinkError(f"Manba topilmadi: {sid}")
            out.append(item)
        return out

    def _per_post(self) -> tuple[float, float]:
        e = self.estimate("instagram", 1)
        return e["vaqt_s"] * WORKERS, e["narx_usd"]

    def bulk_estimate(self, ids: list[str], mode: dict) -> dict:
        """Before starting: per source and in total the posts, the time and the cost (also the posts seen before:
        counted, not analysed again)."""
        mon = self.svc.get_monitor()
        per_s, per_usd = self._per_post()
        rows, notes = [], []
        for item in self.bulk_sources(ids):
            pl, name = item["platforma"], item["username"]
            row = {"id": item["id"], "manba": name, "nomi": item.get("nom") or name, "platforma": pl,
                   "jami_media": None, "postlar": None, "taxmin": False, "izoh": None,
                   "avval_korilgan": len(mon.seen.get(name if pl == "telegram" else f"ig:{name}", []))}
            try:
                if pl == "instagram":
                    src = self.ig_source_factory(IG_PAGE)
                    row["jami_media"] = src.media_count(name)
                    if mode["rejim"] == "oraliq":
                        cnt, after, capped = 0, None, False
                        while True:
                            page, after = src.fetch_page(name, after, IG_PAGE)
                            stop = False
                            for p in page:
                                r = _in_range(p, mode)
                                if r == "eski":
                                    stop = True
                                    break
                                cnt += r == "ha"
                            if cnt >= IG_RANGE_ESTIMATE_CAP:
                                capped = True
                                break
                            if stop or not after:
                                break
                        row["postlar"], row["taxmin"] = cnt, capped
                else:
                    src, note = self.tg_bulk_factory()
                    row["jami_media"] = src.count(name)
                    row["taxmin"] = note is not None
                    if note:
                        row["izoh"] = note
                        notes.append(note)
                    if mode["rejim"] == "oraliq":
                        row["postlar"] = TG_WEB_CAP if note else row["jami_media"]
                        row["taxmin"] = True
            except Exception as e:  # noqa: BLE001 - the source is shown with its error
                row["izoh"] = f"Hisoblab bo'lmadi: {_ig_error(e) if pl == 'instagram' else e}"[:240]
            total = row["jami_media"]
            if mode["rejim"] == "n":
                row["postlar"] = min(mode["n"], total) if total is not None else mode["n"]
            elif mode["rejim"] == "hammasi":
                row["postlar"] = min(total, TG_WEB_CAP) if (total is not None and pl == "telegram" and row["izoh"]) \
                    else total
            n = row["postlar"] or 0
            row["vaqt_s"] = round(per_s * n / WORKERS)
            row["narx_usd"] = round(per_usd * n, 3)
            rows.append(row)
        posts = sum(r["postlar"] or 0 for r in rows)
        total = {"postlar": posts, "vaqt_s": sum(r["vaqt_s"] for r in rows),
                 "narx_usd": round(sum(r["narx_usd"] for r in rows), 3),
                 "avval_korilgan": sum(r["avval_korilgan"] for r in rows)}
        return {"rejim": mode, "manbalar": rows, "jami": total,
                "tasdiq_kerak": mode["rejim"] == "hammasi" or posts > 100, "izohlar": sorted(set(notes))}

    def start_bulk(self, ids: list[str], mode: dict, who: str = "admin") -> dict:
        items = self.bulk_sources(ids)
        job = {"id": uuid.uuid4().hex[:12], "tur": "ommaviy", "holat": "kutilmoqda", "bosqich": "boshlanmoqda…",
               "rejim": mode, "kim": who, "boshlangan": _now(), "tugagan": None, "xato": None,
               "toxtatilmoqda": False, "log": [],
               "manbalar": [{"id": i["id"], "manba": i["username"], "nomi": i.get("nom") or i["username"],
                             "platforma": i["platforma"], "holat": "navbatda", "jami": 0, "tayyor": 0,
                             "sanoqlar": _zero_counts(), "bildirishnomalar": [], "izoh": None, "xato": None}
                            for i in items]}
        self.svc.jobs[job["id"]] = job
        threading.Thread(target=self._run_bulk, args=(job,), name=f"ommaviy-{job['id']}", daemon=True).start()
        return job

    def stop(self, cid: str) -> bool:
        """"To'xtatish": the posts being analysed now finish, nothing new starts."""
        job = self.svc.jobs.get(cid)
        if not job or job.get("holat") not in ("kutilmoqda", "ishlamoqda"):
            return False
        job["toxtatilmoqda"] = True
        return True

    def _bulk_fetch(self, job: dict, s: dict) -> tuple[list[dict], Any]:
        mode, name = job["rejim"], s["manba"]
        limit = mode["n"] if mode["rejim"] == "n" else None

        def log(text: str) -> None:
            job["log"] = (job["log"] + [f"{_now()} {name}: {text}"])[-50:]

        if s["platforma"] == "instagram":
            src = self.ig_source_factory(IG_PAGE)
            out, after = [], None
            while not job["toxtatilmoqda"]:
                try:
                    page, after = src.fetch_page(name, after, IG_PAGE, log)
                except Exception as e:  # noqa: BLE001
                    raise _ig_error(e) from None
                stop = False
                for p in page:
                    r = _in_range(p, mode)
                    if r == "yangi":
                        continue
                    if r == "eski":
                        stop = True
                        break
                    out.append(p)
                    if limit and len(out) >= limit:
                        stop = True
                        break
                s["jami"] = len(out)
                if stop or not after:
                    break
            return out, src
        src, note = self.tg_bulk_factory()
        if note:
            s["izoh"] = note
        posts = src.fetch_range(name, limit, mode.get("dan"), mode.get("gacha"))
        return sorted(posts, key=lambda p: int(p["id"]), reverse=True), src

    def _run_bulk(self, job: dict) -> None:
        from .monitoring import Feed

        job["holat"] = "ishlamoqda"
        t0 = time.perf_counter()
        from .bulk_results import AlertIndex, PreviousResults, count, new_row, previous_row

        mon = self.svc.get_monitor()
        previous, alerts = PreviousResults(self, mon), AlertIndex(mon)
        for s in job["manbalar"]:
            if job["toxtatilmoqda"]:
                s["holat"] = "toxtatildi"
                continue
            s["holat"] = "postlar olinmoqda"
            job["bosqich"] = f"{s['manba']}: postlar olinmoqda…"
            try:
                posts, src = self._bulk_fetch(job, s)
            except Exception as e:  # noqa: BLE001 - one source does not stop the others
                s.update({"holat": "xato", "xato": str(e)[:300]})
                continue
            s.update({"holat": "ishlamoqda", "jami": len(posts), "postlar": []})
            reg = getattr(mon, "registry", None)
            if reg is not None:  # a good manual check is a check: "Oxirgi tekshiruv" moves, "Kutilmoqda (API)" clears
                reg.record(s["platforma"], s["manba"], checked=True)
            feed = Feed(s["platforma"], src, [s["manba"]])
            key = feed.key(s["manba"])
            meta = mon.meta.setdefault(key, {"tekshirilgan": [], "qoidabuzarlik": []})
            c = s["sanoqlar"]

            def one(post: dict) -> None:
                if job["toxtatilmoqda"]:
                    return
                try:
                    seen = mon.is_seen(key, post["id"])
                    prev = previous.get(s["platforma"], s["manba"], post["id"])
                    if seen or prev is not None:  # analysed before: its stored result, counted, not re-analysed
                        row = previous_row(post, prev)
                        if row.get("holat") == "tayyor":
                            row["bildirishnoma"] = alerts.ensure(s["platforma"], s["manba"], row, job["id"],
                                                                 "ommaviy tekshiruv (avval tahlil qilingan natija)")
                        mon.mark_seen(key, post["id"])
                    else:
                        post.update({"platforma": s["platforma"], "_feed": feed, "_ommaviy": job["id"]})
                        counts = {k: 0 for k in ("yangi_postlar", "saralashdan_otdi", "tahlil", "bildirishnoma", "xato")}
                        logged = mon._handle(post, meta, counts, priority=1)
                        mon.mark_seen(key, post["id"])
                        row = new_row(self.svc, post, logged)
                        if row.get("bildirishnoma"):
                            alerts.ids[(s["platforma"], s["manba"], row["post_id"])] = row["bildirishnoma"]
                except Exception as e:  # noqa: BLE001 - one post does not stop the batch
                    row = {"post_id": str(post.get("id")), "havola": post.get("havola"), "sana": post.get("sana"),
                           "holat": "xato", "xato": f"{type(e).__name__}: {str(e)[:200]}"}
                    job["log"] = (job["log"] + [f"{_now()} {s['manba']}/{post.get('id')}: {type(e).__name__}: {e}"])[-50:]
                with self.lock:
                    s["postlar"].append(row)
                    count(c, row)
                    if row.get("bildirishnoma") and row["bildirishnoma"] not in s["bildirishnomalar"]:
                        s["bildirishnomalar"].append(row["bildirishnoma"])
                    s["tayyor"] += 1
                job["bosqich"] = f"{s['manba']}: {s['tayyor']}/{s['jami']}"

            with ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="ommaviy-post") as pool:
                list(pool.map(one, posts))
            mon._save("manbalar.json", mon.meta)
            s["holat"] = "toxtatildi" if job["toxtatilmoqda"] and s["tayyor"] < s["jami"] else "tayyor"
        record = self._bulk_record(job, time.perf_counter() - t0)
        self._save(record)
        job.update({"holat": "tayyor", "bosqich": "to'xtatildi" if job["toxtatilmoqda"] else "tayyor",
                    "tugagan": record["tugagan"], "natija": record["id"]})

    def _bulk_record(self, job: dict, seconds: float) -> dict:
        from .bulk_results import sort_rows

        total = _zero_counts()
        for s in job["manbalar"]:
            s["postlar"] = sort_rows(s.get("postlar") or [])
            for k in total:
                total[k] += s["sanoqlar"].get(k, 0)
            total["xato"] += 1 if s["holat"] == "xato" else 0
        return {"id": job["id"], "tur": "ommaviy_tekshiruv", "rejim": job["rejim"], "kim": job["kim"],
                "manbalar": job["manbalar"], "sanoqlar": total, "toxtatildi": job["toxtatilmoqda"],
                "boshlangan": job["boshlangan"], "tugagan": _now(), "vaqt_s": round(seconds, 1), "log": job["log"]}

    for f in (_tg_bulk_source, bulk_sources, _per_post, bulk_estimate, start_bulk, stop, _bulk_fetch, _run_bulk,
              _bulk_record):
        setattr(cls, f.__name__, f)
    return cls


COUNT_KEYS = ("tekshirildi", "reklama", "noaniq", "oddiy", "QIZIL", "SARIQ", "bildirishnoma", "noaniq_sariq_qizil",
              "xato", "avval_korilgan", "natijasiz", "yashirin_ehtimol")


def _zero_counts() -> dict:
    return {k: 0 for k in COUNT_KEYS}


_bulk_methods(LinkChecker)
