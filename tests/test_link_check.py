"""Link check (app/link_check.py): link types, N limits, a failing post in a batch, Instagram errors, the cache, and
that nothing goes to the monitor (no source added, no alert)."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


class TestDetect(unittest.TestCase):
    def test_every_type(self):
        from app.link_check import detect

        cases = {
            "https://t.me/kun_uz/23082": ("tg_post", {"kanal": "kun_uz", "post_id": 23082}),
            "t.me/s/kun_uz/5": ("tg_post", {"kanal": "kun_uz", "post_id": 5}),
            "https://t.me/kun_uz": ("tg_kanal", {"kanal": "kun_uz"}),
            "@kun_uz": ("tg_kanal", {"kanal": "kun_uz"}),
            "https://www.instagram.com/alifshop.uz/": ("ig_akkaunt", {"username": "alifshop.uz"}),
            "instagram.com/Uzum.Market": ("ig_akkaunt", {"username": "uzum.market"}),
            "https://www.instagram.com/reel/Dfl17a3Bmbd/": ("ig_post", {"username": None, "shortcode": "Dfl17a3Bmbd"}),
            "https://www.instagram.com/alifshop.uz/p/Dfl17a3Bmbd/?igsh=abc": (
                "ig_post", {"username": "alifshop.uz", "shortcode": "Dfl17a3Bmbd"}),
        }
        for link, (tur, fields) in cases.items():
            d = detect(link)
            self.assertEqual(d["tur"], tur, link)
            for k, v in fields.items():
                self.assertEqual(d[k], v, link)

    def test_unknown_links(self):
        from app.link_check import LinkError, detect

        for bad in ("", "https://google.com", "https://www.instagram.com/explore/", "t.me/ab", "salom"):
            with self.assertRaises(LinkError, msg=bad):
                detect(bad)

    def test_n_limits(self):
        from app.link_check import N_DEFAULT, clamp_n

        self.assertEqual([clamp_n(x) for x in (5, 30, 31, 100, 0, -3, "x", None)], [5, 30, 30, 30, 1, 1, N_DEFAULT, N_DEFAULT])


def tg_posts(n, kanal="savdo_demo"):
    texts = ["DemoBet: birinchi depozitga 500% bonus! Promokod SPORT500", "Ertaga havo bulutli bo'ladi.",
             "Yangi kurtkalar: narxi 450 000 so'm, buyurtma +998 71 200 00 00", "Kredit 0%! Buyurtma bering"]
    return [{"kanal": kanal, "id": i, "sana": f"2026-12-0{(i % 3) + 1}T10:00:00+00:00", "matn": texts[i % 4],
             "havola": f"https://t.me/{kanal}/{i}"} for i in range(1, n + 1)]


class FakeTg:
    name = "fake_tg"

    def __init__(self, posts, fail_ids=()):
        self.posts, self.fail_ids, self.fetched = posts, set(fail_ids), 0

    def fetch(self, channel, after_id):
        self.fetched += 1
        return [dict(p) for p in self.posts]

    def load_media(self, post):
        if post["id"] in self.fail_ids:
            raise ConnectionError("video yuklanmadi: ulanish uzildi")


class FakeIg:
    name = "fake_ig"

    def __init__(self, posts=None, error=None, by_account=None):
        """by_account: {username: posts | Exception}, for the lookup among the monitored accounts."""
        self.posts, self.error, self.limit = posts or [], error, None
        self.by_account, self.asked = by_account, []

    def fetch(self, username, after_id=None):
        self.asked.append(username)
        if self.by_account is not None:
            got = self.by_account.get(username, [])
            if isinstance(got, Exception):
                raise got
            return [dict(p) for p in got]
        if self.error:
            raise self.error
        return [dict(p) for p in self.posts]

    def load_media(self, post):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        from app.api import create_app

        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        self.svc = self.app.state.svc

    def tearDown(self):
        self.tmp.cleanup()

    def checker(self, tg=None, ig=None):
        from app.link_check import LinkChecker

        c = LinkChecker(self.svc, Path(self.tmp.name) / "api" / "tekshiruvlar",
                        ig_source_factory=(lambda limit: ig) if ig else None,
                        tg_source_factory=(lambda limit: tg) if tg else None)
        self.svc._link_checker = c
        return c

    def wait(self, c, cid):
        for _ in range(400):
            r = c.get(cid)
            if r and r.get("holat") in ("tayyor", "xato"):
                return r
            time.sleep(0.05)
        self.fail("tekshiruv tugamadi")


class TestBatch(Base):
    def test_batch_with_a_failing_post_and_nothing_in_the_monitor(self):
        tg = FakeTg(tg_posts(4), fail_ids={2})
        c = self.checker(tg=tg)
        job = c.start("https://t.me/savdo_demo", n=4)
        r = self.wait(c, job["id"])
        self.assertEqual(r["tur"], "tekshiruv")
        self.assertEqual(r["sanoqlar"]["xato"], 1)
        self.assertEqual(r["sanoqlar"]["tekshirildi"], 3)
        bad = next(x for x in r["postlar"] if x["post_id"] == "2")
        self.assertEqual(bad["holat"], "xato")
        self.assertIn("ulanish uzildi", bad["xato"])
        self.assertEqual(r["postlar"][-1]["holat"], "xato")  # errors last
        ads = [x for x in r["postlar"] if x.get("tur") == "reklama"]
        self.assertTrue(all(x["hisobot"] for x in ads))  # analysed, with a report
        self.assertTrue(any(x.get("tur") == "oddiy" and x["hisobot"] is None for x in r["postlar"]))
        # nothing in the monitor: no alert, no source in the registry
        mon = self.svc.get_monitor()
        self.assertEqual(mon.alerts()["jami"], 0)
        self.assertFalse(any(s["username"] == "savdo_demo" for s in (mon.registry.all() if mon.registry else [])))
        self.assertEqual(c.list()[0]["id"], r["id"])

    def test_cache_no_second_analysis(self):
        c = self.checker(tg=FakeTg(tg_posts(3)))
        self.wait(c, c.start("@savdo_demo", n=3)["id"])
        with mock.patch.object(self.svc, "analyze_text") as spy:
            r = self.wait(c, c.start("@savdo_demo", n=3)["id"])
            spy.assert_not_called()
        self.assertEqual(r["sanoqlar"]["keshdan"], 3)

    def test_n_takes_the_newest(self):
        tg = FakeTg(tg_posts(8))
        c = self.checker(tg=tg)
        r = self.wait(c, c.start("t.me/savdo_demo", n=5)["id"])
        self.assertEqual(len(r["postlar"]), 5)
        self.assertEqual(r["n"], 5)

    def test_source_type_from_the_registry(self):
        c = self.checker()
        self.assertEqual(c._source_kind("instagram", "brand.uz"), "bloger")  # not registered: a blogger
        reg = self.svc.get_monitor().registry
        reg.add("instagram", "brand.uz", None, "test", turi="brend")
        self.assertEqual(c._source_kind("instagram", "brand.uz"), "brend")

    def test_single_telegram_post_uses_the_existing_way(self):
        from app.link_check import LinkError

        with self.assertRaisesRegex(LinkError, "analyze/url"):
            self.checker().start("https://t.me/kun_uz/23082")


class TestInstagram(Base):
    def post(self, code, i=1):
        return {"platforma": "instagram", "kanal": "brand.uz", "id": str(i), "sana": "2026-12-01T10:00:00+0000",
                "matn": "Yangi kolleksiya, narxi 199 000 so'm", "havola": f"https://www.instagram.com/p/{code}/",
                "media_turi": "IMAGE", "material_turi": "post", "video_bor": False}

    def test_private_account(self):
        from app.link_check import IG_PRIVATE
        from app.monitoring import SourceError

        c = self.checker(ig=FakeIg(error=SourceError("Instagram API xatosi 400: Invalid user id (kod 110)")))
        r = self.wait(c, c.start("https://www.instagram.com/shaxsiy_odam/", n=10)["id"])
        self.assertEqual((r["holat"], r["xato"]), ("xato", IG_PRIVATE))
        self.assertIn("Video", r["xato"])

    def test_post_found_by_shortcode_with_the_account_field(self):
        c = self.checker(ig=FakeIg([self.post("AAAAA1", 1), self.post("BBBBB2", 2)]))
        r = self.wait(c, c.start("https://www.instagram.com/reel/BBBBB2/", akkaunt="@Brand.uz")["id"])
        self.assertEqual([x["post_id"] for x in r["postlar"]], ["2"])
        self.assertEqual(r["manba"], "brand.uz")

    def test_post_not_found_and_bad_account(self):
        from app.link_check import LinkError

        c = self.checker(ig=FakeIg([self.post("AAAAA1")]))
        r = self.wait(c, c.start("https://www.instagram.com/brand.uz/p/ZZZZZ9/")["id"])
        self.assertEqual(r["holat"], "xato")
        self.assertIn("topilmadi", r["xato"])
        self.assertIn("Video", r["xato"])
        with self.assertRaisesRegex(LinkError, "Akkaunt nomi noto'g'ri"):
            c.start("https://www.instagram.com/reel/ZZZZZ9/", akkaunt="yomon nom!")

    def test_post_without_account_found_among_monitored(self):
        from app.monitoring import SourceError

        reg = self.svc.get_monitor().registry
        for u in ("broken.uz", "other.uz", "brand.uz"):
            reg.add("instagram", u, None, "test")
        reg.update("ig-brand.uz", "test", faol=False)  # a paused source is still looked in (after the active ones)
        ig = FakeIg(by_account={"broken.uz": SourceError("Invalid user id (kod 110)"),
                                "other.uz": [self.post("AAAAA1", 1)],
                                "brand.uz": [self.post("AAAAA1", 1), self.post("BBBBB2", 2)]})
        c = self.checker(ig=ig)
        r = self.wait(c, c.start("https://www.instagram.com/reel/BBBBB2/")["id"])
        self.assertEqual(r["holat"], "tayyor", r.get("xato"))
        self.assertEqual(r["manba"], "brand.uz")  # a failing account does not stop the lookup
        self.assertEqual([x["post_id"] for x in r["postlar"]], ["2"])
        self.assertEqual(ig.asked, ["broken.uz", "other.uz", "brand.uz"])  # found posts are reused, not fetched again

    def test_post_without_account_not_monitored(self):
        from app.link_check import IG_POST_NOT_MONITORED

        c = self.checker(ig=FakeIg(by_account={}))
        r = self.wait(c, c.start("https://www.instagram.com/reel/ZZZZZ9/")["id"])
        self.assertEqual((r["holat"], r["xato"]), ("xato", IG_POST_NOT_MONITORED))
        self.assertIn("Akkaunt nomi", r["xato"])


class TestApi(Base):
    def test_endpoints(self):
        from fastapi.testclient import TestClient

        c = self.checker(tg=FakeTg(tg_posts(2)))
        api = TestClient(self.app)
        self.assertEqual(api.get("/api/links/detect", params={"havola": "@kun_uz"}).json()["tur"], "tg_kanal")
        self.assertEqual(api.get("/api/links/detect", params={"havola": "salom"}).status_code, 422)
        est = api.get("/api/links/estimate", params={"platforma": "instagram", "n": 10}).json()
        self.assertTrue(est["vaqt_s"] > 0 and est["narx_usd"] > 0)
        self.assertEqual(api.post("/api/links/check", json={"havola": "@savdo_demo", "n": 31}).status_code, 422)
        self.assertEqual(api.post("/api/links/check", json={"havola": "@savdo_demo", "n": 0}).status_code, 422)
        self.assertEqual(api.post("/api/links/check", json={"havola": "https://t.me/kun_uz/1"}).status_code, 422)
        r = api.post("/api/links/check", json={"havola": "@savdo_demo", "n": 2})
        self.assertEqual(r.status_code, 202)
        done = self.wait(c, r.json()["id"])
        got = api.get(f"/api/links/checks/{done['id']}").json()
        self.assertEqual((got["holat"], got["sanoqlar"]["tekshirildi"]), ("tayyor", 2))
        self.assertIn("Havola tekshiruvi", api.get(f"/api/links/checks/{done['id']}/html").text)
        self.assertEqual(api.get("/api/links/checks/ffffffffffff").status_code, 404)
        self.assertEqual(api.get("/api/links/checks").json()[0]["id"], done["id"])


if __name__ == "__main__":
    unittest.main()


class TestOwnProductNoHiddenAd(Base):
    """alifshop.uz (N=5): the brand was not in the registry -> "bloger"; the LLM called its own 11.11 reels a
    sponsorship of "Alif Shop" -> R-IDENT. The advertiser is the account owner: never R-IDENT, any source type."""

    def ig_post(self):
        return {"platforma": "instagram", "kanal": "brand.uz", "id": "1", "sana": "2026-11-11T06:31:05+0000",
                "matn": "11.11 aksiyasi! Smartfonlar 20% chegirma bilan, buyurtma Brand Shop ilovasida",
                "havola": "https://www.instagram.com/reel/AAAAA1/", "media_turi": "IMAGE", "material_turi": "post",
                "video_bor": False}

    def run_check(self, turi=None):
        from app.monitoring import Monitor
        from tests.test_post_turi import FakeBackend, answer

        llm = FakeBackend(answer(reklama_shakli="homiylik_integratsiya", reklama_beruvchi="Brand Shop (brand.uz)",
                                 dalil=["20% chegirma"], belgi_bor=False))
        c = self.checker(ig=FakeIg([self.ig_post()]))
        with mock.patch.object(Monitor, "_llm_backend", return_value=llm):
            r = self.wait(c, c.start("https://www.instagram.com/brand.uz/", n=5, turi=turi)["id"])
        row = r["postlar"][0]
        rep = self.svc.load(row["hisobot"])
        return r, row, {f["qoida_id"] for f in rep["topilmalar"]}

    def test_unregistered_brand_own_product_has_no_r_ident(self):
        r, row, ids = self.run_check()
        self.assertEqual(r["manba_turi"], "bloger")  # not registered, nothing chosen in the form
        self.assertEqual((row["tur"], row["reklama_shakli"]), ("reklama", "oz_mahsuloti"))
        self.assertNotIn("R-IDENT", ids)

    def test_brand_chosen_in_the_form(self):
        r, row, ids = self.run_check(turi="brend")
        self.assertEqual(r["manba_turi"], "brend")
        self.assertNotIn("R-IDENT", ids)

    def test_classifier_rule_any_source_type(self):
        from app.post_turi import classify, ident_applies
        from tests.test_post_turi import FakeBackend, answer

        b = FakeBackend(answer(reklama_shakli="homiylik_integratsiya", reklama_beruvchi="Alif Shop",
                               dalil=["20% chegirma"]))
        for kind in ("bloger", "ommaviy_kanal", "brend"):
            t = classify(b, kind, "11.11: 20% chegirma, buyurtma ilovada", own=["alifshop.uz", "Alif Shop — Original"])
            self.assertEqual((t["reklama_shakli"], t["llm_reklama_shakli"]), ("oz_mahsuloti", "homiylik_integratsiya"))
            self.assertFalse(ident_applies(kind, t))
        # another brand on a blogger's page stays a sponsorship
        t = classify(FakeBackend(answer(reklama_shakli="homiylik_integratsiya", reklama_beruvchi="Mega Shop",
                                        dalil=["20% chegirma"])), "bloger", "20% chegirma", own=["n1zamoff"])
        self.assertEqual(t["reklama_shakli"], "homiylik_integratsiya")
        self.assertTrue(ident_applies("bloger", t))

    def test_form_type_validated_and_registry_type_in_detect(self):
        from fastapi.testclient import TestClient

        from app.link_check import LinkError

        with self.assertRaises(LinkError):
            self.checker().start("@savdo_demo", turi="kanal")
        self.svc.get_monitor().registry.add("instagram", "brand.uz", None, "test", turi="brend")
        api = TestClient(self.app)
        d = api.get("/api/links/detect", params={"havola": "https://www.instagram.com/brand.uz/"}).json()
        self.assertEqual(d["registr_turi"], "brend")
        self.assertIsNone(api.get("/api/links/detect", params={"havola": "@yangi_kanal"}).json()["registr_turi"])
        self.assertEqual(api.post("/api/links/check", json={"havola": "@yangi_kanal", "turi": "x"}).status_code, 422)


class TestAnalyzeInstagramPost(Base):
    """POST /api/analyze/url with an Instagram link: the post is found by shortcode among the account's media."""

    POST = {"platforma": "instagram", "kanal": "casino_uz", "id": "1", "sana": "2026-12-01T10:00:00+0000",
            "matn": "1WIN onlayn kazino! Birinchi depozitga 500% bonus. Promokod WIN500",
            "havola": "https://www.instagram.com/reel/DX0uISSxAoF/", "media_turi": "VIDEO", "media_url": None}

    def api(self, ig):
        from fastapi.testclient import TestClient

        self.checker(ig=ig)
        return TestClient(self.app)

    def test_reel_found_by_account_and_checked(self):
        api = self.api(FakeIg([dict(self.POST, id="2", havola="https://www.instagram.com/p/OTHER1/"), self.POST]))
        r = api.post("/api/analyze/url", json={"havola": "https://www.instagram.com/reel/DX0uISSxAoF/",
                                               "akkaunt": "@Casino_UZ"})
        self.assertEqual(r.status_code, 200, r.text)
        rep = r.json()
        self.assertEqual(rep["daraja"], "QIZIL")
        self.assertEqual(rep["dalil"]["platforma"], "instagram")

    def test_reel_without_account_found_among_monitored(self):
        self.svc.get_monitor().registry.add("instagram", "casino_uz", None, "test")
        ig = FakeIg(by_account={"casino_uz": [self.POST]})
        api = self.api(ig)
        r = api.post("/api/analyze/url", json={"havola": "https://www.instagram.com/reel/DX0uISSxAoF/"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["daraja"], "QIZIL")
        self.assertEqual(ig.asked, ["casino_uz"])

    def test_errors_are_short_and_helpful(self):
        from app.monitoring import SourceError

        reel = "https://www.instagram.com/reel/DX0uISSxAoF/"
        api = self.api(FakeIg([self.POST]))
        r = api.post("/api/analyze/url", json={"havola": reel})  # no account and nothing monitored
        self.assertEqual(r.status_code, 422)
        self.assertIn("Akkaunt nomi", r.json()["detail"])
        api = self.api(FakeIg([]))
        self.assertEqual(api.post("/api/analyze/url", json={"havola": reel, "akkaunt": "x_uz"}).status_code, 404)
        api = self.api(FakeIg(error=SourceError("Instagram API xatosi 400: Invalid user id (kod 110)")))
        r = api.post("/api/analyze/url", json={"havola": reel, "akkaunt": "texnomart.uz"})
        self.assertEqual(r.status_code, 502)
        self.assertIn("Business yoki Creator", r.json()["detail"])


class TestAnalysisKind(Base):
    """What was analysed: the whole video, or (Instagram gave no file) only the caption and the cover."""

    REEL = {"platforma": "instagram", "kanal": "casino_uz", "id": "1", "sana": "2026-12-01T10:00:00+0000",
            "matn": "1WIN onlayn kazino! Birinchi depozitga 500% bonus. Promokod WIN500",
            "havola": "https://www.instagram.com/reel/DX0uISSxAoF/", "media_turi": "VIDEO", "material_turi": "reels",
            "media_url": None, "thumbnail_url": None, "video_bor": True}

    def ig(self):
        from app.monitoring import load_ig_media

        class Ig(FakeIg):
            def load_media(self, post):  # the real rule: no media_url, so no video file
                load_ig_media(post, lambda url: None)

        return Ig([dict(self.REEL)])

    def test_single_post_api_gave_no_file(self):
        from fastapi.testclient import TestClient

        self.checker(ig=self.ig())
        r = TestClient(self.app).post("/api/analyze/url", json={"havola": self.REEL["havola"], "akkaunt": "casino_uz"})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()["dalil"]
        self.assertEqual(d["video_sabab"], "api_bermadi")
        self.assertIn("Instagram API video faylini bermadi", d["video_qolda"])

    def test_link_check_row_kind(self):
        c = self.checker(ig=self.ig())
        r = self.wait(c, c.start(self.REEL["havola"], akkaunt="casino_uz")["id"])
        row = r["postlar"][0]
        self.assertEqual(row["tahlil_turi"], "matn_muqova")
        if row.get("hisobot"):
            self.assertEqual(self.svc.load(row["hisobot"])["dalil"]["video_sabab"], "api_bermadi")

    def test_kind_from_post_and_report_and_old_rows(self):
        from app.bulk_results import analysis_kind

        self.assertEqual(analysis_kind({"video": b"x"}), "video")
        self.assertEqual(analysis_kind({"video_qolda": True, "rasm": b"x"}), "matn_muqova")
        self.assertEqual(analysis_kind({"rasm": b"x"}), "rasm")
        self.assertEqual(analysis_kind({}), "matn")
        self.assertEqual(analysis_kind(report={"kirish_turi": "video", "dalil": {}}), "video")
        self.assertEqual(analysis_kind(report={"kirish_turi": "havola", "dalil": {"video_qolda": "x", "fayl": "a"}}),
                         "matn_muqova")
        rep = self.svc.analyze_text("Narxi 100 000 so'm, buyurtma bering", kirish_turi="havola")
        c = self.checker(tg=FakeTg(tg_posts(1)))
        c._save({"id": "abcdefabcdef", "tur": "tekshiruv", "postlar": [{"post_id": "1", "hisobot": rep["id"]}]})
        self.assertEqual(c.get("abcdefabcdef")["postlar"][0]["tahlil_turi"], "matn")  # a row stored before the field


class TestClassifiedOnly(Base):
    """A post classified "oddiy" was not fully analysed: its row says so (not "to'liq video")."""

    def test_whole_video_speech_for_the_classification(self):
        from app.post_turi import TRANSCRIPT_S

        self.assertGreaterEqual(TRANSCRIPT_S, 180)  # an ad at 0:45 of a reel is heard (was 30 s)

    def test_oddiy_row_is_classification_only(self):
        c = self.checker(tg=FakeTg(tg_posts(4)))
        r = self.wait(c, c.start("https://t.me/savdo_demo", n=4)["id"])
        for row in r["postlar"]:
            if row.get("tur") == "oddiy":
                self.assertEqual(row["tahlil_turi"], "tasnif")
            elif row.get("hisobot"):
                self.assertNotEqual(row["tahlil_turi"], "tasnif")

    def test_stored_rows_fixed_on_read(self):
        from app.bulk_results import analysis_kind, with_analysis_kind

        self.assertEqual(analysis_kind({"video": b"x"}, analysed=False), "tasnif")
        self.assertEqual(analysis_kind({"video_qolda": True}, analysed=False), "matn_muqova")
        rows = [{"tur": "oddiy", "hisobot": None, "tahlil_turi": "video"}]
        self.assertEqual(with_analysis_kind(self.svc, rows)[0]["tahlil_turi"], "tasnif")
