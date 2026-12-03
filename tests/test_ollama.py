"""Ollama provider (app/llm.py OllamaBackend) with a mocked HTTP API: the same prompt and JSON schema as Claude,
structured output, one retry, fallback to the rules with the reason, images or OCR text, provider labels."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MODEL = "qwen3:1.7b"
VAPE = "Elektron sigaret endi do'konimizda! Yetkazib berish bepul, buyurtma bering"
CREDIT = "Kredit 5 daqiqada kartangizga! Hech qanday hujjatsiz, eng past foiz faqat bizda. Ariza qoldiring!"


def ollama(content=None, fail=None, vision=False):  # noqa: C901
    """Mock Ollama: /api/chat answers `content` (str or callable), /api/show gives capabilities, /api/tags the model."""
    import httpx

    calls = []

    def handler(request):
        if fail == "connect":
            raise httpx.ConnectError("Connection refused")
        path = request.url.path
        if fail == "timeout" and path == "/api/chat":
            calls.append("timeout")
            raise httpx.ReadTimeout("timed out")
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL}]})
        if path == "/api/show":
            caps = ["completion", "vision"] if vision else ["completion", "thinking"]
            return httpx.Response(200, json={"capabilities": caps})
        body = json.loads(request.content)
        calls.append(body)
        text = content(len(calls)) if callable(content) else content
        return httpx.Response(200, json={"message": {"role": "assistant", "content": text},
                                         "prompt_eval_count": 1200, "eval_count": 80})

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


def answer(findings=(), reklama="reklama", kategoriya="moliya_kredit"):
    return json.dumps({"reklama": reklama, "kategoriya": kategoriya, "topilmalar": list(findings)}, ensure_ascii=False)


class TestOllamaBackend(unittest.TestCase):
    def setUp(self):
        from app.rules import get_engine

        self.engine = get_engine()

    def backend(self, client):
        from app.llm import OllamaBackend

        return OllamaBackend(MODEL, url="http://ollama.test", client=client)

    def test_valid_json_same_prompt_and_schema(self):
        from app.llm import output_schema, resolve, system_prompt

        found = {"qoida_id": "R-YASHIRIN-SHART", "modda": 16, "daraja": "SARIQ", "iqtibos": "",
                 "parcha": "Hech qanday hujjatsiz", "izoh": "Shartlar ko'rsatilmagan."}
        client, calls = ollama(answer([found]))
        res = self.engine.analyze(CREDIT, force=True)
        before = {f.rule_id for f in res.findings}
        out, stats = resolve(CREDIT, res, {"llm_majburiy": True}, self.backend(client), self.engine, "local")
        body = calls[0]
        self.assertEqual(body["format"], output_schema(self.engine))  # structured output: the JSON schema
        self.assertEqual(body["options"]["temperature"], 0)
        self.assertEqual(body["messages"][0]["content"], system_prompt(self.engine))  # one prompt for all providers
        self.assertIn("QONUN MATNI (data/law", body["messages"][0]["content"])
        self.assertIs(body["think"], False)
        self.assertIn("<ad_payload>", body["messages"][1]["content"])
        # the answer + one claim check per new finding with an excerpt (same provider, free locally)
        self.assertEqual((stats["chaqiruvlar"], stats["provayder"], stats["narx_usd"]), (2, f"Lokal: {MODEL}", 0.0))
        self.assertEqual(stats["model"], MODEL)
        self.assertTrue(stats["llm_ms"] >= 0)
        if "R-YASHIRIN-SHART" not in before:
            self.assertIn("R-YASHIRIN-SHART", {f.rule_id for f in out.findings})

    def test_invented_article_goes_through_the_same_guard(self):
        from app.llm import resolve

        bad = {"qoida_id": "R-YASHIRIN-SHART", "modda": 99, "daraja": "QIZIL", "iqtibos": "o'ylab topilgan iqtibos",
               "parcha": "", "izoh": "x"}
        client, _ = ollama(answer([bad]))
        res = self.engine.analyze(CREDIT, force=True)
        out, stats = resolve(CREDIT, res, {"llm_majburiy": True}, self.backend(client), self.engine, "local")
        self.assertEqual(stats["oylab_topilgan_modda"], 1)
        self.assertEqual(stats["tasdiqlanmagan_iqtibos"], 1)
        f = next((f for f in out.findings if f.rule_id == "R-YASHIRIN-SHART" and f.signal == "llm"), None)
        if f is not None:
            self.assertEqual(f.level, "SARIQ")  # never QIZIL from an unverified LLM finding

    def test_broken_json_retries_once_then_rules(self):
        from app.llm import resolve

        client, calls = ollama("{bu json emas")
        res = self.engine.analyze(CREDIT, force=True)
        level = res.level
        out, stats = resolve(CREDIT, res, {"llm_majburiy": True}, self.backend(client), self.engine, "local")
        self.assertEqual(len(calls), 2)  # one retry
        self.assertEqual(stats["xato"], 1)
        self.assertIn("javob buzilgan", stats["zaxira_sababi"])
        self.assertEqual(out.level, level)  # the rules result stays
        self.assertTrue(any("LLM ishlamadi" in n.text for n in out.notes))

    def test_second_attempt_can_succeed(self):
        from app.llm import resolve

        client, calls = ollama(lambda n: "{buzuq" if n == 1 else answer())
        res = self.engine.analyze(CREDIT, force=True)
        _, stats = resolve(CREDIT, res, {"llm_majburiy": True}, self.backend(client), self.engine, "local")
        self.assertEqual((len(calls), stats.get("xato"), stats["urinishlar"]), (2, None, 2))

    def test_no_connection_falls_back(self):
        from app.llm import LLMError, resolve

        client, _ = ollama(fail="connect")
        b = self.backend(client)
        self.assertFalse(b.available())
        with self.assertRaisesRegex(LLMError, "ulanib bo'lmadi"):
            b.complete("s", "u", {"type": "object"})
        res = self.engine.analyze(CREDIT, force=True)
        out, stats = resolve(CREDIT, res, {"llm_majburiy": True}, b, self.engine, "local")
        self.assertEqual(stats["xato"], 1)
        self.assertIn("ulanib bo'lmadi", stats["zaxira_sababi"])

    def test_images_or_ocr_text(self):
        client, calls = ollama(json.dumps({"video_turi": "reklama_yoq", "reklama_qismlari": []}), vision=True)
        blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}},
                  {"type": "text", "text": "Kadr 00:00"}]
        self.backend(client).complete("s", blocks, {"type": "object"})
        self.assertEqual(calls[0]["messages"][1]["images"], ["QUJD"])
        client, calls = ollama(json.dumps({"video_turi": "reklama_yoq", "reklama_qismlari": []}), vision=False)
        self.backend(client).complete("s", blocks, {"type": "object"})
        self.assertNotIn("images", calls[0]["messages"][1])

    def test_prompt_a_uses_ocr_text_when_the_model_cannot_see(self):
        from app.video_ads import prompt_a_content

        with tempfile.TemporaryDirectory() as d:
            frames = [{"indeks": 0, "vaqt_s": 0.0}, {"indeks": 1, "vaqt_s": 5.0}]
            transcript = {"til": "uz", "segmentlar": [{"boshlanish": 0, "tugash": 3, "matn": "salom"}]}
            content = prompt_a_content(frames, Path(d), transcript, 10.0, "v.mp4", vision=False,
                                       frame_texts={1: ["DEMOBET bonus 100%"]})
        texts = [b["text"] for b in content]
        self.assertFalse(any(b["type"] == "image" for b in content))
        self.assertIn("Kadr 00:05 (OCR matni): DEMOBET bonus 100%", texts)
        self.assertIn("Kadr 00:00 (OCR matni): (kadrda matn o'qilmadi)", texts)


class TestSlowProvider(unittest.TestCase):
    def test_timeout_message_and_one_minute_rules(self):
        from fastapi.testclient import TestClient

        import app.llm as llm
        from app.api import create_app

        client, calls = ollama(fail="timeout")
        real = llm.OllamaBackend
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"OLLAMA_MODEL": MODEL}), \
                mock.patch.object(llm, "OllamaBackend", side_effect=lambda model=None, **kw: real(
                    model, url="http://ollama.test", client=client, timeout=1)):
            c = TestClient(create_app(data_dir=d, model_path="", llm_mode="ollama"))
            r1 = c.post("/api/analyze/text", json={"matn": CREDIT}).json()
            n = len(calls)
            r2 = c.post("/api/analyze/text", json={"matn": CREDIT}).json()
        self.assertEqual(n, 1)  # no retry after a timeout: it would only time out again (docs/17, T3)
        self.assertIn("vaqti tugadi", r1["rejim"]["zaxira_sababi"])
        self.assertEqual(r1["rejim"]["provayder"], "Qoidalar (zaxira)")
        self.assertEqual(len(calls), n)  # the next request does not wait for the slow provider
        self.assertEqual(r2["rejim"]["provayder"], "Qoidalar (zaxira)")
        self.assertIn("vaqti tugadi", r2["rejim"]["zaxira_sababi"])


    def test_default_timeout_is_90_seconds_and_broken_json_still_retries(self):
        from app.llm import OllamaBackend

        client, _ = ollama(content="{}")
        with mock.patch.dict(os.environ, {"OLLAMA_TIMEOUT": ""}):
            self.assertEqual(OllamaBackend(MODEL, url="http://ollama.test", client=client).timeout, 90.0)
        with mock.patch.dict(os.environ, {"OLLAMA_TIMEOUT": "30"}):
            self.assertEqual(OllamaBackend(MODEL, url="http://ollama.test", client=client).timeout, 30.0)
        client, calls = ollama(content="buzilgan json")
        with self.assertRaises(Exception):
            OllamaBackend(MODEL, url="http://ollama.test", client=client).complete("s", "u", {"type": "object"})
        self.assertEqual(len(calls), 2)  # a broken answer is still asked once more

class TestModesAndLabels(unittest.TestCase):
    def test_mode_names(self):
        from app.llm import normalize_mode, provider_label

        self.assertEqual([normalize_mode(m) for m in ("claude", "ollama", "rules", "local", "none", "x", None)],
                         ["claude", "local", "none", "local", "none", "none", "none"])
        self.assertEqual(provider_label("ollama", MODEL), f"Lokal: {MODEL}")
        self.assertEqual(provider_label("claude"), "Claude")
        self.assertEqual(provider_label("rules"), "Qoidalar")
        self.assertEqual(provider_label("ollama", fallback=True), "Qoidalar (zaxira)")

    def test_server_does_not_fail_when_ollama_is_down(self):
        from fastapi.testclient import TestClient

        from app.api import create_app

        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"OLLAMA_URL": "http://127.0.0.1:9",
                                                                              "OLLAMA_MODEL": MODEL}):
            c = TestClient(create_app(data_dir=d, model_path="", llm_mode="ollama"))
            r = c.post("/api/analyze/text", json={"matn": VAPE})
            self.assertEqual(r.status_code, 200)
            rep = r.json()
            self.assertEqual(rep["daraja"], "QIZIL")  # the rules still work
            self.assertEqual(rep["rejim"]["provayder"], "Qoidalar (zaxira)")
            self.assertIn("Ollama", rep["rejim"]["zaxira_sababi"])
            self.assertEqual(c.get("/api/health").json()["rejim"]["sozlangan"], "local")

    def test_report_records_the_local_provider(self):
        from app.api import create_app
        from app.llm import OllamaBackend, resolve

        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"OLLAMA_MODEL": MODEL}):
            app = create_app(data_dir=d, model_path="", llm_mode="ollama")
            svc = app.state.svc
            client, _ = ollama(answer())
            b = OllamaBackend(MODEL, url="http://ollama.test", client=client)
            svc._resolver = lambda t, r, m: resolve(t, r, {**m, "llm_majburiy": True}, b, svc.engine, "local")
            rep = svc.analyze_text(CREDIT)
        self.assertEqual(rep["rejim"]["provayder"], f"Lokal: {MODEL}")
        self.assertEqual(rep["rejim"]["llm_model"], MODEL)
        self.assertEqual(rep["llm"]["provayder"], f"Lokal: {MODEL}")
        self.assertEqual(rep["llm"]["narx_usd"], 0.0)


if __name__ == "__main__":
    unittest.main()


BANK = ("Kredit: yillik foiz stavkasi 24%, muddati 36 oy, boshlang'ich to'lov yo'q. Bank Markaziy bank litsenziyasi "
        "asosida ishlaydi. Shartlar bilan bank saytida tanishing.")
# what qwen3:1.7b answered for this lawful ad in the live run: a quote that is not in the law text
GUESS = {"qoida_id": "R-LITSENZIYA", "modda": 16, "daraja": "SARIQ", "iqtibos": "Bank Markaziy bank litsenziyasi asosida ishlaydi",
         "parcha": "Bank Markaziy bank litsenziyasi asosida ishlaydi",
         "izoh": "Reklamaning davlat tilidagi varianti bormi?"}


class TestUnverifiedGuesses(unittest.TestCase):
    """Leader: an unverified LLM finding never raises the level; it is shown apart (every provider the same)."""

    def run_app(self, backend_factory):
        from fastapi.testclient import TestClient

        from app.api import create_app
        from app.llm import resolve

        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        app = create_app(data_dir=d.name, model_path="", llm_mode="ollama")
        svc = app.state.svc
        backend = backend_factory()
        svc._resolver = lambda t, r, m: resolve(t, r, {**m, "llm_majburiy": True}, backend, svc.engine, "local")
        c = TestClient(app)
        rep = c.post("/api/analyze/text", json={"matn": BANK}).json()
        return rep, c.get(f"/api/reports/{rep['id']}/html").text

    def check(self, rep, html):
        self.assertEqual(rep["daraja"], "YASHIL")
        self.assertEqual(rep["topilmalar"], [])
        self.assertIsNone(rep["sanksiya"])
        self.assertEqual(len(rep["taxminlar"]), 1)
        t = rep["taxminlar"][0]
        self.assertEqual((t["qoida_id"], t["llm_darajasi"]), ("R-LITSENZIYA", "SARIQ"))
        self.assertTrue(any("iqtibos" in p for p in t["muammolar"]))
        self.assertIn("Tekshirilmagan taxminlar (xavf bahosiga ta&#x27;sir qilmaydi)", html.replace("'", "&#x27;"))
        self.assertIn("R-LITSENZIYA", html)

    def test_lawful_bank_ad_stays_green_with_ollama(self):
        from app.llm import OllamaBackend

        rep, html = self.run_app(lambda: OllamaBackend(MODEL, url="http://ollama.test",
                                                       client=ollama(answer([GUESS], reklama="reklama"))[0]))
        self.check(rep, html)
        self.assertEqual(rep["taxminlar"][0]["provayder"], f"Lokal: {MODEL}")

    def test_lawful_bank_ad_stays_green_with_claude(self):
        from app.llm import LLMReply

        class FakeClaude:
            name, label, model, vision = "claude", "Claude", "claude-opus-5-5", True

            def complete(self, system, user, schema):
                return LLMReply(json.loads(answer([GUESS])), self.model, {"input_tokens": 10, "output_tokens": 5}, 0.0, 1.0)

        rep, html = self.run_app(FakeClaude)
        self.check(rep, html)
        self.assertEqual(rep["taxminlar"][0]["provayder"], "Claude")
