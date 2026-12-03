"""Instagram API limits: one limiter for every call (blocks after a rate-limit error, exponential back-off, no request
while blocked, slower monitor above 80 % usage), a rate-limited source "waits" (not an error) and its error is
cleared after the next good check; plain error labels; the token's expiry checked."""
import json
import tempfile
import time
import unittest
from pathlib import Path


class Resp:
    def __init__(self, code, data, headers=None):
        self.status_code, self._d, self.headers = code, data, headers or {}

    def json(self):
        return self._d


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


LIMIT = {"error": {"code": 4, "message": "(#4) Application request limit reached", "is_transient": True}}
OK = {"business_discovery": {"username": "b", "followers_count": 5, "media": {"data": []}}}


def source(answers, limiter):
    from app.monitoring import InstagramSource

    class Client:
        calls = 0

        def get(self, url, params=None):
            Client.calls += 1
            return answers.pop(0)

    src = InstagramSource("1", "TOKEN", client=Client())
    src.limiter = limiter
    return src, Client


class TestLimiter(unittest.TestCase):
    def test_blocks_backs_off_and_sends_nothing_while_blocked(self):
        from app.monitoring import IgLimiter, IgRateLimited

        clock = Clock()
        lim = IgLimiter(clock=clock, sleep=lambda s: None)
        src, client = source([Resp(403, LIMIT, {"x-app-usage": '{"call_count":100,"total_cputime":0,"total_time":92}'}),
                              Resp(403, LIMIT), Resp(200, OK, {"x-app-usage": '{"call_count":40}'})], lim)
        with self.assertRaises(IgRateLimited):
            src.fetch("b")
        self.assertEqual(lim.percent(), 100)
        self.assertEqual(lim.blocked_until - clock.t, 60)  # 1st back-off: 1 min
        with self.assertRaises(IgRateLimited):
            src.fetch("b")  # blocked: no request at all
        self.assertEqual(client.calls, 1)
        clock.t += 61
        with self.assertRaises(IgRateLimited):
            src.fetch("b")
        self.assertEqual(lim.blocked_until - clock.t, 120)  # 2nd: 2 min (exponential)
        clock.t += 121
        src.fetch("b")
        self.assertEqual((lim.strikes, lim.percent(), lim.status()["cheklangan"]), (0, 40, False))  # success resets

    def test_meta_regain_time_and_slowdown(self):
        from app.monitoring import IgLimiter

        clock = Clock()
        lim = IgLimiter(clock=clock, sleep=lambda s: None)
        buc = json.dumps({"1784": [{"type": "instagram", "call_count": 100, "total_time": 30,
                                    "estimated_time_to_regain_access": 15}]})
        lim.after({"x-business-use-case-usage": buc}, True, "kod 4")
        self.assertEqual(lim.blocked_until - clock.t, 15 * 60)  # Meta's own time wins over 1 min
        lim2 = IgLimiter(clock=clock)
        lim2.after({"x-app-usage": '{"call_count":85}'}, False)
        self.assertEqual((lim2.slow_factor(), lim2.spacing()), (2.0, 3.0))  # above 80 %: the monitor waits 2x
        lim2.after({"x-app-usage": '{"call_count":20}'}, False)
        self.assertEqual((lim2.slow_factor(), lim2.spacing()), (1.0, 0.0))


class TestSourceState(unittest.TestCase):
    def setUp(self):
        from app.api import create_app

        self.tmp = tempfile.TemporaryDirectory()
        self.svc = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none").state.svc
        self.m = self.svc.get_monitor()
        self.m.registry.add("instagram", "b1", None, "test")

    def tearDown(self):
        self.tmp.cleanup()

    def row(self):
        return next(r for r in self.m.sources() if r["id"] == "ig-b1")

    def test_rate_limited_source_waits_and_is_cleared_after_success(self):
        from app.monitoring import IgRateLimited

        class Feed:
            platform = "instagram"
            channels = ["b1"]

            def __init__(self, err):
                self.err = err
                self.source = self

            def key(self, ch):
                return f"ig:{ch}"

            def fetch(self, ch, after=None, **kw):
                if self.err:
                    raise self.err
                return []

        counts = {k: 0 for k in ("yangi_postlar", "saralashdan_otdi", "tahlil", "bildirishnoma", "xato")}
        self.m._poll_channel(Feed(IgRateLimited("Instagram API chegarasi: 300 s dan keyin qayta urinadi", 0)), "b1",
                             counts, None)
        x = self.row()["xato"]
        self.assertEqual((x["tur"], x["daraja"], x["holat"]), ("chegara", "vaqtinchalik", "kutilmoqda (API chegarasi)"))
        self.assertEqual(x["qisqa"], "Instagram so'rov chegarasi — avtomatik qayta urinadi")
        self.assertTrue(x["vaqt"])
        self.assertEqual(counts["xato"], 0)  # not counted as an error
        self.m._poll_channel(Feed(None), "b1", counts, None)
        self.assertIsNone(self.row()["xato"])  # the next good check clears it

    def test_plain_labels(self):
        from app.monitoring import classify_error

        cases = {"SourceError: Instagram API xatosi 400: Error validating access token: Session has expired (kod 190)":
                 ("token", "admin"),
                 "IgNotBusiness: Akkaunt topilmadi yoki Business/Creator emas": ("topilmadi", "admin"),
                 "SourceError: Instagram API'ga ulanib bo'lmadi: ConnectError": ("tarmoq", "vaqtinchalik"),
                 "SourceError: Instagram API xatosi 403: (#4) Application request limit reached (kod 4)":
                 ("chegara", "vaqtinchalik")}
        for text, (kind, level) in cases.items():
            c = classify_error(text)
            self.assertEqual((c["tur"], c["daraja"]), (kind, level), text)

    def test_token_expiry(self):
        from app.monitoring import IgLimiter, InstagramSource

        def src_with(answer):
            class Client:
                def get(self, url, params=None):
                    assert url.endswith("/debug_token")
                    return answer

            s = InstagramSource("1", "TOKEN", client=Client())
            s.limiter = IgLimiter()
            return s

        soon = int(time.time()) + 3 * 86400
        self.m.platform_sources["instagram"] = src_with(Resp(200, {"data": {"is_valid": True, "expires_at": soon}}))
        row = self.m.check_token()
        self.assertTrue(row["ogohlantirish"])  # fewer than 7 days left
        self.assertAlmostEqual(row["qolgan_kun"], 3, delta=0.1)
        self.m.platform_sources["instagram"] = src_with(Resp(200, {"data": {"is_valid": True, "expires_at": 0}}))
        row = self.m.check_token()
        self.assertEqual((row["muddatsiz"], row["ogohlantirish"]), (True, False))
        self.m.platform_sources["instagram"] = src_with(Resp(400, {"error": {"code": 190, "message": "expired"}}))
        row = self.m.check_token()
        self.assertEqual((row["yaroqli"], row["ogohlantirish"]), (False, True))
        self.assertEqual(self.m.status["ig_token"], row)


class TestProfileCache(unittest.TestCase):
    def test_no_request_within_6h_of_the_last_good_fetch(self):
        from tests.test_profile import FakeIg

        from app.api import create_app

        with tempfile.TemporaryDirectory() as d:
            svc = create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none").state.svc
            m = svc.get_monitor()
            ig = FakeIg()
            m.platform_sources["instagram"] = ig
            m.registry.add("instagram", "b1", None, "test")
            from app.profile import remote

            item = m.registry.get("ig-b1")
            remote(m, item)

            def down(*a, **k):
                raise RuntimeError("limit")

            ig.profile = down
            remote(m, item, refresh=True)  # failed: the last good data kept
            calls = []
            ig.profile = lambda *a, **k: calls.append(1) or {"profil": {}, "postlar": []}
            out = remote(m, item)  # opened again: not asked (6 h from the last good fetch)
            self.assertEqual(calls, [])
            self.assertEqual(out["profil"]["followers_count"], 120000)


if __name__ == "__main__":
    unittest.main()


class TestBackoffFix(unittest.TestCase):
    """A live answer lifts the backoff; only real rate-limit codes start one; the state survives a restart without an
    expired backoff; every request is in the log; the source's check time moves even without new posts."""

    def test_success_lifts_an_active_backoff_under_80(self):
        from app.monitoring import IgLimiter, IgRateLimited

        clock = Clock()
        lim = IgLimiter(clock=clock, sleep=lambda s: None)
        lim.after({"x-app-usage": '{"call_count":30}'}, True, "kod 4")
        self.assertTrue(lim.status()["cheklangan"])
        with self.assertRaises(IgRateLimited):
            lim.before()
        # another path (e.g. adding a source) gets a live answer while the backoff runs: it is lifted at once
        lim.after({"x-app-usage": '{"call_count":30}'}, False)
        self.assertFalse(lim.status()["cheklangan"])
        lim.before()  # no exception: the monitor sends again

    def test_success_above_80_keeps_the_backoff(self):
        from app.monitoring import IgLimiter

        clock = Clock()
        lim = IgLimiter(clock=clock, sleep=lambda s: None)
        lim.after({"x-app-usage": '{"call_count":85}'}, True, "kod 4")
        lim.after({"x-app-usage": '{"call_count":85}'}, False)
        self.assertTrue(lim.status()["cheklangan"])

    def test_only_rate_limit_codes_start_a_backoff(self):
        from app.monitoring import IgLimiter, SourceError

        for code, blocked in ((190, False), (100, False), (4, True), (17, True), (32, True), (613, True)):
            lim = IgLimiter(clock=Clock(), sleep=lambda s: None)
            src, _ = source([Resp(400, {"error": {"code": code, "message": "x"}})], lim)
            with self.assertRaises(SourceError):
                src.fetch("b")
            self.assertEqual(lim.status()["cheklangan"], blocked, code)

    def test_restart_drops_an_expired_backoff_keeps_an_active_one(self):
        from app.monitoring import IgLimiter

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ig_cheklov.json"
            clock = Clock()
            a = IgLimiter(clock=clock)
            a.attach(p)
            a.after({}, True, "kod 4")  # 60 s backoff, saved
            b = IgLimiter(clock=clock)
            b.attach(p)  # restart within the backoff: kept (a restart must not burn the quota again)
            self.assertTrue(b.status()["cheklangan"])
            clock.t += 3600
            c = IgLimiter(clock=clock)
            found = c.attach(p)  # restart after it expired: dropped
            self.assertTrue(found["eskirgan_ochirildi"])
            self.assertEqual((c.status()["cheklangan"], c.strikes), (False, 0))
            self.assertFalse(json.loads(p.read_text())["blocked_until"])

    def test_request_log_and_reset(self):
        from app.monitoring import IgLimiter, IgRateLimited

        clock = Clock()
        lim = IgLimiter(clock=clock, sleep=lambda s: None)
        src, _ = source([Resp(403, LIMIT), Resp(200, OK)], lim)
        with self.assertRaises(IgRateLimited):
            src.fetch("b")
        with self.assertRaises(IgRateLimited):
            src.fetch("b")  # not sent: logged as such
        log = lim.status()["oxirgi_sorovlar"]
        self.assertEqual([x["natija"] for x in log], ["yuborilmadi: cheklov kutilmoqda", "cheklov"])
        self.assertEqual(log[1]["yol"], "business_discovery(b).username")
        self.assertNotIn("TOKEN", json.dumps(log))
        before = lim.reset()
        self.assertGreater(before["blocked_until"], 0)
        src.fetch("b")
        self.assertEqual(lim.status()["oxirgi_sorovlar"][0]["natija"], "ok")


class TestCheckedWithoutNewPosts(TestSourceState):
    def test_check_time_moves_without_new_posts(self):
        import datetime as dt

        class Feed:
            platform = "instagram"
            channels = ["b1"]
            source = None

            def key(self, ch):
                return f"ig:{ch}"

            def fetch(self, ch, after=None, **kw):
                return []  # nothing new

        f = Feed()
        f.source = f
        old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat(timespec="seconds")
        items = self.m.registry._read()
        items[0].update({"oxirgi_tekshiruv": old, "oxirgi_xato": f"{old} IgRateLimited: Instagram API chegarasi"})
        self.m.registry._write(items)
        counts = {k: 0 for k in ("yangi_postlar", "saralashdan_otdi", "tahlil", "bildirishnoma", "xato")}
        self.m._poll_channel(f, "b1", counts, None)
        row = self.row()
        self.assertGreater(row["oxirgi_tekshiruv"], old)
        self.assertIsNone(row["xato"])  # "Kutilmoqda (API)" -> "Kuzatilmoqda"
        self.assertEqual(counts["yangi_postlar"], 0)


class TestResetApi(TestSourceState):
    def test_reset_is_audited(self):
        from fastapi.testclient import TestClient

        from app.monitoring import IG_LIMITER

        IG_LIMITER.after({}, True, "kod 4")
        r = TestClient(self.svc_app()).post("/api/monitoring/ig-cheklov/tiklash", headers={"X-Admin-Ism": "Ali"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["cheklangan"])
        rows = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((rows[-1]["amal"], rows[-1]["kim"]), ("ig_cheklov_tiklandi", "Ali"))
        self.assertGreater(rows[-1]["oldin"]["urinishlar"], 0)

    def svc_app(self):
        from app.api import create_app

        app = create_app(data_dir=self.svc.data_dir, model_path="", llm_mode="none")
        app.state.svc.monitor = self.m
        return app
