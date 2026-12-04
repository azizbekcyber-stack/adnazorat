"""Telegram channel monitor (app/monitoring.py): filter, no repeated analysis, demo mode, the inspector queue API."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
POSTS = [
    {"kanal": "demo_kanal", "kanal_nomi": "Demo kanal", "matn": "Ertaga havo bulutli, harorat +5 darajagacha pasayadi."},
    {"kanal": "demo_kanal", "matn": "DemoBet: sport stavkalari! Birinchi depozitga 500% bonus! Promokod SPORT500"},
    {"kanal": "demo_kanal", "matn": "Yangi kurtkalar keldi. Narxi 450 000 so'm. Tel: +998 71 200 00 00"},
    {"kanal": "demo_kanal", "matn": "Kredit 0% kartangizga 5 daqiqada, eng past foiz faqat bizda! Buyurtma bering"},
]


class TestTriage(unittest.TestCase):
    def test_ad_passes_with_reasons(self):
        from app.monitoring import triage

        ok, reasons = triage("Chegirma 30%! Promokod KUZ30, buyurtma: t.me/shop_bot")
        self.assertTrue(ok)
        text = " ".join(reasons)
        for part in ("chegirma", "promokod", "buyurtma", "havola"):
            self.assertIn(part, text)

    def test_russian_and_phone(self):
        from app.monitoring import triage

        ok, reasons = triage("Скидка на все смартфоны! Звоните +998 90 123 45 67")
        self.assertTrue(ok)
        self.assertIn("telefon raqami", reasons)
        self.assertTrue(any("скидк" in r for r in reasons))

    def test_news_is_dropped_with_reason(self):
        from app.monitoring import triage

        ok, reasons = triage("Toshkentda ertaga havo bulutli bo'ladi, harorat +5 darajagacha pasayadi.")
        self.assertFalse(ok)
        self.assertIn("tijoriy belgi yo'q", reasons[0])

    def test_percent_needs_a_number(self):
        from app.monitoring import triage

        self.assertFalse(triage("Saylovda ishtirok foizi yuqori bo'ldi")[0])
        self.assertTrue(triage("Hamma narsaga 20 % arzon")[0])

    def test_media_without_text_goes_to_ocr(self):
        from app.monitoring import triage

        ok, reasons = triage("", has_image=True)
        self.assertTrue(ok)
        self.assertIn("matnsiz rasm", reasons[0])
        self.assertFalse(triage("")[0])


class FakeSource:
    """Returns every post on every fetch (ignores after_id): the monitor itself must skip the seen ones."""
    name = "fake"

    def __init__(self, posts):
        self.posts = posts
        self.calls = 0

    def fetch(self, channel, after_id):
        self.calls += 1
        return [dict(p, id=i, kanal=channel, sana="2026-01-15T10:00:00+00:00", havola=f"https://t.me/{channel}/{i}")
                for i, p in enumerate(self.posts, 1)]

    def load_media(self, post):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        from app.api import create_app

        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        self.svc = self.app.state.svc
        self.mdir = Path(self.tmp.name) / "api" / "monitoring"

    def tearDown(self):
        self.tmp.cleanup()

    def monitor(self, source, channels=("demo_kanal",)):
        from app.monitoring import Monitor

        return Monitor(self.svc, self.mdir, channels=list(channels), source=source)


class TestNoRepeat(Base):
    def test_seen_posts_are_not_analysed_again(self):
        src = FakeSource(POSTS)
        m = self.monitor(src)
        with mock.patch.object(self.svc, "analyze_text", wraps=self.svc.analyze_text) as spy:
            c1 = m.poll_once()
            c2 = m.poll_once()
            self.assertEqual(c1["yangi_postlar"], 4)
            self.assertEqual(c1["saralashdan_otdi"], 3)  # the weather post is dropped by the filter
            self.assertEqual(spy.call_count, 3)
            self.assertEqual(c2["yangi_postlar"], 0)
            # a restart (new monitor, same folder) remembers the seen ids
            c3 = self.monitor(src).poll_once()
            self.assertEqual(c3["yangi_postlar"], 0)
            self.assertEqual(spy.call_count, 3)
        rows = [json.loads(x) for x in (self.mdir / "postlar.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 4)
        dropped = next(r for r in rows if r["id"] == 1)
        self.assertFalse(dropped["saralash"]["otdi"])
        self.assertIsNone(dropped["hisobot"])
        passed = next(r for r in rows if r["id"] == 2)
        self.assertTrue(passed["saralash"]["otdi"])
        self.assertEqual(passed["daraja"], "QIZIL")


class TestUnsupportedMedia(Base):
    def test_web_preview_media_is_logged_with_its_reason(self):
        src = FakeSource([{"matn": "", "media_korinmaydi": True}])
        self.monitor(src).poll_once()
        row = json.loads((self.mdir / "postlar.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertFalse(row["saralash"]["otdi"])
        self.assertIn("Telethon", row["saralash"]["sabablar"][0])


class TestDemoAndQueue(Base):
    def setUp(self):
        super().setUp()
        from app.monitoring import DemoSource

        self.demo = Path(self.tmp.name) / "kanal"
        self.demo.mkdir()
        (self.demo / "postlar.json").write_text(json.dumps(POSTS, ensure_ascii=False), encoding="utf-8")
        self.src = DemoSource(self.demo)

    def test_demo_gives_one_new_post_per_poll(self):
        m = self.monitor(self.src, self.src.channels())
        got = [m.poll_once()["yangi_postlar"] for _ in range(6)]
        self.assertEqual(got, [1, 1, 1, 1, 0, 0])
        self.assertEqual(m.seen["demo_kanal"], [1, 2, 3, 4])
        self.assertEqual(m.source_row("demo_kanal")["nomi"], "Demo kanal")

    def test_queue_api(self):
        from fastapi.testclient import TestClient

        self.svc.monitor = self.monitor(self.src, self.src.channels())
        c = TestClient(self.app)
        for _ in range(4):
            self.assertEqual(c.post("/api/monitoring/poll").status_code, 200)
        q = c.get("/api/monitoring/alerts").json()
        levels = [r["daraja"] for r in q["bildirishnomalar"]]
        self.assertTrue(levels, "kamida bitta bildirishnoma bo'lishi kerak")
        self.assertEqual(levels[0], "QIZIL")  # QIZIL first
        self.assertEqual(levels, sorted(levels, key={"QIZIL": 0, "SARIQ": 1}.get))
        self.assertNotIn("YASHIL", levels)
        r = q["bildirishnomalar"][0]
        for key in ("manba", "material", "post_sanasi", "topilmalar", "hisobot_id", "saralash", "sarlavha"):
            self.assertIn(key, r)
        self.assertEqual(r["manba"]["platforma"], "telegram")
        self.assertTrue(r["material"]["havola"].startswith("https://t.me/demo_kanal/"))
        self.assertEqual(q["oqilmagan"], q["jami"])
        # status: yangi -> korilmoqda (ko'rildi) -> tasdiqlangan
        aid = r["id"]
        a = c.post(f"/api/monitoring/alerts/{aid}", json={"holat": "korilmoqda"}).json()
        self.assertEqual((a["holat"], a["oqilgan"]), ("korilmoqda", True))
        a = c.post(f"/api/monitoring/alerts/{aid}", json={"holat": "tasdiqlangan", "izoh": "dalil saqlandi"}).json()
        self.assertEqual((a["holat"], a["izoh"]), ("tasdiqlangan", "dalil saqlandi"))
        self.assertEqual(c.get(f"/api/monitoring/alerts/{aid}").json()["hisobot"]["id"], r["hisobot_id"])
        self.assertEqual(c.post(f"/api/monitoring/alerts/{aid}", json={"holat": "boshqa"}).status_code, 422)
        self.assertEqual(c.get("/api/monitoring/alerts/000000000000").status_code, 404)
        self.assertEqual(len(c.get("/api/monitoring/alerts?holat=faol").json()["bildirishnomalar"]), q["jami"] - 1)
        src = c.get("/api/monitoring/sources").json()
        self.assertEqual(src[0]["id"], "tg-demo_kanal")
        self.assertEqual(src[0]["qoidabuzarlik"], 1)  # only the confirmed one is a "qoidabuzarlik"
        self.assertEqual(src[0]["ochiq"], q["jami"] - 1)  # the others wait for the inspector
        self.assertEqual(c.get("/api/monitoring/status").json()["manba"], "demo")


class TestSourceChoice(Base):
    def test_without_telethon_login_the_web_preview_is_used(self):
        from app.monitoring import Monitor

        env = {k: "" for k in ("TG_API_ID", "TG_API_HASH", "DEMO_KANAL", "TG_SESSION")}
        with mock.patch.dict(os.environ, env):
            m = Monitor(self.svc, self.mdir, channels=["savdo_demo"])
        self.assertEqual(m.source.name, "web")
        self.assertIn("t.me/s/", m.source_note)

    def test_missing_session_file(self):
        from app.monitoring import Monitor

        env = {"TG_API_ID": "12345", "TG_API_HASH": "x" * 32, "DEMO_KANAL": "",
               "TG_SESSION": str(Path(self.tmp.name) / "yoq")}
        with mock.patch.dict(os.environ, env):
            m = Monitor(self.svc, self.mdir, channels=["savdo_demo"])
        self.assertEqual(m.source.name, "web")
        self.assertIn("sessiya", m.source_note)

    def test_demo_folder_from_env(self):
        from app.monitoring import Monitor

        with mock.patch.dict(os.environ, {"DEMO_KANAL": "data/demo/kanal"}):
            m = Monitor(self.svc, self.mdir)
        self.assertEqual(m.source.name, "demo")
        self.assertEqual(m.channels, ["demo_kanal"])

    def test_channels_from_env(self):
        from app.monitoring import channels_from_env

        with mock.patch.dict(os.environ, {"TG_KANALLAR": "@savdo_demo, https://t.me/bozor_demo  yangilik_demo,bad name!"}):
            self.assertEqual(channels_from_env(), ["savdo_demo", "bozor_demo", "yangilik_demo"])


class TestAlertsReadOnce(Base):
    """T4 (docs/17): the alert list reads the alert files once (before: once more for every alert)."""

    def test_alert_files_read_once_and_repeat_counts_stay(self):
        import datetime as dt

        m = self.monitor(FakeSource(POSTS))
        m.poll_once()
        first = sorted((m.dir / "alerts").glob("*.json"))[0]  # one alert five minutes earlier: a repeat follows
        a = json.loads(first.read_text(encoding="utf-8"))
        a["yaratilgan"] = (dt.datetime.fromisoformat(a["yaratilgan"]) - dt.timedelta(minutes=5)).isoformat()
        first.write_text(json.dumps(a), encoding="utf-8")
        single = {a["id"]: m.alert(a["id"])["takroriy"] for a in m._alerts_raw()}  # the one-alert path
        self.assertGreaterEqual(len(single), 2)
        self.assertGreater(max(single.values()), 0)  # the same channel again: a repeat count
        with mock.patch.object(m, "_alerts_raw", wraps=m._alerts_raw) as reads:
            rows = m.alerts()["bildirishnomalar"]
        self.assertEqual(reads.call_count, 1)
        self.assertEqual({r["id"]: r["takroriy"] for r in rows}, single)


class TestAlertNullLists(Base):
    """A rule-made / older alert stored its classification lists as null: the card got null.length -> white page."""

    def test_null_classification_lists_read_as_lists(self):
        m = self.monitor(FakeSource(POSTS))
        m.poll_once()
        p = sorted((m.dir / "alerts").glob("*.json"))[0]
        a = json.loads(p.read_text(encoding="utf-8"))
        a["tasnif"] = {"turi": "reklama", "dalil": None, "belgilar": None, "tijoriy_dalil": None, "brend_qoidasi": "x"}
        p.write_text(json.dumps(a), encoding="utf-8")
        t = m.alert(a["id"])["tasnif"]
        self.assertEqual((t["dalil"], t["belgilar"], t["tijoriy_dalil"]), ([], [], []))
        self.assertEqual(t["brend_qoidasi"], "x")  # the other stored keys stay

    def test_new_alert_card_has_lists(self):
        from app.monitoring import _tasnif_card

        t = _tasnif_card({"turi": "reklama", "dalil": None})
        self.assertEqual((t["dalil"], t["belgilar"], t["tijoriy_dalil"]), ([], [], []))

class TestStateChangeAudited(Base):
    """An inspector's confirm / reject goes to the audit log (who, IP, before -> after); marking read does not."""

    def test_confirm_written_to_audit(self):
        m = self.monitor(FakeSource(POSTS))
        m.poll_once()
        aid = m._alerts_raw()[0]["id"]
        m.update(aid, oqilgan=True, who="Ali", ip="10.0.0.5")
        m.update(aid, holat="tasdiqlangan", who="Ali", ip="10.0.0.5")
        rows = [json.loads(x) for x in (m.dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        rows = [r for r in rows if r["manba"] == f"bildirishnoma/{aid}"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["kim"], rows[0]["ip"], rows[0]["amal"]), ("Ali", "10.0.0.5", "holat_ozgardi"))
        self.assertEqual((rows[0]["oldin"]["holat"], rows[0]["keyin"]["holat"]), ("yangi", "tasdiqlangan"))

class TestViews(unittest.TestCase):
    def test_views(self):
        from app.monitoring import _views

        self.assertEqual([_views("12.4K"), _views("1.2M"), _views(530), _views(""), _views("abc")],
                         [12400, 1200000, 530, None, None])


if __name__ == "__main__":
    unittest.main()


TOKEN = "IGQVJtest_token_secret_123"
GRAPH = {"business_discovery": {"username": "demo_brend", "name": "Demo brend", "followers_count": 54321, "media": {
    "data": [
        {"id": "3", "caption": "Kazino bonus 300%", "media_type": "IMAGE", "media_product_type": "FEED",
         "media_url": "https://cdn.example/3.jpg", "permalink": "https://www.instagram.com/p/C3/",
         "timestamp": "2026-01-15T10:03:00+0000"},
        {"id": "2", "caption": "Chegirma -70%", "media_type": "VIDEO", "media_product_type": "REELS",
         "thumbnail_url": "https://cdn.example/2_thumb.jpg", "permalink": "https://www.instagram.com/reel/C2/",
         "timestamp": "2026-01-15T10:02:00+0000"},
        {"id": "1", "caption": "Promokod", "media_type": "VIDEO", "media_product_type": "REELS",
         "media_url": "https://cdn.example/1.mp4", "thumbnail_url": "https://cdn.example/1_thumb.jpg",
         "permalink": "https://www.instagram.com/reel/C1/", "timestamp": "2026-01-15T10:01:00+0000"},
    ]}}}


def graph_client(status=200, body=None, fail=False):
    import httpx

    seen = []

    def handler(request):
        seen.append(request)
        if fail:
            raise httpx.ConnectError(f"no route {request.url}")
        if request.url.host == "graph.facebook.com":
            return httpx.Response(status, json=body if body is not None else GRAPH)
        return httpx.Response(200, content=b"\x89PNG\r\n\x1a\n" + request.url.path.encode())

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


class TestInstagramApi(unittest.TestCase):
    def test_business_discovery_request_and_parse(self):
        from app.monitoring import InstagramSource

        client, seen = graph_client()
        src = InstagramSource("17841400000000000", TOKEN, limit=5, version="v21.0", client=client)
        posts = src.fetch("demo_brend")
        req = seen[0]
        self.assertEqual(req.url.path, "/v21.0/17841400000000000")
        fields = req.url.params["fields"]
        self.assertTrue(fields.startswith("business_discovery.username(demo_brend){"))
        for f in ("media_url", "thumbnail_url", "permalink", "timestamp", "media_product_type"):
            self.assertIn(f, fields)
        self.assertEqual([p["id"] for p in posts], ["1", "2", "3"])  # oldest first
        self.assertEqual(posts[0]["material_turi"], "reels")
        self.assertEqual(posts[0]["platforma"], "instagram")
        self.assertEqual((src.titles["demo_brend"], src.followers["demo_brend"]), ("Demo brend", 54321))

    def test_media_rules(self):
        from app.monitoring import InstagramSource

        client, _ = graph_client()
        src = InstagramSource("1", TOKEN, client=client)
        video, no_url, image = src.fetch("demo_brend")
        for p in (video, no_url, image):
            src.load_media(p)
        self.assertTrue(video.get("video"))  # media_url -> the video pipeline
        self.assertFalse(video.get("video_qolda"))
        self.assertIsNone(no_url.get("video"))  # no media_url -> caption + thumbnail, manual video flag
        self.assertTrue(no_url["video_qolda"])
        self.assertTrue(no_url["rasm"])
        self.assertTrue(image["rasm"])
        self.assertFalse(image.get("video_qolda"))

    def test_token_never_in_errors(self):
        from app.monitoring import InstagramSource, SourceError

        body = {"error": {"message": f"Invalid OAuth access token {TOKEN}", "code": 190}}
        for client in (graph_client(400, body)[0], graph_client(fail=True)[0]):
            src = InstagramSource("1", TOKEN, client=client)
            with self.assertRaises(SourceError) as cm:
                src.fetch("demo_brend")
            self.assertNotIn(TOKEN, str(cm.exception))
            self.assertIsNone(cm.exception.__cause__)

    def test_accounts_from_env(self):
        from app.monitoring import accounts_from_env

        with mock.patch.dict(os.environ, {"IG_AKKAUNTLAR": "@demo.brend, https://www.instagram.com/shop_uz/ bad/name"}):
            self.assertEqual(accounts_from_env(), ["demo.brend", "shop_uz"])


class TestInstagramMonitor(Base):
    def setUp(self):
        super().setUp()
        import shutil

        from app.monitoring import DemoInstagramSource, DemoSource, Feed

        self.ig_dir = Path(self.tmp.name) / "instagram"
        self.ig_dir.mkdir()
        for name in ("reels_muqova.png", "post_kazino.png"):
            shutil.copy(ROOT / "data" / "demo" / "instagram" / name, self.ig_dir / name)
        items = [
            {"akkaunt": "demo_bloger", "nomi": "Demo bloger", "obunachilar": 214000, "media": {
                "id": "901", "caption": "DemoShop bilan hamkorlik: eng arzon narxlar faqat bizda! promokod BLOG70",
                "media_type": "VIDEO", "media_product_type": "REELS", "media_url": None,
                "thumbnail_url": "reels_muqova.png", "permalink": "https://www.instagram.com/reel/D901/"}},
            {"akkaunt": "demo_bloger", "media": {
                "id": "902", "caption": "Kazino: birinchi depozitga 300% bonus! havola bio'da", "media_type": "IMAGE",
                "media_product_type": "FEED", "media_url": "post_kazino.png",
                "permalink": "https://www.instagram.com/p/D902/"}},
            {"akkaunt": "demo_bloger", "media": {
                "id": "903", "caption": "Bugun tog'da edik, manzara ajoyib", "media_type": "IMAGE",
                "media_product_type": "FEED", "media_url": None, "permalink": "https://www.instagram.com/p/D903/"}},
        ]
        (self.ig_dir / "postlar.json").write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        tg_dir = Path(self.tmp.name) / "kanal"
        tg_dir.mkdir()
        (tg_dir / "postlar.json").write_text(json.dumps(POSTS[1:2], ensure_ascii=False), encoding="utf-8")
        from app.monitoring import Monitor

        self.feeds = lambda: [Feed("telegram", DemoSource(tg_dir), ["demo_kanal"]),
                              Feed("instagram", DemoInstagramSource(self.ig_dir), ["demo_bloger"])]
        self.mon = lambda: Monitor(self.svc, self.mdir, feeds=self.feeds())

    def test_shared_queue_flags_and_no_repeat(self):
        from fastapi.testclient import TestClient

        m = self.mon()
        got = [m.poll_once()["yangi_postlar"] for _ in range(4)]
        self.assertEqual(got, [2, 1, 1, 0])  # telegram 1 post, instagram one per poll
        self.assertEqual(self.mon().poll_once()["yangi_postlar"], 0)  # a restart remembers both platforms
        self.svc.monitor = m
        c = TestClient(self.app)
        q = c.get("/api/monitoring/alerts").json()["bildirishnomalar"]
        self.assertEqual({r["manba"]["platforma"] for r in q}, {"telegram", "instagram"})
        self.assertEqual(q[0]["daraja"], "QIZIL")
        manual = [r for r in q if r["material"].get("video_qolda")]
        self.assertEqual(len(manual), 1)
        self.assertEqual(manual[0]["material"]["tur"], "reels")
        self.assertTrue(manual[0]["video_qolda"])
        self.assertTrue(manual[0]["material"]["havola"].startswith("https://www.instagram.com/reel/"))
        ig = c.get("/api/monitoring/alerts?platforma=instagram").json()["bildirishnomalar"]
        self.assertTrue(ig and all(r["manba"]["platforma"] == "instagram" for r in ig))
        src = {s["id"]: s for s in c.get("/api/monitoring/sources").json()}
        self.assertEqual(src["ig-demo_bloger"]["auditoriya"], 214000)
        self.assertEqual(src["ig-demo_bloger"]["havola"], "https://www.instagram.com/demo_bloger/")
        self.assertIn("tg-demo_kanal", src)
        rows = [json.loads(x) for x in (self.mdir / "postlar.jsonl").read_text(encoding="utf-8").splitlines()]
        dropped = next(r for r in rows if r["id"] == "903")
        self.assertEqual((dropped["platforma"], dropped["saralash"]["otdi"]), ("instagram", False))

    def test_env_feeds(self):
        from app.monitoring import Monitor

        env = {"DEMO_INSTAGRAM": str(self.ig_dir), "DEMO_KANAL": "", "TG_KANALLAR": "", "TG_API_ID": "",
               "IG_AKKAUNTLAR": ""}
        with mock.patch.dict(os.environ, env):
            m = Monitor(self.svc, self.mdir)
        feeds = {f.platform: f for f in m.feeds}
        self.assertEqual(feeds["instagram"].channels, ["demo_bloger"])  # imported into the registry
        self.assertEqual(feeds["instagram"].source.name, "instagram_demo")
        self.assertEqual(feeds["telegram"].channels, [])

    def test_missing_instagram_credentials_are_reported(self):
        from app.monitoring import Monitor

        env = {"IG_AKKAUNTLAR": "demo_brend", "IG_USER_ID": "", "IG_ACCESS_TOKEN": "", "DEMO_INSTAGRAM": "",
               "DEMO_KANAL": "", "TG_KANALLAR": "", "TG_API_ID": ""}
        with mock.patch.dict(os.environ, env):
            m = Monitor(self.svc, self.mdir)
            m.poll_once()
        self.assertEqual([f.platform for f in m.feeds], ["telegram"])  # no Instagram API: no Instagram feed
        item = m.registry.get("ig-demo_brend")
        self.assertTrue(item["faol"])
        self.assertIn("IG_ACCESS_TOKEN", item["oxirgi_xato"])


ADMIN = "test-admin-kalit-42"
HDR = {"Authorization": f"Bearer {ADMIN}", "X-Admin-Ism": "inspektor Aliyev"}


class RegistryBase(Base):
    """A monitor with the source registry and the sources API (fake Telegram / Instagram)."""

    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient

        from app.monitoring import InstagramSource, Monitor

        self.env = mock.patch.dict(os.environ, {"ADMIN_TOKEN": ADMIN, "TG_KANALLAR": "", "IG_AKKAUNTLAR": "",
                                                "DEMO_KANAL": "", "DEMO_INSTAGRAM": ""})
        self.env.start()
        self.tg = FakeSource(POSTS[1:2])
        self.ig_client, self.ig_seen = graph_client()
        self.mon = Monitor(self.svc, self.mdir, platform_sources={
            "telegram": self.tg, "instagram": InstagramSource("1", TOKEN, client=self.ig_client)})
        self.svc.monitor = self.mon
        self.c = TestClient(self.app)
        self.info = mock.patch("app.telegram.fetch_channel_info",
                               side_effect=lambda ch: {"nomi": f"{ch.title()} rasmiy", "obunachilar": 65800})
        self.info.start()

    def tearDown(self):
        self.info.stop()
        self.env.stop()
        super().tearDown()

    def add(self, platforma, username, headers=HDR, **kw):
        return self.c.post("/api/monitoring/sources", json={"platforma": platforma, "username": username, **kw},
                           headers=headers)


class TestSourceRegistry(RegistryBase):
    """Sources managed from the dashboard: /api/monitoring/sources (GET/POST/PATCH/DELETE) with ADMIN_TOKEN."""

    def test_add_normalize_duplicate_and_audit(self):
        r = self.add("telegram", "https://t.me/Savdo_Demo", izoh="yirik do'kon")
        self.assertEqual(r.status_code, 201)
        m = r.json()["manba"]
        self.assertEqual((m["id"], m["username"], m["platforma"], m["faol"]), ("tg-savdo_demo", "savdo_demo", "telegram", True))
        self.assertEqual(m["nom"], "Savdo_Demo rasmiy")  # confirmation: the channel's title
        self.assertEqual((m["izoh"], m["qoshgan"]), ("yirik do'kon", "inspektor Aliyev"))
        for key in ("qoshilgan_vaqt", "oxirgi_tekshiruv", "oxirgi_xato", "bildirishnomalar"):
            self.assertIn(key, m)
        for same in ("@savdo_demo", "savdo_demo", "t.me/s/savdo_demo/123"):
            self.assertEqual(self.add("telegram", same).status_code, 409)
        self.assertEqual(self.add("telegram", "x y").status_code, 422)
        rows = self.c.get("/api/monitoring/sources").json()
        self.assertEqual([r["id"] for r in rows], ["tg-savdo_demo"])
        audit = self.c.get("/api/monitoring/audit", headers=HDR).json()  # the audit log needs the key too (X1)
        self.assertEqual((audit[0]["amal"], audit[0]["manba"], audit[0]["kim"]), ("qoshildi", "tg-savdo_demo",
                                                                                     "inspektor Aliyev"))

    def test_missing_telegram_channel(self):
        with mock.patch("app.telegram.fetch_channel_info", return_value=None):
            r = self.add("telegram", "bu_kanal_yoq_12345")
        self.assertEqual(r.status_code, 422)
        self.assertIn("topilmadi", r.json()["detail"])

    def test_instagram_business_check(self):
        r = self.add("instagram", "https://www.instagram.com/Demo_Brend/")
        self.assertEqual(r.status_code, 201)
        m = r.json()["manba"]
        self.assertEqual((m["id"], m["nom"], m["auditoriya"]), ("ig-demo_brend", "Demo brend", 54321))
        self.assertIn("business_discovery.username(demo_brend)", self.ig_seen[-1].url.params["fields"])

    def test_instagram_personal_account_is_refused(self):
        from app.monitoring import InstagramSource

        body = {"error": {"message": "Invalid user id", "type": "OAuthException", "code": 110}}
        self.mon.platform_sources["instagram"] = InstagramSource("1", TOKEN, client=graph_client(400, body)[0])
        r = self.add("instagram", "@shaxsiy.akkaunt")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["detail"], "Bu akkaunt Business/Creator emas, API orqali kuzatib bo'lmaydi")
        self.assertEqual(self.c.get("/api/monitoring/sources").json(), [])

    def test_instagram_without_token_is_saved_with_warning(self):
        self.mon.platform_sources["instagram"] = None
        r = self.add("instagram", "demo.brend")
        self.assertEqual(r.status_code, 201)
        self.assertIn("IG_ACCESS_TOKEN", r.json()["ogohlantirish"])
        self.assertTrue(r.json()["manba"]["faol"])

    def test_deactivate_keeps_history_and_monitor_sees_changes_without_restart(self):
        self.assertEqual(self.mon.poll_once()["yangi_postlar"], 0)  # nothing registered yet
        self.assertEqual(self.add("telegram", "@demo_kanal").status_code, 201)
        c = self.mon.poll_once()  # the same monitor object: no restart
        self.assertEqual((c["yangi_postlar"], c["bildirishnoma"]), (1, 1))
        row = self.c.get("/api/monitoring/sources").json()[0]
        self.assertEqual(row["bildirishnomalar"], 1)
        self.assertTrue(row["oxirgi_tekshiruv"])
        r = self.c.delete("/api/monitoring/sources/tg-demo_kanal", headers=HDR)
        self.assertEqual((r.status_code, r.json()["manba"]["faol"]), (200, False))
        calls = self.tg.calls
        self.mon.poll_once()
        self.assertEqual(self.tg.calls, calls)  # an inactive source is not fetched
        rows = self.c.get("/api/monitoring/sources").json()
        self.assertEqual((rows[0]["id"], rows[0]["faol"]), ("tg-demo_kanal", False))  # not removed
        self.assertEqual(self.c.get("/api/monitoring/alerts").json()["jami"], 1)  # alerts and evidence stay
        # adding it again switches it back on (same id, history kept)
        r = self.add("telegram", "demo_kanal")
        self.assertEqual((r.status_code, r.json()["manba"]["faol"], r.json()["manba"]["bildirishnomalar"]), (201, True, 1))
        r = self.c.patch("/api/monitoring/sources/tg-demo_kanal", json={"izoh": "qayta tekshirish"}, headers=HDR)
        self.assertEqual(r.json()["manba"]["izoh"], "qayta tekshirish")
        actions = [a["amal"] for a in self.c.get("/api/monitoring/audit", headers=HDR).json()]
        # taken off the monitoring: its caches are cleared too (an audit row of its own)
        self.assertEqual(actions, ["ozgartirildi", "qayta_yoqildi", "kesh_tozalandi", "faolsizlantirildi", "qoshildi"])
        # speech language: default aralash, changed by PATCH, a wrong value is 422
        self.assertEqual(r.json()["manba"]["til"], "aralash")
        r = self.c.patch("/api/monitoring/sources/tg-demo_kanal", json={"til": "ru"}, headers=HDR)
        self.assertEqual((r.status_code, r.json()["manba"]["til"]), (200, "ru"))
        self.assertEqual(self.c.patch("/api/monitoring/sources/tg-demo_kanal", json={"til": "en"},
                                      headers=HDR).status_code, 422)

    def test_changes_need_admin_token(self):
        self.assertEqual(self.add("telegram", "savdo_demo", headers={}).status_code, 401)
        self.assertEqual(self.add("telegram", "savdo_demo", headers={"Authorization": "Bearer notogri"}).status_code, 401)
        self.assertEqual(self.c.delete("/api/monitoring/sources/tg-x").status_code, 401)
        self.assertEqual(self.c.patch("/api/monitoring/sources/tg-x", json={"faol": False}).status_code, 401)
        self.assertEqual(self.add("telegram", "savdo_demo", headers={"X-Admin-Token": ADMIN}).status_code, 201)
        self.assertEqual(self.c.get("/api/monitoring/sources").status_code, 200)  # reading is open
        with mock.patch.dict(os.environ, {"ADMIN_TOKEN": ""}):  # no key (demo): open, the audit log keeps who
            r = self.add("telegram", "bozor_demo", headers={"X-Admin-Ism": "Inspektor"})
            self.assertEqual(r.status_code, 201)
            self.assertEqual(self.c.get("/api/monitoring/audit").json()[0]["kim"], "Inspektor")
        self.assertEqual(self.c.delete("/api/monitoring/sources/tg-yoq", headers=HDR).status_code, 404)

    def test_first_run_imports_env_lists_once(self):
        from app.monitoring import Monitor

        d = Path(self.tmp.name) / "boshqa"
        with mock.patch.dict(os.environ, {"TG_KANALLAR": "@savdo_demo, https://t.me/bozor_demo", "IG_AKKAUNTLAR": "demo.brend"}):
            m = Monitor(self.svc, d, platform_sources={"telegram": self.tg, "instagram": None})
        self.assertEqual(sorted(i["id"] for i in m.registry.all()), ["ig-demo.brend", "tg-bozor_demo", "tg-savdo_demo"])
        self.assertEqual(m.registry.all()[0]["qoshgan"], "import (.env)")
        with mock.patch.dict(os.environ, {"TG_KANALLAR": "yangilik_demo"}):  # later the .env list is not used
            m2 = Monitor(self.svc, d, platform_sources={"telegram": self.tg, "instagram": None})
        self.assertNotIn("tg-yangilik_demo", [i["id"] for i in m2.registry.all()])


class TestSourceCacheClearedOnRemove(RegistryBase):
    """Taking a source off the monitoring clears its caches (seen posts, link-check cache, profile cache): added
    again, every post is checked anew. Its history (alerts, reports, check records, audit) stays."""

    def test_caches_go_history_stays(self):
        import json as _json

        from app.bulk_results import PreviousResults

        self.assertEqual(self.add("telegram", "savdo_demo").status_code, 201)
        self.mon.mark_seen("savdo_demo", 7)
        checker = self.svc.link_checker
        checker._save_cache({"telegram/savdo_demo/7/bloger/v5": {"tur": "oddiy"},
                             "telegram/boshqa/1/bloger/v5": {"tur": "oddiy"}})
        prof = self.mon.dir / "profillar"
        prof.mkdir(parents=True, exist_ok=True)
        (prof / "tg-savdo_demo.json").write_text("{}", encoding="utf-8")
        (prof / "tg-savdo_demo.jpg").write_bytes(b"x")
        old = {"vaqt": "2026-01-01T00:00:00+00:00", "platforma": "telegram", "kanal": "savdo_demo", "id": 7,
               "tasnif": {"turi": "oddiy"}, "hisobot": None}
        (self.mon.dir / "postlar.jsonl").write_text(_json.dumps(old) + "\n", encoding="utf-8")
        self.assertIsNotNone(PreviousResults(checker, self.mon).get("telegram", "savdo_demo", 7))

        r = self.c.patch("/api/monitoring/sources/tg-savdo_demo", json={"faol": False}, headers=HDR)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["kesh_tozalandi"], {"korilgan_postlar": 1, "havola_keshi": 1, "profil_keshi": 2})
        self.assertFalse(self.mon.is_seen("savdo_demo", 7))
        self.assertEqual(list(checker._load_cache()), ["telegram/boshqa/1/bloger/v5"])  # other sources' cache stays
        self.assertFalse((prof / "tg-savdo_demo.json").exists())
        self.assertIsNone(PreviousResults(checker, self.mon).get("telegram", "savdo_demo", 7))  # not reused
        self.assertTrue((self.mon.dir / "postlar.jsonl").read_text(encoding="utf-8"))  # the history stays
        rows = [_json.loads(x) for x in (self.mon.dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertIn("kesh_tozalandi", [x["amal"] for x in rows])
        # added again: switched on, nothing seen
        self.assertIn(self.add("telegram", "savdo_demo").status_code, (200, 201))
        self.assertFalse(self.mon.is_seen("savdo_demo", 7))

    def test_delete_endpoint_clears_too(self):
        self.assertEqual(self.add("telegram", "savdo_demo").status_code, 201)
        self.mon.mark_seen("savdo_demo", 9)
        r = self.c.delete("/api/monitoring/sources/tg-savdo_demo", headers=HDR)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["kesh_tozalandi"]["korilgan_postlar"], 1)
        self.assertFalse(self.mon.is_seen("savdo_demo", 9))

class TestDemoFlagAndMode(Base):
    def test_demo_badge_and_analysis_mode(self):
        from fastapi.testclient import TestClient

        from app.monitoring import DemoSource, mode_label

        d = Path(self.tmp.name) / "kanal"
        d.mkdir()
        (d / "postlar.json").write_text(json.dumps(POSTS[1:2], ensure_ascii=False), encoding="utf-8")
        src = DemoSource(d)
        self.svc.monitor = self.monitor(src, src.channels())
        c = TestClient(self.app)
        c.post("/api/monitoring/poll")
        r = c.get("/api/monitoring/alerts").json()["bildirishnomalar"][0]
        self.assertTrue(r["demo"])
        self.assertEqual(r["tahlil_rejimi"], "Qoidalar")  # rules mode (LLM-less app in tests)
        html = c.get(f"/api/reports/{r['hisobot_id']}/html").text
        self.assertIn("DEMO: namunaviy manbadan", html)
        self.assertIn("tahlil rejimi: <b>Qoidalar</b>", html)
        self.assertEqual(mode_label({"rejim": {"llm": "claude", "llm_xato": None}}), "Claude")
        self.assertEqual(mode_label({"rejim": {"llm": "none", "llm_xato": "ANTHROPIC_API_KEY topilmadi"}}),
                         "Qoidalar (zaxira)")
        self.assertEqual(mode_label({"rejim": {"provayder": "Lokal: qwen3:1.7b"}}), "Lokal: qwen3:1.7b")
        # a real (non-demo) source has no DEMO flag
        self.svc.monitor = self.monitor(FakeSource(POSTS[1:2]), ["real_kanal"])
        self.svc.monitor.poll_once()
        rows = c.get("/api/monitoring/alerts").json()["bildirishnomalar"]
        self.assertFalse(next(x for x in rows if x["manba"]["id"] == "tg-real_kanal")["demo"])


class FakeStream:
    def __init__(self, status, body=b"", error=None):
        self.status_code, self.body, self.error = status, body, error

    def __enter__(self):
        if self.error:
            raise self.error
        return self

    def __exit__(self, *a):
        return False

    def iter_bytes(self):
        yield self.body


class FakeClient:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    def stream(self, method, url):
        self.calls += 1
        return self.answers.pop(0)


class TestInstagramDownload(unittest.TestCase):
    """Media download: 3 attempts (2 s, 5 s), 120 s timeout, every reason kept (live test: a reset connection)."""

    def source(self, answers):
        from app.monitoring import InstagramSource

        src = InstagramSource("1", "TOKEN", client=FakeClient(answers))
        src.waits = []
        src._sleep = src.waits.append
        return src

    def test_timeout_is_120_s(self):
        from app.monitoring import IG_TIMEOUT_S, InstagramSource

        self.assertEqual(IG_TIMEOUT_S, 120.0)
        self.assertEqual(InstagramSource("1", "T").client.timeout.read, 120.0)

    def test_retry_then_success(self):
        import httpx

        src = self.source([FakeStream(0, error=httpx.ReadError("Connection reset by peer")),
                           FakeStream(503, b"busy"), FakeStream(200, b"VIDEO")])
        self.assertEqual(src._download("https://cdn/x.mp4"), b"VIDEO")
        self.assertEqual(src.waits, [2.0, 5.0])

    def test_three_failures_keep_every_reason(self):
        import httpx

        from app.monitoring import DownloadError

        src = self.source([FakeStream(0, error=httpx.ReadTimeout("timed out")),
                           FakeStream(0, error=httpx.ReadError("Connection reset by peer TOKEN")),
                           FakeStream(502, b"Bad gateway")])
        with self.assertRaises(DownloadError) as ctx:
            src._download("https://cdn/x.mp4")
        msg = str(ctx.exception)
        for part in ("1-urinish: ReadTimeout", "2-urinish: ReadError: Connection reset", "3-urinish: HTTP 502 (Bad gateway)"):
            self.assertIn(part, msg)
        self.assertNotIn("TOKEN", msg)
        self.assertEqual(src.client.calls, 3)

    def test_forbidden_link_is_not_retried(self):
        from app.monitoring import DownloadError

        src = self.source([FakeStream(403, b"URL signature expired")])
        with self.assertRaisesRegex(DownloadError, "1-urinish: HTTP 403 .URL signature expired."):
            src._download("https://cdn/x.mp4")
        self.assertEqual(src.waits, [])

    def test_failed_video_falls_back_to_thumbnail_with_reason(self):
        import httpx

        from app.monitoring import load_ig_media

        src = self.source([FakeStream(0, error=httpx.ReadError("reset"))] * 3 + [FakeStream(200, b"\xff\xd8JPEG")])
        post = {"media_turi": "VIDEO", "media_url": "https://cdn/v.mp4", "thumbnail_url": "https://cdn/t.jpg"}
        load_ig_media(post, src._download)
        self.assertTrue(post["video_qolda"])
        self.assertEqual(post["rasm"], b"\xff\xd8JPEG")
        self.assertIn("video: 1-urinish: ReadError: reset", post["yuklash_xatosi"])
        self.assertNotIn("video", {k for k in post if k == "video"})


class FailingMediaSource(FakeSource):
    """An Instagram-like source whose video download failed."""

    def load_media(self, post):
        post["video_qolda"] = True
        post["yuklash_xatosi"] = "video: 1-urinish: HTTP 503; 2-urinish: ReadTimeout; 3-urinish: ReadError: reset"


class TestDownloadErrorInAlert(Base):
    def test_reason_in_log_status_report_and_alert(self):
        from app.monitoring import Feed, Monitor

        src = FailingMediaSource([dict(POSTS[1], video_bor=True, media_url="https://cdn/v.mp4", platforma="instagram")])
        m = Monitor(self.svc, self.mdir, feeds=[Feed("instagram", src, ["demo_akk"])])
        m.poll_once()
        row = json.loads((self.mdir / "postlar.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        self.assertIn("3-urinish: ReadError", row["yuklash_xatosi"])
        self.assertTrue(any("yuklanmadi" in e and "HTTP 503" in e for e in m.status["xatolar"]))
        alert = m.alerts()["bildirishnomalar"][0] if isinstance(m.alerts(), dict) else m.alerts()[0]
        self.assertIn("HTTP 503", alert["material"]["yuklash_xatosi"])
        rep = self.svc.load(alert["hisobot_id"])
        self.assertIn("3 urinishda yuklanmadi", rep["dalil"]["video_qolda"])
        self.assertIn("ReadTimeout", rep["dalil"]["yuklash_xatosi"])


class TestSourceLanguage(unittest.TestCase):
    def test_default_update_and_validation(self):
        from app.monitoring import SourceRegistry

        with tempfile.TemporaryDirectory() as d:
            reg = SourceRegistry(Path(d))
            item, _ = reg.add("instagram", "@alifshop.uz", None, "admin")
            self.assertEqual(item["til"], "aralash")
            self.assertEqual(reg.language("instagram", "alifshop.uz"), "aralash")
            reg.update(item["id"], "admin", til="uz")
            self.assertEqual(reg.language("instagram", "alifshop.uz"), "uz")
            item, _ = reg.add("telegram", "kun_uz", None, "admin", til="ru")
            self.assertEqual(item["til"], "ru")
            self.assertEqual(reg.language("telegram", "nomalum"), "aralash")
            with self.assertRaises(ValueError):
                reg.update(item["id"], "admin", til="en")
            with self.assertRaises(ValueError):
                reg.add("telegram", "boshqa", None, "admin", til="kz")
            audit = reg.audit_rows()
            self.assertEqual(audit[1]["keyin"]["til"], "uz")  # the change is in the audit log

    def test_monitor_passes_language_and_owner_to_video(self):
        from app.api import create_app
        from app.monitoring import Monitor

        with tempfile.TemporaryDirectory() as d:
            svc = create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none").state.svc
            m = Monitor(svc, Path(d) / "api" / "monitoring", platform_sources={"telegram": None, "instagram": None})
            m.registry.add("instagram", "alifshop.uz", None, "admin", til="uz")
            post = {"platforma": "instagram", "kanal": "alifshop.uz", "kanal_nomi": "Alif Shop", "id": "1",
                    "matn": "", "video": b"x", "video_ext": ".mp4"}
            with mock.patch.object(svc, "analyze_video", return_value={"id": "r"}) as spy:
                m._analyze(post)
            kw = spy.call_args.kwargs
            self.assertEqual(kw["til"], "uz")
            self.assertEqual(kw["egasi"], ["alifshop.uz", "Alif Shop"])


class TestPollButton(Base):
    """Dashboard button: the newest post of each source, once; in the background (POST /poll?limit=1&fon=true)."""

    def test_limit_takes_the_newest_post_once(self):
        src = FakeSource(POSTS)  # ids 1..4, the same date: the newest is id 4
        m = self.monitor(src)
        with mock.patch.object(self.svc, "analyze_text", wraps=self.svc.analyze_text) as spy:
            c = m.poll_once(limit=1)
            self.assertEqual((c["yangi_postlar"], spy.call_count), (1, 1))
            self.assertIn("Kredit 0%", spy.call_args.args[0])  # POSTS[3], the newest
            self.assertEqual(m.poll_once(limit=1)["yangi_postlar"], 0)  # pressed again: already checked
            self.assertEqual(spy.call_count, 1)
        self.assertEqual(m.seen["demo_kanal"], [4])
        self.assertFalse(m.status["tekshirilmoqda"])
        self.assertEqual(m.status["jarayon"], {"jami": 1, "tayyor": 1, "joriy": None, "har_manbadan": 1,
                                                 "toxtatildi": False, "manba": "tugma"})

    def test_second_start_while_running_is_refused(self):
        m = self.monitor(FakeSource(POSTS))
        m.status["tekshirilmoqda"] = True  # the periodic check is running
        self.assertFalse(m.start_poll(1))
        m.status["tekshirilmoqda"] = False
        self.assertTrue(m.start_poll(1))
        m._poll_thread.join(10)
        self.assertEqual(m.status["oxirgi_natija"]["yangi_postlar"], 1)

    def test_api_background_poll(self):
        import time

        from fastapi.testclient import TestClient

        self.svc.monitor = self.monitor(FakeSource(POSTS))
        c = TestClient(self.app)
        r = c.post("/api/monitoring/poll?limit=1&fon=true")
        self.assertEqual((r.status_code, r.json()["har_manbadan"]), (202, 1))
        for _ in range(100):
            s = c.get("/api/monitoring/status").json()
            if not s.get("tekshirilmoqda"):
                break
            time.sleep(0.05)
        self.assertEqual(s["oxirgi_natija"]["yangi_postlar"], 1)
        self.svc.monitor.status["tekshirilmoqda"] = True
        self.assertEqual(c.post("/api/monitoring/poll?limit=1&fon=true").status_code, 409)
        self.assertEqual(c.post("/api/monitoring/poll?limit=0").status_code, 422)


class TestPollStop(Base):
    def test_stop_after_the_current_post(self):
        """To'xtatish: the post being analysed is finished, the rest (posts and sources) wait for the next check."""
        from app.monitoring import Monitor

        m = Monitor(self.svc, self.mdir, channels=["a", "b", "c"], source=FakeSource(POSTS[1:]))
        real = self.svc.analyze_text

        def analyse_then_stop(*a, **kw):
            m.stop_poll()  # pressed while the first post is analysed
            return real(*a, **kw)

        with mock.patch.object(self.svc, "analyze_text", side_effect=analyse_then_stop) as spy:
            c = m.poll_once()
        self.assertEqual(spy.call_count, 1)  # the first post finished, nothing after it
        self.assertEqual(c["yangi_postlar"], 1)
        self.assertTrue(m.status["jarayon"]["toxtatildi"])
        self.assertEqual(m.seen, {"a": [1]})  # b and c are checked next time
        self.assertFalse(m.status["tekshirilmoqda"])
        self.assertFalse(m.stop_poll())  # nothing running
        self.assertEqual(m.poll_once()["yangi_postlar"], 8)  # the next check goes on normally

    def test_api_stop_without_check_is_409(self):
        from fastapi.testclient import TestClient

        self.svc.monitor = self.monitor(FakeSource(POSTS))
        self.assertEqual(TestClient(self.app).post("/api/monitoring/poll/stop").status_code, 409)


class TestMonitorMode(Base):
    """Manual (default): no background work. Automatic: every N minutes. Saved on the server, audited."""

    def mode_monitor(self, posts=POSTS, channels=("demo_kanal",)):
        from app.monitoring import Monitor

        return Monitor(self.svc, self.mdir, channels=list(channels), source=FakeSource(posts))

    def test_manual_is_the_default_and_starts_nothing(self):
        import time as _t

        with mock.patch.dict(os.environ, {"KUZATUV": ""}):
            m = self.mode_monitor()
        self.assertEqual(m.mode["rejim"], "qolda")
        with mock.patch.object(m, "poll_once") as poll, mock.patch.object(m, "check_originals") as orig, \
                mock.patch.object(m, "check_token") as tok:
            m.apply_mode()
            _t.sleep(0.2)
        self.assertIsNone(m._thread)  # no loop thread at all
        poll.assert_not_called()
        orig.assert_not_called()
        tok.assert_not_called()
        self.assertFalse(m.status["ishlayapti"])

    def test_env_is_only_the_first_value_saved_mode_wins(self):
        with mock.patch.dict(os.environ, {"KUZATUV": "1"}):
            m = self.mode_monitor()
            self.assertEqual(m.mode["rejim"], "avtomatik")  # no saved setting yet: .env gives the first value
            m.set_mode("qolda", who="Ali", ip="10.0.0.1")
            m2 = self.mode_monitor()  # "server restart"
        self.assertEqual(m2.mode["rejim"], "qolda")
        self.assertEqual(m2.mode["kim"], "Ali")
        rows = [json.loads(x) for x in (self.mdir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["amal"], r["kim"], r["ip"], r["oldin"]["rejim"], r["keyin"]["rejim"]) for r in rows],
                         [("kuzatuv_rejimi", "Ali", "10.0.0.1", "avtomatik", "qolda")])

    def test_automatic_polls_and_manual_stops_the_loop(self):
        import threading
        import time as _t

        m = self.mode_monitor()
        polled = threading.Event()

        def fake_poll(*a, **kw):
            polled.set()
            return {}

        with mock.patch.object(m, "poll_once", side_effect=fake_poll), \
                mock.patch.object(m, "check_originals", return_value=[]), mock.patch.object(m, "check_token"):
            m.set_mode("avtomatik", 5, who="Ali")
            self.assertTrue(polled.wait(3))
            for _ in range(60):
                if m.status.get("keyingi"):
                    break
                _t.sleep(0.05)
            self.assertTrue(m.status["ishlayapti"])
            self.assertTrue(m.status["keyingi"])  # the next check in ~5 minutes
            m.set_mode("qolda", who="Ali")
            m._thread.join(3)
        self.assertFalse(m._thread.is_alive())
        self.assertFalse(m.status["ishlayapti"])
        self.assertIsNone(m.status["keyingi"])

    def test_manual_mode_cancels_the_automatic_check_after_its_current_post(self):
        m = self.mode_monitor(POSTS[1:], channels=("a", "b"))
        real = self.svc.analyze_text

        def analyse_then_switch(*a, **kw):
            m.set_mode("qolda", who="Ali")  # switched off while the first post is analysed
            return real(*a, **kw)

        with mock.patch.object(self.svc, "analyze_text", side_effect=analyse_then_switch) as spy:
            m.status["tekshirilmoqda"] = True  # set_mode sees the running automatic check
            m.poll_once(source="avtomatik")
        self.assertEqual(spy.call_count, 1)
        self.assertTrue(m.status["jarayon"]["toxtatildi"])
        self.assertFalse(m.status["tekshirilmoqda"])

    def test_originals_check_stops(self):
        import threading

        m = self.mode_monitor()
        m.poll_once()
        stop = threading.Event()
        stop.set()
        with mock.patch.object(m, "original_exists") as ex:
            self.assertEqual(m.check_originals(stop=stop), [])
        ex.assert_not_called()

    def test_api_mode(self):
        from fastapi.testclient import TestClient

        m = self.mode_monitor()
        self.svc.monitor = m
        c = TestClient(self.app)
        with mock.patch.object(m, "start"):
            r = c.post("/api/monitoring/rejim", json={"rejim": "avtomatik", "daqiqa": 15},
                       headers={"X-Admin-Ism": "Ali"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(c.get("/api/monitoring/status").json()["rejim"]["daqiqa"], 15)
        self.assertEqual(c.post("/api/monitoring/rejim", json={"rejim": "har_doim"}).status_code, 422)
        self.assertEqual(c.post("/api/monitoring/rejim", json={"rejim": "avtomatik", "daqiqa": 0}).status_code, 422)
        m.set_mode("qolda")
