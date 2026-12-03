"""Video ads pipeline (app/video_ads.py): ffmpeg frames and audio, Claude prompt A with mock answers, validation,
hidden-ad flag, fallback, cache and clear errors for long or broken files."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
HAS_FFMPEG = Path(FFMPEG).exists() and bool(shutil.which("ffprobe") or Path("/opt/homebrew/bin/ffprobe").exists())

TRANSCRIPT = {"til": "uz", "manba": "test", "segmentlar": [
    {"boshlanish": 0.0, "tugash": 3.0, "matn": "Salom do'stlar, bugun tog'ga chiqamiz."},
    {"boshlanish": 3.0, "tugash": 7.0, "matn": "SuperShop promokodi bilan 50% chegirma, eng arzon narx faqat bizda."},
    {"boshlanish": 7.0, "tugash": 10.0, "matn": "Havola tavsifda. Endi yo'lda davom etamiz."},
]}


def lavfi_video(path: Path, seconds: float, size: str = "640x360", rate: int = 25, audio: bool = True) -> Path:
    cmd = [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size={size}:rate={rate}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "mpeg4", "-q:v", "5", str(path)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=120)
    return path


class FakeBackend:
    model = "claude-opus-5-5"

    def __init__(self, data=None, error=None):
        self.data, self.error, self.calls = data, error, 0

    def complete(self, system, user, schema):
        from app.llm import LLMError, LLMReply

        self.calls += 1
        if self.error:
            raise LLMError(self.error)
        return LLMReply(self.data, self.model, {"input_tokens": 3000, "output_tokens": 400}, 0.02, 1500.0, 1)


class NoOcr:
    def __call__(self, image):
        class R:
            lines = []
        return R()


def segment(start="00:03", end="00:07", marked=False, claims=None):
    return {"boshlanish": start, "tugash": end, "reklama_beruvchi": "SuperShop",
            "reklama_belgisi": {"bor": marked, "iqtibos": "reklama" if marked else None},
            "davolar": claims if claims is not None else [
                {"iqtibos": "50% chegirma", "manba": "nutq", "vaqt": "00:04", "turi": "chegirma"},
                {"iqtibos": "eng arzon narx faqat bizda", "manba": "nutq", "vaqt": "00:05", "turi": "ustunlik_davosi"}],
            "izoh": "Bloger integratsiyasi", "ishonch": 0.9}


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg yo'q")
class TestFfmpeg(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.video = lavfi_video(Path(cls.tmp.name) / "v.mp4", 10)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_probe(self):
        from app.video_ads import probe

        info = probe(self.video)
        self.assertAlmostEqual(info["davomiylik_s"], 10.0, delta=0.2)
        self.assertEqual(info["olcham"], [640, 360])
        self.assertTrue(info["audio"])

    def test_frames(self):
        from PIL import Image

        from app.video_ads import MAX_FRAMES, extract_frames

        out = Path(self.tmp.name) / "kadrlar"
        out.mkdir()
        frames = extract_frames(self.video, out)
        self.assertTrue(1 <= len(frames) <= MAX_FRAMES)
        self.assertEqual(frames[0]["vaqt_s"], 0.0)
        self.assertEqual([f["indeks"] for f in frames], list(range(len(frames))))
        self.assertEqual(sorted(f["vaqt_s"] for f in frames), [f["vaqt_s"] for f in frames])
        self.assertTrue(all(f["vaqt_s"] <= 10.0 for f in frames))
        for f in frames:
            with Image.open(out / f"{f['indeks']}.jpg") as im:
                self.assertLessEqual(max(im.size), 1024)

    def test_frames_limit_and_size(self):
        from PIL import Image

        from app.video_ads import extract_frames

        big = lavfi_video(Path(self.tmp.name) / "big.mp4", 70, size="1920x1080", rate=5, audio=False)
        out = Path(self.tmp.name) / "big_kadrlar"
        out.mkdir()
        frames = extract_frames(big, out)
        self.assertEqual(len(frames), 12)
        with Image.open(out / "0.jpg") as im:
            self.assertEqual(max(im.size), 1024)

    def test_audio(self):
        import wave

        from app.video_ads import extract_audio

        wav = extract_audio(self.video, Path(self.tmp.name) / "a.wav")
        with wave.open(str(wav)) as w:
            self.assertEqual((w.getframerate(), w.getnchannels()), (16000, 1))
            self.assertAlmostEqual(w.getnframes() / 16000, 10.0, delta=0.3)

    def test_long_and_broken_are_clear_errors(self):
        from app.video import VideoError
        from app.video_ads import probe

        long_video = lavfi_video(Path(self.tmp.name) / "long.mp4", 181, size="64x36", rate=1, audio=False)
        with self.assertRaisesRegex(VideoError, "3 daqiqadan uzun"):
            probe(long_video)
        broken = Path(self.tmp.name) / "broken.mp4"
        broken.write_bytes(self.video.read_bytes()[:3000])
        with self.assertRaises(VideoError):
            probe(broken)

    def test_api_long_and_broken_are_422(self):
        from fastapi.testclient import TestClient

        from app.api import create_app

        c = TestClient(create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none"))
        long_video = Path(self.tmp.name) / "long.mp4"
        if not long_video.exists():
            lavfi_video(long_video, 181, size="64x36", rate=1, audio=False)
        r = c.post("/api/analyze/video", content=long_video.read_bytes(), headers={"Content-Type": "video/mp4"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("3 daqiqadan uzun", r.json()["detail"])
        r = c.post("/api/analyze/video", content=self.video.read_bytes()[:3000], headers={"Content-Type": "video/mp4"})
        self.assertEqual(r.status_code, 422)
        # background job: the same error comes back in the job, not as a 500
        r = c.post("/api/analyze/video?fon=true", content=b"xx" * 100, headers={"Content-Type": "video/mp4"})
        self.assertEqual(r.status_code, 202)
        job = r.json()
        for _ in range(100):
            job = c.get(f"/api/vazifa/{job['id']}").json()
            if job["holat"] in ("tayyor", "xato"):
                break
            import time

            time.sleep(0.1)
        self.assertEqual((job["holat"], job["xato_kodi"]), ("xato", 422))


class TestFindingSpan(unittest.TestCase):
    def test_speech_frame_and_caption(self):
        from types import SimpleNamespace as N

        from app.video_ads import FRAME_QUOTE_S, finding_span

        parts = [{"a": 0, "b": 20, "tur": "izoh", "vaqt_s": 0.0, "tugash_s": None},
                 {"a": 21, "b": 40, "tur": "nutq", "vaqt_s": 12.0, "tugash_s": 15.5},
                 {"a": 41, "b": 60, "tur": "kadr", "vaqt_s": 30.0, "tugash_s": 30.0 + FRAME_QUOTE_S}]
        sp = lambda a, b: N(start=a, end=b)  # noqa: E731
        self.assertIsNone(finding_span(N(spans=[sp(2, 8)], evidence=[]), parts))  # caption only: no video time
        self.assertEqual(finding_span(N(spans=[sp(25, 30)], evidence=[]), parts), (12.0, 15.5))
        self.assertEqual(finding_span(N(spans=[sp(25, 30)], evidence=[sp(45, 50)]), parts), (12.0, 35.0))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg yo'q")
class TestPipelineMock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.video = lavfi_video(Path(cls.tmp.name) / "v.mp4", 10)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_pipe(self, backend, name, mode="claude", owner=None, channel=None):
        from app.rules import get_engine
        from app.video_ads import VideoAdsPipeline

        pipe = VideoAdsPipeline(engine=get_engine(), model=None, resolver=None, ocr=NoOcr(), llm_mode=mode,
                                claude_backend_factory=(lambda: backend) if backend else None,
                                asr=lambda wav: json.loads(json.dumps(TRANSCRIPT)))
        base = Path(self.tmp.name) / name
        kw = {"force": True, **({"channel": channel} if channel else {})}
        return pipe.run(self.video, "a" * 64, base / "kesh", base / "kadrlar", analyze_kw=kw, owner=owner)

    def test_a_no_ads(self):
        b = FakeBackend({"video_turi": "reklama_yoq", "reklama_qismlari": []})
        r = self.run_pipe(b, "a")
        self.assertEqual(r["video"]["reklama_qismlari"], [])
        self.assertEqual(r["video"]["video_turi"], "reklama_yoq")
        self.assertEqual(r["daraja"], "YASHIL")
        self.assertTrue(any("topmadi" in n["matn"] for n in r["eslatmalar"]))

    def test_b_one_marked_segment(self):
        b = FakeBackend({"video_turi": "ichida_reklama_bor", "reklama_qismlari": [segment(marked=True)]})
        r = self.run_pipe(b, "b")
        q = r["video"]["reklama_qismlari"]
        self.assertEqual(len(q), 1)
        self.assertEqual((q[0]["boshlanish_s"], q[0]["tugash_s"]), (3.0, 7.0))
        self.assertTrue(all(c["tasdiqlandi"] for c in q[0]["davolar"]))
        ids = {f["qoida_id"] for f in r["topilmalar"]}
        self.assertNotIn("R-IDENT", ids)
        self.assertIn("R-SUPERLATIV", ids)
        f = next(f for f in r["topilmalar"] if f["qoida_id"] == "R-SUPERLATIV")
        self.assertTrue(3.0 <= f["vaqt_s"] <= 7.0)
        self.assertEqual(f["manba"], ["nutq"])
        self.assertTrue(f["kadrlar"])  # the nearest frame
        self.assertTrue(f["iqtiboslar"][0]["iqtibos"])
        start = f["parchalar"][0]["start"]
        self.assertEqual(r["matn"][start:f["parchalar"][0]["end"]], f["parchalar"][0]["matn"])
        self.assertEqual(r["video"]["qismlarni_topish"]["kirish_tokenlar"], 3000)
        # the transcript outside the segment (0-3 s) is not in the segment text
        self.assertNotIn("tog'ga", q[0]["matn"])

    def test_c_unmarked_segment_is_hidden_ad(self):
        b = FakeBackend({"video_turi": "ichida_reklama_bor", "reklama_qismlari": [segment(marked=False)]})
        r = self.run_pipe(b, "c")
        f = next(f for f in r["topilmalar"] if f["qoida_id"] == "R-IDENT")
        self.assertEqual(f["daraja"], "SARIQ")
        self.assertEqual(f["moddalar"], [18])
        self.assertEqual(f["iqtiboslar"][0]["modda"], 18)  # from the law JSON
        self.assertIn("Yashirin reklama ehtimoli", f["izoh"])

    def test_f_own_page_is_not_hidden_ad(self):
        """alifshop.uz live test: the brand's own reel was flagged R-IDENT. Advertiser = account owner -> no R-IDENT."""
        own = segment(marked=False)
        own["reklama_beruvchi"] = "Alif Shop (alifshop.uz)"
        r = self.run_pipe(FakeBackend({"video_turi": "toliq_reklama", "reklama_qismlari": [own]}), "f",
                          owner=["alifshop.uz", "Alif Shop"])
        ids = {f["qoida_id"] for f in r["topilmalar"]}
        self.assertNotIn("R-IDENT", ids)
        self.assertIn("R-SUPERLATIV", ids)  # the other rules still apply
        self.assertTrue(any("akkaunt egasining o'zi" in n["matn"] for n in r["eslatmalar"]))
        # another brand's unmarked ad on the same page is still a hidden ad
        r = self.run_pipe(FakeBackend({"video_turi": "toliq_reklama", "reklama_qismlari": [segment(marked=False)]}),
                          "f2", owner=["alifshop.uz", "Alif Shop"])
        self.assertIn("R-IDENT", {f["qoida_id"] for f in r["topilmalar"]})

    def test_g_shop_channel_type_is_not_hidden_ad(self):
        """A known shop channel (knowledge/channels.yaml: texnomart = dokon): R-IDENT is not for this channel type,
        also in the video path (as in the text path)."""
        b = FakeBackend({"video_turi": "toliq_reklama", "reklama_qismlari": [segment(marked=False)]})
        r = self.run_pipe(b, "g", channel="texnomart")
        self.assertNotIn("R-IDENT", {f["qoida_id"] for f in r["topilmalar"]})
        self.assertTrue(any("dokon" in n["matn"] for n in r["eslatmalar"]))

    def test_h_language_setting_reaches_asr_and_cache(self):
        from app.rules import get_engine
        from app.video_ads import VideoAdsPipeline

        calls = []

        def asr(wav, til=None):
            calls.append(til)
            return json.loads(json.dumps(TRANSCRIPT))

        pipe = VideoAdsPipeline(engine=get_engine(), model=None, resolver=None, ocr=NoOcr(), llm_mode="none", asr=asr)
        base = Path(self.tmp.name) / "h"
        for til in ("ru", "ru", "aralash", "uz"):
            pipe.run(self.video, "c" * 64, base / "kesh", base / "kadrlar", analyze_kw={"force": True}, til=til)
        self.assertEqual(calls, ["ru", None, "uz"])  # the 2nd "ru" is cached; aralash -> detection (no til)
        self.assertTrue((base / "kesh" / "transkript_ru.json").exists())
        self.assertTrue((base / "kesh" / "transkript_aralash.json").exists())

    def test_i_segment_is_only_the_evidence_span(self):
        """Not "the whole video from 0:00": the segment the LLM gave as 0:00-0:10 is the span of its quotes."""
        seg = segment("00:00", "00:10", claims=[
            {"iqtibos": "50% chegirma", "manba": "nutq", "vaqt": "00:04", "turi": "chegirma"}])
        r = self.run_pipe(FakeBackend({"video_turi": "ichida_reklama_bor", "reklama_qismlari": [seg]}), "i")
        q = r["video"]["reklama_qismlari"][0]
        self.assertEqual((q["boshlanish_s"], q["tugash_s"]), (3.0, 7.0))  # 4 s - 1 s .. end of that speech segment
        self.assertNotIn("tog'ga", q["matn"])  # speech outside the evidence is not in the analysed text

    def test_l_every_finding_range_is_its_quotes(self):
        """Every video finding (not only R-IDENT) has the range of its own evidence; the ad segment is the union of
        its findings' ranges, never the whole 0:00-end."""
        seg = segment("00:00", "00:10", claims=[
            {"iqtibos": "50% chegirma", "manba": "nutq", "vaqt": "00:04", "turi": "chegirma"}])
        r = self.run_pipe(FakeBackend({"video_turi": "ichida_reklama_bor", "reklama_qismlari": [seg]}), "l")
        q = r["video"]["reklama_qismlari"][0]
        spans = [f["oraliq_s"] for f in r["topilmalar"] if f.get("oraliq_s")]
        self.assertTrue(spans)
        for a, b in spans:
            self.assertTrue(q["boshlanish_s"] <= a <= b <= q["tugash_s"], (a, b, q))
        self.assertEqual((q["boshlanish_s"], q["tugash_s"]), (min(x[0] for x in spans), max(x[1] for x in spans)))
        self.assertLess(q["tugash_s"] - q["boshlanish_s"], 10)

    def test_j_segment_without_quotes_is_dropped(self):
        seg = segment("00:00", "00:10", claims=[])
        r = self.run_pipe(FakeBackend({"video_turi": "toliq_reklama", "reklama_qismlari": [seg]}), "j")
        self.assertNotIn("R-IDENT", {f["qoida_id"] for f in r["topilmalar"]})
        self.assertTrue(any("tasdiqlangan dalil iqtibosi yo'q" in m
                            for m in r["video"]["qismlarni_topish"]["muammolar"]))

    def test_k_brand_mention_without_commercial_evidence_is_not_hidden_ad(self):
        """Nizamoff: a blogger talks about a free app feature and asks to subscribe -> no R-IDENT."""
        claims = [{"iqtibos": "Salom do'stlar, bugun tog'ga chiqamiz", "manba": "nutq", "vaqt": "00:01", "turi": "boshqa"}]
        seg = segment("00:00", "00:03", claims=claims)
        seg["reklama_beruvchi"] = "Telegram"
        r = self.run_pipe(FakeBackend({"video_turi": "ichida_reklama_bor", "reklama_qismlari": [seg]}), "k")
        self.assertNotIn("R-IDENT", {f["qoida_id"] for f in r["topilmalar"]})

    def test_d_broken_json_falls_back(self):
        b = FakeBackend(error="LLM javobi olinmadi: Expecting value: line 1 column 1 (char 0)")
        r = self.run_pipe(b, "d")
        self.assertEqual(r["video"]["qismlar_manbasi"], "butun_video")
        self.assertEqual(len(r["video"]["reklama_qismlari"]), 1)
        self.assertTrue(any("topa olmadi" in n["matn"] for n in r["eslatmalar"]))
        self.assertIn("R-SUPERLATIV", {f["qoida_id"] for f in r["topilmalar"]})  # rules still work
        # a structurally invalid answer is also a fallback
        r = self.run_pipe(FakeBackend({"video_turi": "toliq_reklama"}), "d2")
        self.assertEqual(r["video"]["qismlar_manbasi"], "butun_video")

    def test_e_quote_not_in_transcript_and_bad_times(self):
        claims = [{"iqtibos": "100% kafolatlangan daromad", "manba": "nutq", "vaqt": "00:04", "turi": "moliyaviy"},
                  {"iqtibos": "50% chegirma", "manba": "nutq", "vaqt": "00:04", "turi": "chegirma"}]
        b = FakeBackend({"video_turi": "ichida_reklama_bor",
                         "reklama_qismlari": [segment(claims=claims, marked=True), segment("12:00", "13:00")]})
        r = self.run_pipe(b, "e")
        q = r["video"]["reklama_qismlari"]
        self.assertEqual(len(q), 1)  # the segment outside the video is dropped
        flags = {c["iqtibos"]: c["tasdiqlandi"] for c in q[0]["davolar"]}
        self.assertEqual(flags, {"100% kafolatlangan daromad": False, "50% chegirma": True})
        problems = r["video"]["qismlarni_topish"]["muammolar"]
        self.assertTrue(any("transkriptda topilmadi" in p for p in problems))
        self.assertTrue(any("video tashqarisida" in p for p in problems))
        # an invented quote is not in the analysed text, so it cannot create a finding
        self.assertNotIn("kafolatlangan", r["matn"])

    def test_no_key_whole_video(self):
        from app.llm import LLMError

        def no_key():
            raise LLMError("ANTHROPIC_API_KEY topilmadi (.env)")

        from app.rules import get_engine
        from app.video_ads import VideoAdsPipeline

        pipe = VideoAdsPipeline(engine=get_engine(), model=None, resolver=None, ocr=NoOcr(), llm_mode="claude",
                                claude_backend_factory=no_key, asr=lambda wav: json.loads(json.dumps(TRANSCRIPT)))
        base = Path(self.tmp.name) / "nokey"
        r = pipe.run(self.video, "b" * 64, base / "kesh", base / "kadrlar", analyze_kw={"force": True})
        self.assertEqual(r["video"]["qismlar_manbasi"], "butun_video")
        self.assertIn("ANTHROPIC_API_KEY", " ".join(n["matn"] for n in r["eslatmalar"]))
        # the fallback is not cached: once the key is there, the video is analysed again with Claude
        self.assertEqual(list((base / "kesh").glob("natija_*.json")), [])

    def test_cache(self):
        b = FakeBackend({"video_turi": "toliq_reklama", "reklama_qismlari": [segment(marked=True)]})
        r1 = self.run_pipe(b, "kesh")
        r2 = self.run_pipe(b, "kesh")
        self.assertEqual(b.calls, 1)
        self.assertFalse(r1["video"]["kesh"])
        self.assertTrue(r2["video"]["kesh"])
        self.assertEqual(r1["topilmalar"], r2["topilmalar"])

    def test_cache_key_has_provider_and_model(self):
        """A Claude result is never served for an Ollama run (and the other way round)."""
        from app.rules import get_engine
        from app.video_ads import VideoAdsPipeline

        data = {"video_turi": "toliq_reklama", "reklama_qismlari": [segment(marked=True)]}

        def run(mode, model, backend):
            pipe = VideoAdsPipeline(engine=get_engine(), model=None, resolver=None, ocr=NoOcr(), llm_mode=mode,
                                    claude_backend_factory=lambda: backend, llm_model=model,
                                    asr=lambda wav: json.loads(json.dumps(TRANSCRIPT)))
            base = Path(self.tmp.name) / "provayder"
            return pipe.run(self.video, "c" * 64, base / "kesh", base / "kadrlar", analyze_kw={"force": True})

        claude = FakeBackend(data)
        local = FakeBackend(data)
        local.name, local.model, local.vision, local.label = "local", "qwen3:1.7b", False, "Lokal: qwen3:1.7b"
        r1 = run("claude", "claude-opus-5-5", claude)
        r2 = run("local", "qwen3:1.7b", local)
        r3 = run("claude", "claude-opus-5-5", claude)
        self.assertEqual((r1["video"]["kesh"], r2["video"]["kesh"], r3["video"]["kesh"]), (False, False, True))
        self.assertEqual((claude.calls, local.calls), (1, 1))
        self.assertEqual(r2["video"]["qismlar_manbasi"], "ollama")
        self.assertEqual(r2["video"]["qismlarni_topish"]["kadrlar"], "OCR matni (model rasm o'qimaydi)")

    def test_forced_llm_for_ad_segment(self):
        """Step 6: an ad segment goes to the existing LLM prompt even if the rules alone would not send it."""
        from app.llm import resolve
        from app.rules import get_engine

        engine = get_engine()
        text = "SuperShop promokodi bilan 50% chegirma"
        res = engine.analyze(text, force=True)
        b = FakeBackend({"reklama": "reklama", "kategoriya": "boshqa", "topilmalar": []})
        _, stats = resolve(text, res, {}, b, engine, "claude")
        _, stats2 = resolve(text, engine.analyze(text, force=True), {"llm_majburiy": True}, b, engine, "claude")
        self.assertEqual((stats["chaqiruvlar"], stats2["chaqiruvlar"]), (0, 1))


class TestAsrRouting(unittest.TestCase):
    """.env: uz -> AI17_ASR_UZ (rubaiSTT), ru -> AI17_ASR_RU (Whisper); a failing backend falls back to the other."""

    def setUp(self):
        import os
        import wave

        import numpy as np

        self.tmp = tempfile.TemporaryDirectory()
        self.wav = Path(self.tmp.name) / "a.wav"
        with wave.open(str(self.wav), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes((np.sin(np.arange(32000) / 5.0) * 8000).astype(np.int16).tobytes())
        self.env = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("AI17_ASR")}

    def tearDown(self):
        import os

        for k in [k for k in os.environ if k.startswith("AI17_ASR")]:
            del os.environ[k]
        os.environ.update(self.env)
        self.tmp.cleanup()

    def run_with(self, lang, fail=()):
        from unittest import mock

        import app.video_ads as va

        calls = []

        def backend(name, audio, language):
            calls.append((name, language))
            if name in fail:
                raise OSError(f"{name} keshda yo'q")
            return {"til": language, "segmentlar": [{"boshlanish": 0.0, "tugash": 2.0, "matn": "salom"}], "manba": name}

        with mock.patch.object(va, "_run_backend", side_effect=backend), \
                mock.patch.object(va, "detect_language", return_value=(lang, "test")):
            return va.transcribe(self.wav), calls

    def test_uzbek_goes_to_rubaistt(self):
        out, calls = self.run_with("uz")
        self.assertEqual(calls, [("islomov/rubaistt_v2_medium", "uz")])
        self.assertEqual(out["manba"], "islomov/rubaistt_v2_medium")

    def test_russian_goes_to_whisper(self):
        out, calls = self.run_with("ru")
        self.assertEqual(calls, [("whisper", "ru")])

    def test_missing_rubaistt_falls_back_to_whisper(self):
        out, calls = self.run_with("uz", fail=("islomov/rubaistt_v2_medium",))
        self.assertEqual([c[0] for c in calls], ["islomov/rubaistt_v2_medium", "whisper"])
        self.assertIn("keshda yo'q", out["zaxira_sababi"])

    def test_both_missing_is_an_error(self):
        with self.assertRaisesRegex(RuntimeError, "ASR modeli yo'q"):
            self.run_with("uz", fail=("islomov/rubaistt_v2_medium", "whisper"))

    def test_env_overrides(self):
        import os

        os.environ["AI17_ASR_UZ"] = "whisper"
        os.environ["AI17_ASR_RU"] = "/modellar/ru"
        _, calls = self.run_with("ru")
        self.assertEqual(calls[0], ("/modellar/ru", "ru"))
        _, calls = self.run_with("uz")
        self.assertEqual(calls[0], ("whisper", "uz"))

    def detect(self, whisper_answer, til=None):
        from unittest import mock

        import app.video_ads as va

        class W:
            calls = 0

            def detect_language(self, audio):
                W.calls += 1
                return whisper_answer

        with mock.patch.object(va, "get_whisper", return_value=W()):
            return va.detect_language([0.0] * 16000, va.asr_config(), til), W.calls

    def test_mixed_uses_rubaistt_unless_sure_russian(self):
        """Live IG test: 3 of 5 Uzbek reels were taken for hy / tr / ar or unsure ru -> whisper-small garbage."""
        self.assertEqual(self.detect(("hy", 0.43, [("hy", 0.43), ("ru", 0.09), ("uz", 0.02)]))[0][0], "uz")
        self.assertEqual(self.detect(("tr", 0.81, [("tr", 0.81), ("ru", 0.01)]))[0][0], "uz")
        self.assertEqual(self.detect(("ru", 0.6, [("ru", 0.6), ("uz", 0.3)]))[0][0], "uz")  # ru < 0.8
        self.assertEqual(self.detect(("uz", 0.5, [("uz", 0.5)]))[0][0], "uz")
        (lang, how), _ = self.detect(("ru", 0.94, [("ru", 0.94)]))
        self.assertEqual(lang, "ru")
        self.assertIn("0.94", how)

    def test_source_language_skips_detection(self):
        for til in ("uz", "ru"):
            (lang, how), calls = self.detect(("hy", 0.9, []), til=til)
            self.assertEqual((lang, how, calls), (til, "manba sozlamasi", 0))
        (lang, _), calls = self.detect(("ru", 0.95, [("ru", 0.95)]), til="aralash")
        self.assertEqual((lang, calls), ("ru", 1))

    def test_fixed_language_from_env(self):
        import os

        import app.video_ads as va

        os.environ["AI17_ASR_TIL"] = "ru"
        self.assertEqual(va.detect_language(None, va.asr_config()), ("ru", "sozlama"))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg yo'q")
class TestDemoTranscript(unittest.TestCase):
    def test_demo_transcript_by_name_and_sha(self):
        import app.video_ads as va

        with tempfile.TemporaryDirectory() as d:
            old = va.DEMO_DIR
            va.DEMO_DIR = Path(d)
            try:
                (Path(d) / "rolik.transcript.json").write_text(json.dumps(
                    {"til": "uz", "segmentlar": [{"boshlanish": 0, "tugash": 2, "matn": "Salom"}]}), encoding="utf-8")
                (Path(d) / "x.transcript.json").write_text(json.dumps(
                    {"sha256": "c" * 64, "til": "ru", "segmentlar": [{"boshlanish": 0, "tugash": 2, "matn": "Привет"}]}),
                    encoding="utf-8")
                self.assertEqual(va.demo_transcript("0" * 64, "rolik.mp4")["til"], "uz")
                self.assertEqual(va.demo_transcript("c" * 64, None)["segmentlar"][0]["matn"], "Привет")
                self.assertIsNone(va.demo_transcript("0" * 64, "boshqa.mp4"))
            finally:
                va.DEMO_DIR = old


class TestCt2Backend(unittest.TestCase):
    """T6 (docs/11): rubaiSTT in CTranslate2 int8 when there is no MPS; transformers on MPS or when CT2 fails."""

    def test_folder_setting(self):
        import os
        from unittest import mock

        from app import video_ads as va

        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "model.bin").write_bytes(b"x")
            with mock.patch.dict(os.environ, {"AI17_ASR_UZ_CT2": d}):
                self.assertEqual(va.ct2_folder(), Path(d))
            with mock.patch.dict(os.environ, {"AI17_ASR_UZ_CT2": "0"}):
                self.assertIsNone(va.ct2_folder())  # turned off
            with mock.patch.dict(os.environ, {"AI17_ASR_UZ_CT2": str(Path(d) / "yoq")}):
                self.assertIsNone(va.ct2_folder())  # no model.bin there
            home = Path(d) / "adnazorat" / "rubaistt_ct2_int8"
            home.mkdir(parents=True)
            (home / "model.bin").write_bytes(b"x")
            with mock.patch.dict(os.environ, {"AI17_ASR_UZ_CT2": "", "LOCALAPPDATA": d}):
                self.assertEqual(va.ct2_folder(), home)  # the default place on this laptop

    def test_choice_by_device(self):
        from unittest import mock

        from app import video_ads as va

        uz = va.asr_config()["uz"]
        with (
            mock.patch.object(va, "ct2_folder", return_value=Path("ct2")),
            mock.patch.object(va, "transcribe_ct2", return_value={"manba": "ct2"}) as ct2,
            mock.patch.object(va, "transcribe_hf", return_value={"manba": "hf"}),
        ):
            with mock.patch.object(va, "mps_available", return_value=False):
                self.assertEqual(va._run_backend(uz, [0.0], "uz")["manba"], "ct2")
            with mock.patch.object(va, "mps_available", return_value=True):
                self.assertEqual(va._run_backend(uz, [0.0], "uz")["manba"], "hf")  # an Apple GPU: transformers
            ct2.side_effect = RuntimeError("model.bin buzilgan")
            with mock.patch.object(va, "mps_available", return_value=False):
                out = va._run_backend(uz, [0.0], "uz")
            self.assertEqual(out["manba"], "hf")  # CT2 failed: the old path
            self.assertIn("buzilgan", out["ct2_xato"])
        with (
            mock.patch.object(va, "ct2_folder", return_value=None),
            mock.patch.object(va, "transcribe_hf", return_value={"manba": "hf"}),
        ):
            self.assertEqual(va._run_backend(uz, [0.0], "uz")["manba"], "hf")  # no folder: as before

    def test_ct2_windows_and_settings(self):
        from unittest import mock

        import numpy as np

        from app import video_ads as va

        calls = []

        class Part:
            def __init__(self, text):
                self.text = text

        class FakeModel:
            def transcribe(self, chunk, **kw):
                calls.append((len(chunk), kw))
                return iter([Part(" salom "), Part("dunyo")]), None

        audio = np.full(16000 * 32, 0.1, dtype=np.float32)  # 32 s: windows of 15, 15 and 2 s
        with mock.patch.object(va, "get_ct2_asr", return_value=FakeModel()):
            out = va.transcribe_ct2(audio, Path("rubaistt_ct2_int8"))
        self.assertEqual([round(n / 16000) for n, _ in calls], [15, 15, 2])
        self.assertEqual(calls[0][1], {"language": "uz", "task": "transcribe", "vad_filter": False, "temperature": 0,
                                       "max_new_tokens": 220, "beam_size": 1, "without_timestamps": True,
                                       "condition_on_previous_text": False})
        self.assertEqual(out["segmentlar"][0], {"boshlanish": 0.0, "tugash": 15.0, "matn": "salom dunyo"})
        self.assertIn("CTranslate2 int8", out["manba"])

if __name__ == "__main__":
    unittest.main()
