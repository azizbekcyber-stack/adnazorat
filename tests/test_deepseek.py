"""DeepSeek provider (app/llm.py DeepSeekBackend) with a mocked API: the same prompt as Claude, json_object mode with
the schema in the prompt and a code-side schema check, one retry, fallback to the rules, no key leaks, images, cost."""
import datetime as dt
import json
import os
import tempfile
import unittest
from unittest import mock

KEY = "sk-deepseek-test-SECRET-123"
CREDIT = "Kredit 5 daqiqada kartangizga! Hech qanday hujjatsiz, eng past foiz faqat bizda. Ariza qoldiring!"


def api(contents, status=200, text=None):
    """Mock DeepSeek: answers the given contents in order (str or None for blank)."""
    import httpx

    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append((request, body))
        if callable(status):
            st = status(len(calls), body)
        else:
            st = status
        if st != 200:
            return httpx.Response(st, text=text or json.dumps({"error": {"message": f"bad request {KEY}"}}))
        c = contents[min(len(calls), len(contents)) - 1]
        return httpx.Response(200, json={"model": body["model"], "choices": [
            {"finish_reason": "stop", "message": {"role": "assistant", "content": c}}],
            "usage": {"prompt_tokens": 12000, "prompt_cache_hit_tokens": 10000, "completion_tokens": 200}})

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


def answer(findings=()):
    return json.dumps({"reklama": "reklama", "kategoriya": "moliya_kredit", "topilmalar": list(findings)})


class TestDeepSeek(unittest.TestCase):
    def setUp(self):
        from app.rules import get_engine

        self.engine = get_engine()

    def backend(self, client, model="deepseek-flash"):
        from app.llm import DeepSeekBackend

        return DeepSeekBackend(model, key=KEY, url="https://deepseek.test", client=client)

    def test_request_shape_same_prompt_schema_check(self):
        from app.llm import output_schema, resolve, system_prompt

        client, calls = api([answer()])
        res = self.engine.analyze(CREDIT, force=True)
        _, stats = resolve(CREDIT, res, {"llm_majburiy": True}, self.backend(client), self.engine, "deepseek")
        req, body = calls[0]
        self.assertEqual(req.url.path, "/chat/completions")
        self.assertEqual(req.headers["authorization"], f"Bearer {KEY}")
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual((body["temperature"], body["thinking"]), (0, {"type": "disabled"}))
        sys_text = body["messages"][0]["content"]
        self.assertTrue(sys_text.startswith(system_prompt(self.engine)))  # one prompt for all providers
        self.assertIn("json", sys_text.lower())
        self.assertIn(json.dumps(output_schema(self.engine), ensure_ascii=False), sys_text)
        self.assertEqual((stats["provayder"], stats["chaqiruvlar"]), ("DeepSeek: deepseek-flash", 1))
        self.assertEqual(stats["kirish_tokenlar"], 12000)
        self.assertGreater(stats["narx_usd"], 0)

    def test_blank_then_valid_is_retried(self):
        client, calls = api(["   ", answer()])
        reply = self.backend(client).complete("s", "u", {"type": "object"})
        self.assertEqual((len(calls), reply.attempts), (2, 2))

    def test_schema_mismatch_falls_back_to_rules(self):
        from app.llm import resolve

        bad = json.dumps({"reklama": "balki", "kategoriya": "moliya_kredit", "topilmalar": []})
        client, calls = api([bad, bad])
        res = self.engine.analyze(CREDIT, force=True)
        level = res.level
        out, stats = resolve(CREDIT, res, {"llm_majburiy": True}, self.backend(client), self.engine, "deepseek")
        self.assertEqual(len(calls), 2)
        self.assertEqual(stats["xato"], 1)
        self.assertIn("sxemaga mos emas", stats["zaxira_sababi"])
        self.assertEqual(out.level, level)

    def test_thinking_field_refused_is_dropped(self):
        client, calls = api([answer()], status=lambda n, body: 400 if "thinking" in body else 200,
                            text='{"error": {"message": "unknown field thinking"}}')
        self.backend(client).complete("s", "u", {"type": "object"})
        self.assertIn("thinking", calls[0][1])
        self.assertNotIn("thinking", calls[1][1])

    def test_bad_key_and_no_leak(self):
        from app.llm import LLMError

        client, calls = api([answer()], status=401)
        with self.assertRaisesRegex(LLMError, "kaliti yaroqsiz") as cm:
            self.backend(client).complete("s", "u", {"type": "object"})
        self.assertEqual(len(calls), 1)  # not retried
        self.assertNotIn(KEY, str(cm.exception))
        client, _ = api([answer()], status=500)
        with self.assertRaises(LLMError) as cm:
            self.backend(client).complete("s", "u", {"type": "object"})
        self.assertNotIn(KEY, str(cm.exception))

    def test_images(self):
        blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}},
                  {"type": "text", "text": "Kadr 00:00"}]
        client, calls = api([answer()])
        b = self.backend(client)
        self.assertTrue(b.vision)
        b.complete("s", blocks, {"type": "object"})
        parts = calls[0][1]["messages"][1]["content"]
        self.assertEqual(parts[0], {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}})
        client, calls = api([answer()])
        pro = self.backend(client, "deepseek-v4-pro")
        self.assertFalse(pro.vision)  # no images: the video sends OCR text instead
        pro.complete("s", blocks, {"type": "object"})
        self.assertEqual([p["type"] for p in calls[0][1]["messages"][1]["content"]], ["text"])

    def test_cost_peak_and_off_peak(self):
        from app.llm import deepseek_cost

        u = {"input_tokens": 1_000_000, "cache_read_input_tokens": 0, "output_tokens": 1_000_000}
        peak = deepseek_cost("deepseek-flash", u, dt.datetime(2026, 12, 2, 7, 0, tzinfo=dt.timezone.utc))
        off = deepseek_cost("deepseek-flash", u, dt.datetime(2026, 12, 2, 15, 0, tzinfo=dt.timezone.utc))
        self.assertAlmostEqual(peak, 1.5)
        self.assertAlmostEqual(off, 0.75)

    def test_schema_check(self):
        from app.llm import output_schema, schema_check

        s = output_schema(self.engine)
        self.assertEqual(schema_check(json.loads(answer()), s), [])
        self.assertTrue(schema_check({"reklama": "reklama"}, s))
        self.assertTrue(schema_check({"reklama": "reklama", "kategoriya": "x", "topilmalar": []}, s))

    def test_no_key_server_uses_rules(self):
        from fastapi.testclient import TestClient

        from app.api import create_app

        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""}):
            c = TestClient(create_app(data_dir=d, model_path="", llm_mode="deepseek"))
            rep = c.post("/api/analyze/text", json={"matn": CREDIT}).json()
        self.assertEqual(rep["rejim"]["provayder"], "Qoidalar (zaxira)")
        self.assertIn("DEEPSEEK_API_KEY", rep["rejim"]["zaxira_sababi"])


if __name__ == "__main__":
    unittest.main()
