"""Telegram bot (app/bot.py) without network: Telegram and the API are mocked with httpx.MockTransport."""
import json
import unittest
from pathlib import Path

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
        self.assertTrue(text.startswith("🔴 QIZIL"))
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


if __name__ == "__main__":
    unittest.main()
