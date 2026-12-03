"""Bulk check of the monitored sources (app/link_check.py, bulk part): N and date limits, several sources, stop,
rate-limit retry, no re-analysis, alerts with the bulk mark, the monitor's priority, ADMIN_TOKEN and the audit."""
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

AD = "DemoBet: sport stavkalari! Birinchi depozitga 500% bonus! Promokod SPORT500, narxi 50 000 so'm"
PLAIN = "Ertaga havo bulutli bo'ladi, harorat +5 darajagacha."


def ig_posts(n, start_day=20):
    """Newest first (as the Graph API pages them): days start_day, start_day-1, ..."""
    return [{"platforma": "instagram", "kanal": "brand.uz", "id": f"ig{i}", "sana": f"2026-11-{start_day - i:02d}T10:00:00+0000",
             "matn": AD if i % 2 == 0 else PLAIN, "havola": f"https://www.instagram.com/p/C{i:05d}/",
             "media_turi": "IMAGE", "material_turi": "post", "video_bor": False} for i in range(n)]


class FakeIgPaged:
    name = "fake_ig"

    def __init__(self, posts, page=3):
        self.posts, self.page, self.calls = posts, page, 0

    def media_count(self, username):
        return len(self.posts)

    def fetch_page(self, username, after=None, limit=50, log=None):
        self.calls += 1
        i = int(after or 0)
        chunk = self.posts[i:i + self.page]
        nxt = str(i + self.page) if i + self.page < len(self.posts) else None
        return [dict(p) for p in chunk], nxt

    def fetch(self, username):  # the link check (Havola tekshiruvi): the newest posts
        return [dict(p) for p in self.posts]

    def load_media(self, post):
        pass


class FakeTgRange:
    name = "fake_tg"

    def __init__(self, posts):
        self.posts = posts

    def count(self, channel):
        return len(self.posts)

    def fetch_range(self, channel, limit=None, since=None, until=None):
        out = [dict(p) for p in self.posts if (not since or p["sana"][:10] >= since) and (not until or p["sana"][:10] <= until)]
        return out[:limit] if limit else out

    def load_media(self, post):
        pass


def tg_posts(n):
    return [{"kanal": "savdo_demo", "id": 100 - i, "sana": f"2026-11-{20 - i:02d}T09:00:00+00:00",
             "matn": AD if i % 2 == 0 else PLAIN, "havola": f"https://t.me/savdo_demo/{100 - i}"} for i in range(n)]


class Base(unittest.TestCase):
    def setUp(self):
        from app.api import create_app
        from app.link_check import LinkChecker
        from app.monitoring import Monitor

        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ADMIN_TOKEN": ""})
        self.env.start()
        self.app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        self.svc = self.app.state.svc
        self.svc.monitor = Monitor(self.svc, Path(self.tmp.name) / "api" / "monitoring",
                                   platform_sources={"telegram": None, "instagram": None})
        self.reg = self.svc.monitor.registry
        self.reg.add("instagram", "brand.uz", None, "test")
        self.reg.add("telegram", "savdo_demo", None, "test")
        self.ig, self.tg = FakeIgPaged(ig_posts(6)), FakeTgRange(tg_posts(4))
        self.lc = LinkChecker(self.svc, Path(self.tmp.name) / "api" / "tekshiruvlar",
                              ig_source_factory=lambda limit: self.ig, tg_bulk_factory=lambda: (self.tg, None))
        self.svc._link_checker = self.lc

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def wait(self, cid):
        for _ in range(600):
            r = self.lc.get(cid)
            if r and r.get("holat") in ("tayyor", "xato"):
                return r
            time.sleep(0.05)
        self.fail("ommaviy tekshiruv tugamadi")

    def mode(self, **kw):
        from app.link_check import bulk_mode

        return bulk_mode(**{"rejim": "n", "n": 5, **kw})


class TestModeLimits(unittest.TestCase):
    def test_n_and_date_range(self):
        from app.link_check import LinkError, bulk_mode

        for n in (5, 10, 100):
            self.assertEqual(bulk_mode("n", n)["n"], n)
        for bad in (0, 7, 101, None, "x"):
            with self.assertRaises(LinkError, msg=bad):
                bulk_mode("n", bad)
        self.assertEqual(bulk_mode("hammasi")["rejim"], "hammasi")
        self.assertEqual(bulk_mode("oraliq", dan="2026-11-01", gacha="2026-11-30")["dan"], "2026-11-01")
        for dan, gacha in (("2026-11-30", "2026-11-01"), ("2026/11/01", "2026-11-30"), (None, "2026-11-30"),
                           ("2099-01-01", "2099-02-01")):
            with self.assertRaises(LinkError, msg=(dan, gacha)):
                bulk_mode("oraliq", dan=dan, gacha=gacha)
        with self.assertRaises(LinkError):
            bulk_mode("hafta")


class TestBulk(Base):
    def test_several_sources_alerts_marked(self):
        job = self.lc.start_bulk(["ig-brand.uz", "tg-savdo_demo"], self.mode(n=5))
        r = self.wait(job["id"])
        self.assertEqual(r["tur"], "ommaviy_tekshiruv")
        ig, tg = r["manbalar"]
        self.assertEqual((ig["holat"], ig["jami"], tg["jami"]), ("tayyor", 5, 4))
        self.assertEqual(ig["sanoqlar"]["tekshirildi"], 5)
        self.assertEqual(ig["sanoqlar"]["reklama"] + ig["sanoqlar"]["oddiy"] + ig["sanoqlar"]["noaniq"], 5)
        alerts = self.svc.monitor.alerts()["bildirishnomalar"]
        self.assertTrue(alerts)
        self.assertTrue(all(a["ommaviy"] == job["id"] for a in alerts))
        self.assertEqual(len(ig["bildirishnomalar"]) + len(tg["bildirishnomalar"]), len(alerts))
        self.assertEqual(r["sanoqlar"]["tekshirildi"], 9)

    def test_counts_match_the_results(self):
        """#5b6d8444db09 (makhmud_muradov): 3 noaniq posts were SARIQ in the analysis, the summary said SARIQ 0.
        The counts follow the real results; only a reklama post makes an alert (the agreed rule)."""
        rows = iter([
            {"tasnif": {"turi": "noaniq"}, "daraja": "SARIQ", "bildirishnoma": None},
            {"tasnif": {"turi": "noaniq"}, "daraja": "YASHIL", "bildirishnoma": None},
            {"tasnif": {"turi": "reklama"}, "daraja": "SARIQ", "bildirishnoma": "a1"},
            {"tasnif": {"turi": "reklama"}, "daraja": "QIZIL", "bildirishnoma": "a2"},
            {"tasnif": {"turi": "oddiy"}, "daraja": None, "bildirishnoma": None},
        ])
        with mock.patch.object(self.svc.monitor, "_handle_post", side_effect=lambda *a: next(rows)):
            r = self.wait(self.lc.start_bulk(["ig-brand.uz"], self.mode(n=5))["id"])
        c = r["manbalar"][0]["sanoqlar"]
        self.assertEqual((c["reklama"], c["noaniq"], c["oddiy"]), (2, 2, 1))
        self.assertEqual((c["SARIQ"], c["QIZIL"]), (2, 1))  # every SARIQ/QIZIL result, also the noaniq one
        self.assertEqual((c["bildirishnoma"], c["noaniq_sariq_qizil"]), (2, 1))
        self.assertEqual(sorted(r["manbalar"][0]["bildirishnomalar"]), ["a1", "a2"])
        self.assertEqual(r["sanoqlar"]["SARIQ"], 2)

    def test_seen_posts_are_counted_not_reanalysed(self):
        self.wait(self.lc.start_bulk(["ig-brand.uz"], self.mode(n=5))["id"])
        n_alerts = self.svc.monitor.alerts()["jami"]
        with mock.patch.object(self.svc.monitor, "_handle_post", wraps=self.svc.monitor._handle_post) as spy:
            r = self.wait(self.lc.start_bulk(["ig-brand.uz"], self.mode(n=10))["id"])
            self.assertEqual(spy.call_count, 1)  # only the 6th post is new
        s = r["manbalar"][0]["sanoqlar"]
        # the 5 seen posts are listed with their stored result and counted everywhere (not 0)
        self.assertEqual((s["avval_korilgan"], s["tekshirildi"], s["natijasiz"]), (5, 6, 0))
        rows = r["manbalar"][0]["postlar"]
        self.assertEqual(len(rows), 6)
        self.assertEqual(sum(bool(x.get("avval")) for x in rows), 5)
        first = r["manbalar"][0]["postlar"]
        self.assertTrue(all(x["avval"]["tekshiruv_turi"] == "ommaviy" for x in first if x.get("avval")))
        self.assertEqual(s["reklama"] + s["noaniq"] + s["oddiy"], s["tekshirildi"])
        new = next(x for x in rows if not x.get("avval"))  # the only analysed post: at most one new alert
        made = new.get("tur") == "reklama" and new.get("daraja") in ("QIZIL", "SARIQ")
        self.assertEqual(self.svc.monitor.alerts()["jami"], n_alerts + (1 if made else 0))

    def test_date_range_stops_at_older_posts(self):
        self.ig = FakeIgPaged(ig_posts(12))  # days 20 .. 9
        r = self.wait(self.lc.start_bulk(["ig-brand.uz"], self.mode(rejim="oraliq", dan="2026-11-14", gacha="2026-11-18"))["id"])
        self.assertEqual(r["manbalar"][0]["jami"], 5)  # days 18..14
        self.assertLessEqual(self.ig.calls, 3)  # paging stopped at the first older post

    def test_stop_after_the_current_post(self):
        self.ig = FakeIgPaged(ig_posts(12))
        real = self.svc.monitor._handle_post
        started = []

        def slow(post, meta, counts):
            started.append(post["id"])
            self.lc.stop(job["id"])  # pressed while a post is analysed
            return real(post, meta, counts)

        with mock.patch.object(self.svc.monitor, "_handle_post", side_effect=slow):
            job = self.lc.start_bulk(["ig-brand.uz", "tg-savdo_demo"], self.mode(n=10))
            r = self.wait(job["id"])
        self.assertTrue(r["toxtatildi"])
        self.assertLessEqual(len(started), 2)  # the posts already in the 2 workers finish, nothing new
        self.assertEqual(r["manbalar"][1]["holat"], "toxtatildi")

    def test_one_failing_source_does_not_stop_the_others(self):
        from app.monitoring import SourceError

        class Broken(FakeIgPaged):
            def fetch_page(self, *a, **k):
                raise SourceError("Instagram API xatosi 400: Invalid user id (kod 110)")

        self.ig = Broken([])
        r = self.wait(self.lc.start_bulk(["ig-brand.uz", "tg-savdo_demo"], self.mode(n=5))["id"])
        self.assertEqual(r["manbalar"][0]["holat"], "xato")
        self.assertIn("Business", r["manbalar"][0]["xato"])
        self.assertEqual(r["manbalar"][1]["holat"], "tayyor")

    def test_estimate(self):
        e = self.lc.bulk_estimate(["ig-brand.uz", "tg-savdo_demo"], self.mode(rejim="hammasi"))
        self.assertEqual([m["postlar"] for m in e["manbalar"]], [6, 4])
        self.assertEqual(e["jami"]["postlar"], 10)
        self.assertTrue(e["tasdiq_kerak"])  # "Hammasi" always asks
        e = self.lc.bulk_estimate(["ig-brand.uz"], self.mode(n=5))
        self.assertFalse(e["tasdiq_kerak"])
        self.assertGreater(e["jami"]["vaqt_s"], 0)


class TestRateLimit(unittest.TestCase):
    def test_429_then_ok(self):
        from app.monitoring import InstagramSource

        class Resp:
            def __init__(self, code, data):
                self.status_code, self._d = code, data

            def json(self):
                return self._d

        page = {"business_discovery": {"media": {"data": [{"id": "1", "timestamp": "2026-11-20T10:00:00+0000",
                                                           "media_type": "IMAGE"}], "paging": {}}}}
        answers = [Resp(429, {"error": {"code": 4, "message": "Application request limit reached"}}),
                   Resp(400, {"error": {"code": 17, "message": "User request limit reached"}}), Resp(200, page)]

        class Client:
            def get(self, url, params=None):
                return answers.pop(0)

        from app.monitoring import IgLimiter

        src = InstagramSource("1", "TOKEN", client=Client())
        src.limiter = IgLimiter(sleep=lambda s: None)  # its own limiter: the process-wide one is not blocked
        waits, logs = [], []
        src._sleep = waits.append
        posts, nxt = src.fetch_page("brand.uz", log=logs.append)
        self.assertEqual((len(posts), nxt), (1, None))
        self.assertEqual(waits, [30.0, 60.0])
        self.assertIn("kod 4", logs[0])
        self.assertIn("kutib qayta urinish", logs[1])


class TestPriority(unittest.TestCase):
    def test_monitor_goes_first(self):
        from app.link_check import PostSlots

        slots, order = PostSlots(1), []
        hold = slots.slot(1)
        hold.__enter__()  # the only slot is busy

        def worker(p, name):
            with slots.slot(p):
                order.append(name)

        threads = [threading.Thread(target=worker, args=(1, "ommaviy"))]
        threads[0].start()
        time.sleep(0.05)
        threads.append(threading.Thread(target=worker, args=(0, "kuzatuvchi")))
        threads[1].start()
        time.sleep(0.05)
        hold.__exit__(None, None, None)
        for t in threads:
            t.join(2)
        self.assertEqual(order, ["kuzatuvchi", "ommaviy"])  # the monitor waited less but goes first


class TestApi(Base):
    def test_admin_token_and_audit(self):
        from fastapi.testclient import TestClient

        c = TestClient(self.app)
        body = {"manbalar": ["ig-brand.uz"], "rejim": "n", "n": 5}
        self.assertEqual(c.post("/api/monitoring/bulk/estimate", json=body).json()["jami"]["postlar"], 5)
        self.assertEqual(c.post("/api/monitoring/bulk/estimate", json={**body, "n": 7}).status_code, 422)
        with mock.patch.dict(os.environ, {"ADMIN_TOKEN": "kalit"}):
            self.assertEqual(c.post("/api/monitoring/bulk", json=body).status_code, 401)
            self.assertEqual(c.post("/api/links/checks/ffffffffffff/stop").status_code, 401)  # stop needs the key too
            r = c.post("/api/monitoring/bulk", json=body, headers={"Authorization": "Bearer kalit", "X-Admin-Ism": "Inspektor"})
        self.assertEqual(r.status_code, 202)
        done = self.wait(r.json()["id"])
        audit = [json.loads(x) for x in (Path(self.tmp.name) / "api" / "monitoring" / "audit.jsonl").read_text().splitlines()]
        a = next(x for x in audit if x["amal"] == "ommaviy_tekshiruv")
        self.assertEqual((a["kim"], a["manba"], a["keyin"]["postlar"]), ("Inspektor", done["id"], 5))
        self.assertIn("taxminiy_narx_usd", a["keyin"])
        self.assertIn("Ommaviy tekshiruv", c.get(f"/api/links/checks/{done['id']}/html").text)
        self.assertEqual(c.post(f"/api/links/checks/{done['id']}/stop").status_code, 409)  # already finished
        self.assertEqual(c.get("/api/links/checks").json()[0]["tur"], "ommaviy_tekshiruv")


if __name__ == "__main__":
    unittest.main()


class TestBulkUpdatesSourceState(Base):
    """A manual check is a check: the source's "Oxirgi tekshiruv" moves and a stale "Kutilmoqda (API)" clears."""

    def test_manual_check_updates_the_source(self):
        items = self.reg._read()
        for it in items:
            if it["id"] == "ig-brand.uz":
                it.update({"oxirgi_tekshiruv": "2026-01-01T00:00:00+00:00",
                           "oxirgi_xato": "2026-01-01T00:00:00+00:00 IgRateLimited: Instagram API chegarasi"})
        self.reg._write(items)
        self.wait(self.lc.start_bulk(["ig-brand.uz"], self.mode(n=5))["id"])
        it = next(x for x in self.reg._read() if x["id"] == "ig-brand.uz")
        self.assertGreater(it["oxirgi_tekshiruv"], "2026-01-01T00:00:00+00:00")
        self.assertIsNone(it["oxirgi_xato"])
