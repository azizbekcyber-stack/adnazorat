"""Telegram bot (app/bot.py) without network: Telegram and the API are mocked with httpx.MockTransport."""
import json
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "123456:SECRET-test-token"
SAMPLE = json.loads((ROOT / "models" / "namuna_natija.json").read_text(encoding="utf-8"))


def _report():
    r = SAMPLE["matn_tahlili"]
    return r[0] if isinstance(r, list) else r


class FakeWorld:
    """Records every request; answers like Telegram and the local API."""

    def __init__(self, report=None, pdf=b"%PDF-1.4 test"):
        self.calls = []
        self.report = report or _report()
        self.pdf = pdf

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        url = str(request.url)
        if url.startswith("https://api.telegram.org/file/"):
            return httpx.Response(200, content=b"\xff\xd8 fake jpeg")
        if url.startswith("https://api.telegram.org/bot"):
            method = url.rsplit("/", 1)[1]
            result = {"getFile": {"file_path": "photos/a.jpg", "file_size": 1000}}.get(method, True)
            if method == "getUpdates":
                result = []
            return httpx.Response(200, json={"ok": True, "result": result})
        path = request.url.path
        if path.startswith("/api/analyze/"):
            return httpx.Response(200, json=self.report)
        if path.endswith("/pdf"):
            return httpx.Response(200, content=self.pdf, headers={"content-type": "application/pdf"})
        return httpx.Response(404, json={"detail": "Topilmadi"})

    def telegram(self, method):
        return [c for c in self.calls if str(c.url).endswith("/" + method)]

    def api(self):
        return [c for c in self.calls if c.url.host == "127.0.0.1"]

    def sent_texts(self):
        return [json.loads(c.content)["text"] for c in self.telegram("sendMessage")]


def _bot(world, allowed=(42,)):
    from app.bot import Bot

    return Bot(TOKEN, set(allowed), client=httpx.Client(transport=httpx.MockTransport(world)))


def _msg(text="", user=42, **extra):
    return {"update_id": 1, "message": {"message_id": 5, "chat": {"id": 900}, "from": {"id": user}, "text": text,
                                        **extra}}


class TestHelpers(unittest.TestCase):
    def test_allowed_list(self):
        from app.bot import parse_allowed

        self.assertEqual(parse_allowed("123, 456 ,x"), {123, 456})
        self.assertEqual(parse_allowed(""), set())
        self.assertEqual(parse_allowed(None), set())

    def test_post_link(self):
        from app.bot import post_link

        self.assertEqual(post_link("ko'ring: https://t.me/kunuz/12345 !"), "https://t.me/kunuz/12345")
        self.assertEqual(post_link("https://t.me/s/texnomart/77"), "https://t.me/texnomart/77")
        self.assertIsNone(post_link("https://t.me/kunuz"))  # a channel, not a post
        self.assertIsNone(post_link("oddiy matn"))

    def test_forward_link(self):
        from app.bot import forward_link

        self.assertEqual(forward_link({"forward_origin": {"type": "channel", "chat": {"username": "kunuz"},
                                                          "message_id": 77}}), "https://t.me/kunuz/77")
        self.assertEqual(forward_link({"forward_from_chat": {"type": "channel", "username": "daryo"},
                                       "forward_from_message_id": 9}), "https://t.me/daryo/9")
        self.assertIsNone(forward_link({"forward_origin": {"type": "channel", "chat": {}, "message_id": 1}}))
        self.assertIsNone(forward_link({"forward_origin": {"type": "user", "sender_user": {"id": 1}}}))

    def test_report_format(self):
        from app.bot import format_report

        rep = _report()
        text = format_report(rep)
        self.assertTrue(text.startswith("🔴 <b>QIZIL</b>"))
        self.assertIn("16-m.", text)
        self.assertIn("Savol:", text)
        self.assertIn("BHM", text)
        self.assertIn(rep["ogohlantirish"], text)
        self.assertLessEqual(len(text), 4096)
        many = dict(rep, topilmalar=rep["topilmalar"] * 3)
        self.assertIn("PDF hisobotda", format_report(many))


class TestBot(unittest.TestCase):
    def test_unknown_user_gets_only_his_id(self):
        world = FakeWorld()
        _bot(world).handle(_msg("iPhone 899$!", user=7))
        self.assertEqual(world.api(), [])  # no analysis for strangers
        texts = world.sent_texts()
        self.assertEqual(len(texts), 1)
        self.assertIn("ID: 7", texts[0])

    def test_empty_allow_list_lets_nobody_in(self):
        world = FakeWorld()
        _bot(world, allowed=()).handle(_msg("/start", user=42))
        self.assertEqual(world.api(), [])
        self.assertIn("ruxsat yo'q", world.sent_texts()[0])

    def test_text_goes_to_api_and_answer_has_pdf_button(self):
        world = FakeWorld()
        _bot(world).handle(_msg("iPhone 15 Pro atigi 899$!"))
        call = world.api()[0]
        self.assertEqual(call.url.path, "/api/analyze/text")
        self.assertEqual(json.loads(call.content)["matn"], "iPhone 15 Pro atigi 899$!")
        sent = json.loads(world.telegram("sendMessage")[0].content)
        self.assertIn("QIZIL", sent["text"])
        self.assertEqual(sent["reply_markup"]["inline_keyboard"][0][0]["callback_data"], f"pdf:{_report()['id']}")

    def test_link_and_forward_go_to_url_analysis(self):
        world = FakeWorld()
        bot = _bot(world)
        bot.handle(_msg("https://t.me/texnomart/123"))
        bot.handle(_msg("", forward_origin={"type": "channel", "chat": {"username": "kunuz"}, "message_id": 5},
                        caption="post"))
        bodies = [json.loads(c.content) for c in world.api()]
        self.assertEqual([c.url.path for c in world.api()], ["/api/analyze/url"] * 2)
        self.assertEqual([b["havola"] for b in bodies], ["https://t.me/texnomart/123", "https://t.me/kunuz/5"])

    def test_photo_with_caption(self):
        world = FakeWorld()
        _bot(world).handle(_msg("", photo=[{"file_id": "s", "file_size": 100}, {"file_id": "big", "file_size": 900}],
                                caption="Aksiya!"))
        call = world.api()[0]
        self.assertEqual(call.url.path, "/api/analyze/image")
        self.assertEqual(call.url.params["izoh_matn"], "Aksiya!")
        self.assertEqual(call.headers["content-type"], "image/jpeg")
        self.assertEqual(json.loads(world.telegram("getFile")[0].content)["file_id"], "big")

    def test_big_video_is_refused_before_download(self):
        world = FakeWorld()
        _bot(world).handle(_msg("", video={"file_id": "v", "file_size": 30 * 1024 * 1024, "mime_type": "video/mp4"}))
        self.assertEqual(world.api(), [])
        self.assertIn("20 MB", world.sent_texts()[-1])

    def test_pdf_button(self):
        world = FakeWorld()
        rid = _report()["id"]
        _bot(world).handle({"update_id": 2, "callback_query": {"id": "cb", "from": {"id": 42}, "data": f"pdf:{rid}",
                                                               "message": {"chat": {"id": 900}}}})
        self.assertEqual(world.api()[0].url.path, f"/api/reports/{rid}/pdf")
        self.assertEqual(len(world.telegram("sendDocument")), 1)

    def test_api_error_is_short_and_token_never_leaks(self):
        from app.bot import Bot

        def broken(request):
            if request.url.host == "127.0.0.1":
                return httpx.Response(500, json={"detail": "Traceback ... secret internals"})
            return FakeWorld()(request)

        sent = []

        def recording(request):
            if str(request.url).endswith("/sendMessage"):
                sent.append(json.loads(request.content)["text"])
            return broken(request)

        bot = Bot(TOKEN, {42}, client=httpx.Client(transport=httpx.MockTransport(recording)))
        bot.handle(_msg("matn"))
        self.assertEqual(len(sent), 1)
        self.assertNotIn("Traceback", sent[0])
        self.assertNotIn(TOKEN, sent[0])
        self.assertNotIn("SECRET", bot._hide(f"https://api.telegram.org/bot{TOKEN}/getUpdates"))

    def test_poll_moves_offset(self):
        world = FakeWorld()
        bot = _bot(world)
        self.assertEqual(bot.poll_once(timeout=0), 0)
        self.assertEqual(json.loads(world.telegram("getUpdates")[0].content)["offset"], 0)


DRAFT = "a1b2c3d4e5f6"
COMPLAINT = "c" * 12
ASK = {"qoralama": DRAFT, "holat": "rozilik_kutilmoqda", "sabab": None, "dalil_kerak": False,
       "xabar": "Tizim reklamada qoidabuzarlik belgilarini topdi (kategoriya: Boshqa). Shikoyatni sizning nomingizdan "
                "qo'mita xodimiga yuboraymi?"}


class CitizenWorld(FakeWorld):
    """FakeWorld plus the API's complaint endpoints (the answers are set by the test)."""

    def __init__(self, answer=None, outbox=None):
        super().__init__()
        self.answer = answer or ASK
        self.outbox = outbox or []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host != "127.0.0.1" or not path.startswith("/api/complaints"):
            return super().__call__(request)
        self.calls.append(request)
        if path == "/api/complaints/outbox":
            return httpx.Response(200, json={"xabarlar": self.outbox})
        if path.endswith("/ack"):
            return httpx.Response(200, json={"yuborildi": True})
        if path.endswith("/consent"):
            done = f"Shikoyatingiz qo'mita xodimiga yuborildi. Raqami: #{COMPLAINT}."
            return httpx.Response(200, json={**self.answer, "holat": "yuborildi", "shikoyat": COMPLAINT, "xabar": done})
        if path.startswith(("/api/complaints/submit/", "/api/complaints/drafts/")):
            return httpx.Response(200, json=self.answer)
        return httpx.Response(200, json={"id": COMPLAINT, "holat": "tasdiqlangan"})  # an inspector's decision


def _citizen_bot(world, allowed=(42,)):
    from app.bot import Bot

    return Bot(TOKEN, set(allowed), client=httpx.Client(transport=httpx.MockTransport(world)), citizens=True,
               admin_token="ADMIN-SECRET")


def _press(data, user=7):
    return {"update_id": 3, "callback_query": {"id": "cb", "from": {"id": user, "username": "insp"}, "data": data,
                                               "message": {"message_id": 11, "chat": {"id": 900}}}}


class TestCitizenBot(unittest.TestCase):
    """The open bot: everybody outside TELEGRAM_RUXSAT is a citizen (docs/11, the complaint gate)."""

    def test_switch(self):
        from app.bot import parse_switch

        self.assertTrue(parse_switch(None))  # open by default (leader)
        self.assertTrue(parse_switch("1"))
        self.assertFalse(parse_switch("0"))
        self.assertFalse(parse_switch("yo'q"))

    def test_citizen_material_goes_through_the_gate(self):
        world = CitizenWorld()
        _citizen_bot(world).handle(_msg("iPhone 15 Pro atigi 899$!", user=7))
        call = world.api()[0]
        self.assertEqual(call.url.path, "/api/complaints/submit/text")
        self.assertEqual(json.loads(call.content), {"telegram_id": 7, "matn": "iPhone 15 Pro atigi 899$!"})
        self.assertEqual(call.headers["x-admin-token"], "ADMIN-SECRET")  # only the bot may speak for a citizen
        sent = json.loads(world.telegram("sendMessage")[0].content)
        self.assertNotIn("BHM", sent["text"])
        self.assertNotIn("PDF", json.dumps(sent, ensure_ascii=False))  # no report for citizens
        self.assertEqual([b["callback_data"] for b in sent["reply_markup"]["inline_keyboard"][0]],
                         [f"roz:{DRAFT}:1", f"roz:{DRAFT}:0"])

    def test_consent_button(self):
        world = CitizenWorld()
        _citizen_bot(world).handle(_press(f"roz:{DRAFT}:1", user=7))
        call = [c for c in world.api() if c.url.path.endswith("/consent")][0]
        self.assertEqual(json.loads(call.content), {"telegram_id": 7, "rozi": True})
        self.assertEqual(len(world.telegram("editMessageReplyMarkup")), 1)  # the buttons go: no second press
        self.assertIn("yuborildi", world.sent_texts()[-1])

    def test_sariq_asks_for_evidence(self):
        world = CitizenWorld(answer={"qoralama": DRAFT, "holat": "toxtadi", "sabab": "sariq_dalilsiz",
                                     "dalil_kerak": True, "xabar": "Qoidabuzarlik ehtimoli bor, dalil kerak."})
        bot = _citizen_bot(world)
        bot.handle(_msg("Eng arzon narxlar!", user=7))
        self.assertIn("/bekor", world.sent_texts()[-1])
        bot.handle(_msg("Chorsu bozorida ko'rdim, kecha", user=7))
        call = world.api()[-1]
        self.assertEqual(call.url.path, f"/api/complaints/drafts/{DRAFT}/evidence")
        self.assertEqual(json.loads(call.content), {"telegram_id": 7, "matn": "Chorsu bozorida ko'rdim, kecha"})
        bot.handle(_msg("/bekor", user=7))  # drops the request: the next text is a new material
        self.assertNotIn(7, bot.waiting)
        bot.handle(_msg("Yangi reklama matni", user=7))
        self.assertEqual(world.api()[-1].url.path, "/api/complaints/submit/text")

    def test_own_photo_caption_is_evidence_forwarded_caption_is_the_ad(self):
        world = CitizenWorld()
        bot = _citizen_bot(world)
        photo = [{"file_id": "big", "file_size": 900}]
        bot.handle(_msg("", user=7, photo=photo, caption="Chorsu bozorida ko'rdim"))
        bot.handle(_msg("", user=8, photo=photo, caption="Kredit 0%!",
                        forward_origin={"type": "user", "sender_user": {"id": 1}}))
        own, fwd = [c for c in world.api() if c.url.path == "/api/complaints/submit/image"]
        self.assertEqual((own.url.params["dalil_matn"], own.url.params.get("izoh_matn")),
                         ("Chorsu bozorida ko'rdim", None))
        self.assertEqual((fwd.url.params["izoh_matn"], fwd.url.params.get("dalil_matn")), ("Kredit 0%!", None))

    def test_limits_before_download(self):
        world = CitizenWorld()
        bot = _citizen_bot(world)
        for i in range(3):
            bot.handle(_msg(f"reklama {i}", user=7))
        bot.handle(_msg("", user=7, photo=[{"file_id": "big", "file_size": 900}]))
        self.assertEqual(world.telegram("getFile"), [])  # the 4th material in a minute is not even downloaded
        self.assertIn("daqiqasiga 3 ta", world.sent_texts()[-1])
        long_video = {"file_id": "v", "file_size": 1000, "mime_type": "video/mp4", "duration": 75}
        bot.handle(_msg("", user=8, video=long_video))
        self.assertIn("60 soniyagacha", world.sent_texts()[-1])
        self.assertEqual(world.telegram("getFile"), [])

    def test_inspector_powers_stay_with_inspectors(self):
        world = CitizenWorld()
        bot = _citizen_bot(world)
        bot.handle(_msg("iPhone 15 Pro atigi 899$!", user=42))  # an inspector: the full analysis, as before
        self.assertEqual(world.api()[0].url.path, "/api/analyze/text")
        bot.handle(_msg("/kanal texnomart", user=7))
        group = _msg("reklama", user=7)
        group["message"]["chat"]["type"] = "group"
        n = len(world.calls)
        bot.handle(group)
        self.assertEqual(len(world.calls), n)  # silence in groups
        bot.handle(_press("pdf:" + "a" * 12, user=7))
        bot.handle(_press(f"shk:{COMPLAINT}:t", user=7))
        paths = [c.url.path for c in world.api()]
        self.assertFalse([p for p in paths if p.startswith("/api/channels") or p.endswith("/pdf")
                          or p == f"/api/complaints/{COMPLAINT}"])

    def test_busy_or_too_fast_message_reaches_the_citizen(self):
        from app.bot import Bot

        busy = "Hozir boshqa video tekshirilmoqda. 2-3 daqiqadan keyin qayta yuboring."
        world = FakeWorld()

        def api_429(request):
            if request.url.host == "127.0.0.1":
                world.calls.append(request)
                return httpx.Response(429, json={"detail": busy})
            return world(request)

        bot = Bot(TOKEN, {42}, client=httpx.Client(transport=httpx.MockTransport(api_429)), citizens=True)
        bot.handle(_msg("reklama matni", user=7))
        self.assertEqual(world.sent_texts()[-1], busy)  # the API's own words, not "Tekshirib bo'lmadi"

    def test_closed_bot(self):
        from app.bot import Bot

        world = CitizenWorld()
        Bot(TOKEN, {42}, client=httpx.Client(transport=httpx.MockTransport(world))).handle(_msg("reklama", user=7))
        self.assertEqual(world.api(), [])
        self.assertIn("ruxsat yo'q", world.sent_texts()[0])

    def test_outbox_and_inspector_decision(self):
        outbox = [{"id": "1" * 12, "kimga": "inspektor", "telegram_id": None, "shikoyat": COMPLAINT,
                   "hisobot": "b" * 12, "matn": f"📨 Yangi fuqaro shikoyati #{COMPLAINT}"},
                  {"id": "2" * 12, "kimga": "fuqaro", "telegram_id": 7, "shikoyat": COMPLAINT, "hisobot": "b" * 12,
                   "matn": "Shikoyatingiz ko'rib chiqildi"}]
        world = CitizenWorld(outbox=outbox)
        bot = _citizen_bot(world, allowed=(42, 43))
        self.assertEqual(bot.deliver(), 2)
        sent = [json.loads(c.content) for c in world.telegram("sendMessage")]
        self.assertEqual([s["chat_id"] for s in sent], [42, 43, 7])
        keys = [b["callback_data"] for row in sent[0]["reply_markup"]["inline_keyboard"] for b in row]
        self.assertEqual(keys, [f"shk:{COMPLAINT}:t", f"shk:{COMPLAINT}:r", "pdf:" + "b" * 12])
        self.assertNotIn("reply_markup", sent[2])  # the citizen gets plain text
        acks = [c for c in world.api() if c.url.path.endswith("/ack")]
        self.assertEqual(len(acks), 2)
        self.assertEqual(acks[0].headers["x-admin-token"], "ADMIN-SECRET")
        bot.handle(_press(f"shk:{COMPLAINT}:t", user=42))
        call = world.api()[-1]
        self.assertEqual((call.url.path, json.loads(call.content)), (f"/api/complaints/{COMPLAINT}",
                                                                     {"qaror": "tasdiqlash"}))
        self.assertEqual(call.headers["x-admin-ism"], "%40insp")
        self.assertIn("tasdiqlandi", world.sent_texts()[-1])
        self.assertNotIn("ADMIN-SECRET", bot._hide("so'rov ADMIN-SECRET bilan"))


class TestBotSurvives(unittest.TestCase):
    """X6 (docs/17): no error stops the bot; nobody would start it again."""

    def test_unexpected_errors_do_not_stop_the_bot(self):
        from app.bot import ERROR, Bot

        world = FakeWorld()

        def broken_api(request):
            if request.url.host == "127.0.0.1":
                world.calls.append(request)
                return httpx.Response(200, content=b"<html>proxy xatosi</html>")  # not JSON: ValueError
            return world(request)

        bot = Bot(TOKEN, {42}, client=httpx.Client(transport=httpx.MockTransport(broken_api)))
        with self.assertLogs("ai17.bot", level="ERROR") as logs:
            bot.handle(_msg("matn"))
            self.assertEqual(world.sent_texts()[-1], ERROR)  # a short answer, no traceback
            bot.handle({"update_id": 9, "message": {}})  # a strange update (no chat): KeyError, caught
            with (
                mock.patch.object(bot, "poll_once", side_effect=RuntimeError(f"bot{TOKEN} ishlamadi")),
                mock.patch("app.bot.time.sleep") as pause,
            ):
                bot.step()  # the loop goes on after a pause
        pause.assert_called_once()
        self.assertEqual(len(logs.output), 3)
        self.assertFalse([line for line in logs.output if TOKEN in line])  # the token never reaches the log
        self.assertNotIn(TOKEN, "".join(world.sent_texts()))


class TestBotWorkers(unittest.TestCase):
    """T2 (docs/17): updates of different users run side by side; one user's updates in order, one at a time."""

    def setUp(self):
        import threading

        from app.bot import Bot

        self.release = threading.Event()
        self.world = FakeWorld()
        self.started = []

        def slow_api(request):
            if request.url.host == "127.0.0.1":
                text = json.loads(request.content)["matn"]
                self.started.append(text)
                if text.startswith("sekin"):
                    self.release.wait(5)  # a long video analysis
            return self.world(request)

        self.bot = Bot(TOKEN, {42, 43}, client=httpx.Client(transport=httpx.MockTransport(slow_api)))

    def tearDown(self):
        self.release.set()
        self.bot.pool.shutdown(wait=True)

    @staticmethod
    def wait_for(cond, timeout=5.0):
        import time

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if cond():
                return True
            time.sleep(0.01)
        return False

    def answers(self):
        return len(self.world.telegram("sendMessage"))

    def test_two_accounts_side_by_side(self):
        self.bot.dispatch(_msg("sekin video", user=42))
        self.bot.dispatch(_msg("tez matn", user=43))
        self.assertTrue(self.wait_for(lambda: self.answers() == 1))  # 43 is answered while 42 still waits
        self.assertEqual(set(self.started), {"sekin video", "tez matn"})
        self.release.set()
        self.assertTrue(self.wait_for(lambda: self.answers() == 2))

    def test_one_account_stays_in_order(self):
        import time

        self.bot.dispatch(_msg("sekin birinchi", user=42))
        self.bot.dispatch(_msg("ikkinchi", user=42))
        self.assertTrue(self.wait_for(lambda: self.started == ["sekin birinchi"]))
        time.sleep(0.2)
        self.assertEqual(self.started, ["sekin birinchi"])  # the second waits for the first
        self.release.set()
        self.assertTrue(self.wait_for(lambda: self.answers() == 2))
        self.assertEqual(self.started, ["sekin birinchi", "ikkinchi"])
        self.assertEqual(self.bot.queues, {})  # nothing left behind

if __name__ == "__main__":
    unittest.main()


class TestBotProfile(unittest.TestCase):
    """app/bot_profile.py: the profile is set through the Bot API, within Telegram's limits, and never breaks the bot."""

    def test_texts_fit_telegram_limits(self):
        from app import bot_profile as p

        self.assertLessEqual(len(p.NAME), 64)
        self.assertLessEqual(len(p.SHORT_DESCRIPTION), 120)
        self.assertLessEqual(len(p.DESCRIPTION), 512)
        for c in p.CITIZEN_COMMANDS + p.INSPECTOR_COMMANDS:
            self.assertRegex(c["command"], r"^[a-z0-9_]{1,32}$")
            self.assertLessEqual(len(c["description"]), 256)
        self.assertNotIn("kanal", [c["command"] for c in p.CITIZEN_COMMANDS])  # inspector-only command
        self.assertTrue(p.AVATAR.exists())
        self.assertEqual(p.AVATAR.read_bytes()[:2], b"\xff\xd8")  # setMyProfilePhoto takes a static JPG

    def test_apply_sets_texts_menus_and_no_groups(self):
        from app.bot_profile import apply_profile

        world = FakeWorld()
        done = apply_profile(_bot(world, allowed=(42, 43)))
        self.assertIn("nom", done)
        self.assertEqual(json.loads(world.telegram("setMyName")[0].content), {"name": "AdNazorat"})
        self.assertEqual(json.loads(world.telegram("setMySettings")[0].content), {"can_join_groups": False})
        scopes = [json.loads(c.content)["scope"] for c in world.telegram("setMyCommands")]
        self.assertEqual(scopes, [{"type": "all_private_chats"}, {"type": "chat", "chat_id": 42},
                                  {"type": "chat", "chat_id": 43}])

    def test_unchanged_text_is_not_sent_again(self):
        from app.bot_profile import NAME, apply_profile

        class Same(FakeWorld):
            def __call__(self, request):
                if str(request.url).endswith("/getMyName"):
                    self.calls.append(request)
                    return httpx.Response(200, json={"ok": True, "result": {"name": NAME}})
                return super().__call__(request)

        world = Same()
        apply_profile(_bot(world))
        self.assertEqual(world.telegram("setMyName"), [])

    def test_errors_are_logged_not_raised(self):
        class Refuses(FakeWorld):
            def __call__(self, request):
                self.calls.append(request)
                return httpx.Response(400, json={"ok": False, "description": "Bad Request: chat not found"})

        world = Refuses()
        bot = _bot(world)
        bot.profile()  # no exception
        from app.bot_profile import apply_profile

        self.assertEqual(apply_profile(bot), [])

    def test_photo_upload_is_multipart_static_jpg(self):
        from app.bot_profile import upload_photo

        world = FakeWorld()
        upload_photo(_bot(world))
        call = world.telegram("setMyProfilePhoto")[0]
        self.assertIn(b'"type": "static"', call.content)
        self.assertIn(b"attach://rasm", call.content)
        self.assertIn(b'name="rasm"', call.content)

    def test_citizen_start_greets(self):
        world = FakeWorld()
        from app.bot import Bot

        bot = Bot(TOKEN, {42}, client=httpx.Client(transport=httpx.MockTransport(world)), citizens=True)
        bot.handle(_msg("/start", user=7))
        self.assertTrue(world.sent_texts()[0].startswith("Assalomu alaykum! AdNazorat"))


class TestBotShowsApiReason(unittest.TestCase):
    def test_502_post_not_fetched_is_explained(self):
        class NoPost(FakeWorld):
            def __call__(self, request):
                if request.url.path == "/api/analyze/url":
                    self.calls.append(request)
                    return httpx.Response(502, json={"detail": "Post olinmadi: kanal ochiq emas"})
                return super().__call__(request)

        world = NoPost()
        _bot(world).handle(_msg("https://t.me/texnomart/18376"))
        self.assertEqual(world.sent_texts(), ["Post olinmadi: kanal ochiq emas"])


class TestLinksTheBotCannotOpen(unittest.TestCase):
    def test_tiktok_link_is_not_analysed_as_text(self):
        from app.bot import LINK_CANNOT_OPEN

        for user, allowed in ((42, (42,)), (7, (42,))):
            world = CitizenWorld()
            from app.bot import Bot

            bot = Bot(TOKEN, set(allowed), client=httpx.Client(transport=httpx.MockTransport(world)), citizens=True)
            bot.handle(_msg("https://www.tiktok.com/@shop/video/7400000000000000000", user=user))
            self.assertEqual(world.api(), [])
            self.assertEqual(world.sent_texts(), [LINK_CANNOT_OPEN])

    def test_channel_link_asks_for_a_post(self):
        from app.bot import link_problem

        self.assertIn("/kanal texnomart", link_problem("https://t.me/texnomart", True))
        self.assertIn("https://t.me/texnomart/123", link_problem("https://t.me/texnomart", False))
        self.assertIsNone(link_problem("https://t.me/texnomart/18376", False))
        self.assertIsNone(link_problem("iPhone 899$ https://shop.uz/a", False))  # text with a link is ad text

    def test_citizen_answer_shows_info_before_the_question(self):
        world = FakeWorld()
        bot = _bot(world)
        r = httpx.Response(200, json={"qoralama": "a" * 12, "holat": "rozilik_kutilmoqda", "xabar": "Yuboraymi?",
                                      "malumot": "🔎 Topildi\n\n🛡 Huquqlaringiz"})
        bot.citizen_answer(900, 7, r)
        self.assertTrue(world.sent_texts()[0].startswith("🔎 Topildi"))
        self.assertTrue(world.sent_texts()[0].endswith("Yuboraymi?"))


class TestInstagramLinks(unittest.TestCase):
    """The bot sends Instagram links to the API (its Graph API token); a link without the account makes it ask."""

    REEL = "https://www.instagram.com/reel/DX0uISSxAoF/"

    def test_inspector_reel_without_account_asks_then_checks(self):
        from app.bot import IG_ASK

        world = FakeWorld()
        orig = world.__call__

        def api(request):  # the monitored accounts do not have the post: 422
            if request.url.path == "/api/analyze/url" and "akkaunt" not in json.loads(request.content):
                world.calls.append(request)
                return httpx.Response(422, json={"detail": "Post kuzatuvdagi Instagram akkauntlari ichida topilmadi"})
            return orig(request)

        bot = _bot(world)
        bot.http = httpx.Client(transport=httpx.MockTransport(api))
        bot.handle(_msg(self.REEL))
        self.assertEqual(json.loads(world.api()[0].content), {"havola": self.REEL})  # monitored accounts first
        self.assertEqual(world.sent_texts(), [IG_ASK])
        bot.handle(_msg("@Casino_UZ"))
        call = world.api()[1]
        self.assertEqual(call.url.path, "/api/analyze/url")
        self.assertEqual(json.loads(call.content), {"havola": self.REEL, "akkaunt": "casino_uz"})
        self.assertIn("QIZIL", world.sent_texts()[-1])

    def test_link_with_account_is_checked_at_once(self):
        world = FakeWorld()
        _bot(world).handle(_msg("https://www.instagram.com/casino_uz/reel/DX0uISSxAoF/?igsh=x"))
        self.assertEqual(json.loads(world.api()[0].content)["akkaunt"], "casino_uz")

    def test_reel_found_among_monitored_accounts_needs_no_question(self):
        world = FakeWorld()
        _bot(world).handle(_msg(self.REEL))
        self.assertEqual(json.loads(world.api()[0].content), {"havola": self.REEL})
        self.assertIn("QIZIL", world.sent_texts()[-1])

    def test_other_message_drops_the_question(self):
        world = FakeWorld()
        bot = _bot(world)
        bot.ig_waiting[42] = (self.REEL, time.monotonic() + 600)  # the bot asked for the account
        bot.handle(_msg("iPhone 15 Pro atigi 899$!"))  # not an account name: an ad text, analysed as usual
        self.assertEqual(world.api()[0].url.path, "/api/analyze/text")
        bot.handle(_msg("casino_uz"))  # the question is gone: a plain word is ad text now
        self.assertEqual(world.api()[1].url.path, "/api/analyze/text")

    def test_citizen_reel_goes_to_the_gate_with_account(self):
        world = CitizenWorld()
        bot = _citizen_bot(world)
        bot.ig_waiting[7] = (self.REEL, time.monotonic() + 600)  # the bot asked for the account
        bot.handle(_msg("casino_uz", user=7))
        call = world.api()[0]
        self.assertEqual(call.url.path, "/api/complaints/submit/text")
        body = json.loads(call.content)
        self.assertEqual((body["telegram_id"], body["havola"], body["akkaunt"]), (7, self.REEL, "casino_uz"))

    def test_account_link_asks_for_a_post(self):
        world = FakeWorld()
        _bot(world).handle(_msg("https://www.instagram.com/casino_uz/"))
        self.assertEqual(world.api(), [])
        self.assertIn("post yoki reel havolasini", world.sent_texts()[0])


class TestWhatWasChecked(unittest.TestCase):
    def test_report_says_what_was_read(self):
        from app.bot import checked_line, format_report

        self.assertIn("video 17 s (nutq va 5 ta kadr", checked_line(
            {"kirish_turi": "video", "video": {"davomiylik_s": 17.0, "olingan_kadrlar": 5}}))
        self.assertEqual(checked_line({"kirish_turi": "havola", "ocr": {}, "matn": "TO'YDAN KEYIN.."}),
                         "Tekshirildi: rasm (OCR) va matn, 15 belgi")
        text = format_report({"daraja": "YASHIL", "kirish_turi": "havola", "matn": "x",
                              "dalil": {"video_qolda": "Video tekshirilmadi (katta video)"}})
        self.assertIn("⚠️ <i>Video tekshirilmadi", text)

    def test_private_channel_link_asks_for_a_forward(self):
        from app.bot import PRIVATE_POST, link_problem

        self.assertEqual(link_problem("https://t.me/c/2458025585/7016", True), PRIVATE_POST)
        self.assertEqual(link_problem("https://t.me/c/2458025585/7016", False), PRIVATE_POST)


class TestPremiumMessages(unittest.TestCase):
    def test_html_is_escaped_and_marked_up(self):
        from app.bot import format_report

        rep = dict(_report(), kategoriya="a<b>", topilmalar=[dict(_report()["topilmalar"][0], nomi="x < y & z")])
        text = format_report(rep)
        self.assertIn("x &lt; y &amp; z", text)
        self.assertIn("a&lt;b&gt;", text)
        self.assertIn("<blockquote expandable>", text)

    def test_plain_messages_are_escaped_and_sent_as_html(self):
        world = FakeWorld()
        _bot(world).send(900, "a < b")
        sent = json.loads(world.telegram("sendMessage")[0].content)
        self.assertEqual((sent["text"], sent["parse_mode"]), ("a &lt; b", "HTML"))

    def test_citizen_answer_markup(self):
        from app.bot import citizen_html

        t = citizen_html({"xabar": "Yuboraymi?", "daraja": "QIZIL", "kategoriya_nomi": "Qimor",
                          "malumot": "🔎 Reklamada topilgan belgilar:\n• X\n\nBu yuridik xulosa emas: xodim."})
        self.assertTrue(t.startswith("🔴 <b>Qimor</b>"))
        self.assertIn("<b>🔎 Reklamada topilgan belgilar:</b>", t)
        self.assertIn("<i>ℹ️ Bu yuridik xulosa emas: xodim.</i>", t)
        self.assertTrue(t.endswith("Yuboraymi?"))


class TestProgress(unittest.TestCase):
    def test_slow_check_shows_steps_then_removes_the_message(self):
        from app import bot as botmod

        world = FakeWorld()
        b = _bot(world)
        with mock.patch.object(botmod.Progress, "SHOW_AFTER_S", 0.0), mock.patch.object(botmod.Progress, "TICK_S", 0.05):
            orig = world.__call__

            def tg(request):
                if str(request.url).endswith("/sendMessage"):
                    world.calls.append(request)
                    return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})
                return orig(request)

            b.http = httpx.Client(transport=httpx.MockTransport(tg))
            with botmod.Progress(b, 900, "Video tekshirilmoqda", "Fayl olinmoqda") as pr:
                time.sleep(0.2)
                pr.next("Nutq o'qilmoqda")
                time.sleep(0.1)
        first = json.loads(world.telegram("sendMessage")[0].content)["text"]
        self.assertIn("Video tekshirilmoqda", first)
        edits = [json.loads(c.content)["text"] for c in world.telegram("editMessageText")]
        self.assertTrue(any("✅ Fayl olinmoqda" in t and "Nutq o'qilmoqda" in t for t in edits))
        self.assertEqual(json.loads(world.telegram("deleteMessage")[0].content)["message_id"], 77)

    def test_fast_check_shows_nothing(self):
        from app.bot import Progress

        world = FakeWorld()
        with Progress(_bot(world), 900, "Matn", "Tekshirilmoqda"):
            pass
        time.sleep(0.05)
        self.assertEqual(world.telegram("sendMessage"), [])

    def test_inspector_video_follows_the_background_job(self):
        world = FakeWorld()
        rep = _report()

        def api(request):
            if request.url.path == "/api/analyze/video":
                world.calls.append(request)
                return httpx.Response(202, json={"id": "j1", "holat": "kutilmoqda", "bosqich": "kutilmoqda"})
            if request.url.path == "/api/vazifa/j1":
                world.calls.append(request)
                return httpx.Response(200, json={"id": "j1", "holat": "tayyor", "natija": rep})
            return world(request)

        b = _bot(world)
        b.http = httpx.Client(transport=httpx.MockTransport(api))
        b.handle(_msg("", video={"file_id": "v", "file_size": 1000, "mime_type": "video/mp4"}))
        call = [c for c in world.api() if c.url.path == "/api/analyze/video"][0]
        self.assertEqual(call.url.params["fon"], "true")
        self.assertIn("QIZIL", world.sent_texts()[-1])


class TestApiRestart(unittest.TestCase):
    """The API restarting while a material is checked: the bot waits and resends instead of "Tekshirib bo'lmadi"."""

    def test_cut_off_analysis_is_resent_after_the_restart(self):
        from app import bot as botmod

        world = FakeWorld()
        state = {"n": 0}

        def api(request):
            if request.url.host == "127.0.0.1":
                state["n"] += 1
                if state["n"] == 1:
                    raise httpx.RemoteProtocolError("Server disconnected", request=request)
                if state["n"] == 2:
                    raise httpx.ConnectError("refused", request=request)
            return world(request)

        b = _bot(world)
        b.http = httpx.Client(transport=httpx.MockTransport(api))
        with mock.patch.object(botmod, "API_RETRY_S", 0.0):
            b.handle(_msg("iPhone 15 Pro atigi 899$!"))
        self.assertIn("QIZIL", world.sent_texts()[-1])

    def test_no_api_says_so(self):
        from app import bot as botmod

        world = FakeWorld()

        def api(request):
            if request.url.host == "127.0.0.1":
                raise httpx.ConnectError("refused", request=request)
            return world(request)

        b = _bot(world)
        b.http = httpx.Client(transport=httpx.MockTransport(api))
        with mock.patch.object(botmod, "API_RETRY_S", 0.0), mock.patch.object(botmod, "API_RESTART_WAIT_S", 0.05):
            b.handle(_msg("iPhone 15 Pro atigi 899$!"))
        self.assertEqual(world.sent_texts()[-1], botmod.API_DOWN_TEXT)

    def test_lost_video_job_is_reported_at_once(self):
        from app.bot import API_DOWN_TEXT

        world = FakeWorld()

        def api(request):
            if request.url.path == "/api/analyze/video":
                return httpx.Response(202, json={"id": "j1", "holat": "ishlamoqda", "bosqich": "nutq o'qilmoqda"})
            if request.url.path == "/api/vazifa/j1":
                return httpx.Response(404, json={"detail": "Vazifa topilmadi"})
            return world(request)

        b = _bot(world)
        b.http = httpx.Client(transport=httpx.MockTransport(api))
        t0 = time.monotonic()
        b.handle(_msg("", video={"file_id": "v", "file_size": 1000, "mime_type": "video/mp4"}))
        self.assertLess(time.monotonic() - t0, 5)
        self.assertEqual(world.sent_texts()[-1], API_DOWN_TEXT)
