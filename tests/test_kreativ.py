"""Creative fingerprint (app/kreativ.py): dHash, MinHash, the match rules, the store, the reuse of an analysis with the
guard checking again, and KREATIV=0 changing nothing."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from tests.test_monitoring import POSTS, Base, FakeSource
from tests.test_video_ads import FFMPEG, HAS_FFMPEG


def make_video(path: Path, seconds: int = 12, src: str = "testsrc", extra: list[str] | None = None,
               pre: list[str] | None = None) -> Path:
    cmd = [FFMPEG, "-y", "-v", "error", *(pre or []), "-f", "lavfi", "-i", f"{src}=duration={seconds}:size=320x240:rate=10",
           *(extra or []), "-c:v", "mpeg4", "-q:v", "4", str(path)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=120)
    return path


def recut(src: Path, out: Path, args: list[str], pre: list[str] | None = None) -> Path:
    subprocess.run([FFMPEG, "-y", "-v", "error", *(pre or []), "-i", str(src), *args, "-c:v", "mpeg4", "-q:v", "6", str(out)],
                   check=True, capture_output=True, timeout=120)
    return out


def video_report(rid: str, segs: list[tuple[float, float, str]], fayl: str | None = None, **kw) -> dict:
    return {"id": rid, "kirish_turi": "video", "matn": " ".join(t for _a, _b, t in segs),
            "video": {"nutq": {"segmentlar": [{"boshlanish": a, "tugash": b, "matn": t} for a, b, t in segs]},
                      "satrlar": [], "kadrlar": [{"indeks": i, "vaqt_s": 5.0 * i} for i in range(3)], "davomiylik_s": 12},
            "dalil": {"fayl": fayl, "izoh_matn": kw.pop("caption", "")}, "topilmalar": kw.pop("topilmalar", []),
            "daraja": "YASHIL", "eslatmalar": [], **kw}


class TestHashes(unittest.TestCase):
    def test_dhash_and_low_information(self):
        from app.kreativ import dhash_array, hamming

        rng = np.random.RandomState(1)
        img = (rng.rand(64, 64) * 255).astype(np.uint8)
        a = dhash_array(img)
        b = dhash_array(np.clip(img.astype(int) + 6, 0, 255).astype(np.uint8))  # a little brighter
        self.assertIsNotNone(a)
        self.assertLessEqual(hamming(a, b), 4)
        self.assertIsNone(dhash_array(np.full((64, 64), 30, dtype=np.uint8)))  # a black frame has no hash

    def test_minhash_latin_cyrillic(self):
        from app.kreativ import jaccard, minhash, norm_words, shingles

        a = minhash(shingles(norm_words("Hammaga salom, bugun sizga yangi krem haqida aytib beraman"), 5))
        b = minhash(shingles(norm_words("Ҳаммага салом, бугун сизга янги крем ҳақида айтиб бераман"), 5))
        c = minhash(shingles(norm_words("Toshkentda ertaga havo bulutli bo'ladi, yomg'ir yog'adi"), 5))
        self.assertEqual(jaccard(a, b), 1.0)
        self.assertLess(jaccard(a, c), 0.1)
        self.assertIsNone(jaccard(a, None))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg yo'q")
class TestMatch(unittest.TestCase):
    def test_variants_match_other_video_does_not(self):
        from app.kreativ import match, video_frame_hashes

        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            a = make_video(d / "a.mp4", 14)
            fa = {"tur": "video", "kadrlar": video_frame_hashes(a)}
            variants = {
                "kichik": recut(a, d / "b.mp4", ["-vf", "scale=160:120"]),
                "kesilgan": recut(a, d / "c.mp4", ["-vf", "crop=iw*0.95:ih*0.95"]),
                "boshi_2s": recut(a, d / "e.mp4", [], pre=["-ss", "2"]),
            }
            for name, v in variants.items():
                m = match({"tur": "video", "kadrlar": video_frame_hashes(v)}, fa)
                self.assertTrue(m["mos"], (name, m))
            other = make_video(d / "o.mp4", 14, "testsrc2")
            self.assertFalse(match({"tur": "video", "kadrlar": video_frame_hashes(other)}, fa)["mos"])

    def test_common_end_card_is_not_one_creative(self):
        """Two different ads with the brand's same 3 s end card: >= 3 frames match, but only ~20% of the video."""
        from app.kreativ import match, video_frame_hashes

        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            card = make_video(d / "card.mp4", 3, "smptebars")
            ad1 = make_video(d / "ad1.mp4", 12, "testsrc")
            ad2 = make_video(d / "ad2.mp4", 12, "testsrc2")

            def join(x, out):
                subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(x), "-i", str(card), "-filter_complex",
                                "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", "-c:v", "mpeg4", "-q:v", "4", str(out)],
                               check=True, capture_output=True, timeout=120)
                return out

            f1 = video_frame_hashes(join(ad1, d / "j1.mp4"))
            f2 = video_frame_hashes(join(ad2, d / "j2.mp4"))
            m = match({"tur": "video", "kadrlar": f1}, {"tur": "video", "kadrlar": f2})
            self.assertGreaterEqual(m["izchil_juftlar"], 3)
            self.assertFalse(m["mos"], m)

    def test_speech_rule_and_image_rule(self):
        from app.kreativ import match, minhash, norm_words, shingles

        speech = minhash(shingles(norm_words("SuperShop promokodi bilan ellik foiz chegirma faqat bugun do'stlar"), 5))
        a = {"tur": "video", "kadrlar": [[0.0, "f0f0f0f0f0f0f0f0"]], "nutq_minhash": speech}
        b = {"tur": "video", "kadrlar": [[7.0, "f0f0f0f0f0f0f0f1"]], "nutq_minhash": speech}
        m = match(a, b)
        self.assertTrue(m["mos"])
        self.assertIn("nutq Jaccard", m["sabab"])
        self.assertFalse(match({**a, "kadrlar": [[0.0, "0f0f0f0f0f0f0f0f"]]}, b)["mos"])  # speech alone is not enough
        ocr = minhash(shingles(norm_words("Kredit 0% kartangizga 5 daqiqada"), 3))
        r1 = {"tur": "rasm", "rasm": "abcdefabcdefabcd", "ocr_minhash": ocr}
        self.assertTrue(match(r1, {**r1, "rasm": "abcdefabcdefabcc"})["mos"])
        self.assertFalse(match(r1, {**r1, "rasm": "543210fedcba9876"})["mos"])


class TestStore(unittest.TestCase):
    def test_add_joins_and_merges(self):
        from app.kreativ import KreativStore

        frames = [[float(i), f"{(0x0123456789abcdef * (i + 3)) & ((1 << 64) - 1):016x}"] for i in range(10)]
        with tempfile.TemporaryDirectory() as d:
            st = KreativStore(Path(d))
            r1 = st.add({"hisobot": "r1", "tur": "video", "kadrlar": frames}, {"kanal": "a", "sana": "2026-01-01",
                                                                                "qamrov": 100, "reklama_beruvchi": "X"})
            r2 = st.add({"hisobot": "r2", "tur": "video", "kadrlar": frames[2:]}, {"kanal": "b", "sana": "2026-01-03",
                                                                                    "qamrov": 50, "reklama_beruvchi": "X"})
            r3 = st.add({"hisobot": "r3", "tur": "video", "kadrlar": [[0.0, "ffffffffffffffff"]] * 3}, {"kanal": "c"})
            self.assertTrue(r1["yangi"])
            self.assertEqual(r2["kreativ"], r1["kreativ"])
            self.assertIn("kadr juftligi", r2["moslik"]["sabab"])
            self.assertNotEqual(r3["kreativ"], r1["kreativ"])
            v = st.view(r1["kreativ"])
            self.assertEqual((v["soni"], v["manbalar"], v["jami_qamrov"], v["reklama_beruvchi"]), (2, 2, 150, "X"))
            self.assertEqual((v["birinchi"], v["oxirgi"]), ("2026-01-01", "2026-01-03"))


class TestReanchor(unittest.TestCase):
    def finding(self, rid, quote, level="SARIQ"):
        return {"qoida_id": rid, "daraja": level, "moddalar": [16], "parchalar": [{"start": 0, "end": 1, "matn": quote}],
                "dalil": [], "sanksiya": {"kodlar": ["S70"], "bhm": [70, 70], "som": [1, 1]}}

    def test_quotes_checked_and_times_from_the_new_post(self):
        from app.kreativ import reanchor

        orig = {"topilmalar": [self.finding("R-SUPERLATIV", "eng arzon narx"),
                               {**self.finding("R-IDENT", "x"), "parchalar": []}]}
        new = video_report("n", [(0, 5, "salom"), (5, 10, "SuperShop: eng arzon narx faqat bizda")])
        found, why = reanchor(orig, new)
        self.assertIsNone(why)
        self.assertEqual([f["qoida_id"] for f in found], ["R-SUPERLATIV"])  # R-IDENT: decided per post
        self.assertEqual(found[0]["oraliqlar_s"], [[5.0, 10.0]])
        p = found[0]["parchalar"][0]
        self.assertEqual(new["matn"][p["start"]:p["end"]].lower(), "eng arzon narx")

    def test_missing_quote_refuses(self):
        from app.kreativ import reanchor

        found, why = reanchor({"topilmalar": [self.finding("R-SUPERLATIV", "eng arzon narx")]},
                              video_report("n", [(0, 5, "boshqa matn")]))
        self.assertIsNone(found)
        self.assertIn("topilmadi", why)


class TestFlagOff(Base):
    def test_nothing_runs_or_is_stored(self):
        m = self.monitor(FakeSource(POSTS))
        with mock.patch.dict(os.environ, {"KREATIV": ""}), \
                mock.patch("app.kreativ.video_frame_hashes", side_effect=AssertionError("ishlamasligi kerak")):
            m.poll_once()
            self.assertIsNone(m._kreativ_reuse({"kanal": "x", "id": 1, "video": b"v"}, {}))
        self.assertFalse((Path(self.svc.data_dir) / "kreativ").exists())

    def test_flag_on_registers_posts(self):
        m = self.monitor(FakeSource(POSTS))
        with mock.patch.dict(os.environ, {"KREATIV": "1"}):
            m.poll_once()
        self.assertTrue(any((Path(self.svc.data_dir) / "kreativ" / "izlar").glob("*.json")))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg yo'q")
class TestReuse(Base):
    """A known creative re-posted: no LLM, the original's findings checked on the new post, R-IDENT per post."""

    def setUp(self):
        super().setUp()
        from app.kreativ import KreativStore, fingerprint

        self.d = Path(tempfile.mkdtemp())
        self.video = make_video(self.d / "ad.mp4", 12).read_bytes()
        up = Path(self.svc.data_dir) / "uploads"
        up.mkdir(parents=True, exist_ok=True)
        (up / "orig.mp4").write_bytes(self.video)
        q = "SuperShop promokodi bilan 50% chegirma"
        orig = video_report("0123456789ab", [(0, 6, f"{q}, eng arzon narx faqat bizda")], "orig.mp4",
                            topilmalar=[TestReanchor().finding("R-SUPERLATIV", "eng arzon narx")],
                            llm={"chaqiruvlar": 2, "narx_usd": 0.004})
        orig["daraja"] = "SARIQ"
        self.svc.save(orig)
        tasnif = {"turi": "reklama", "reklama_shakli": "homiylik_integratsiya", "reklama_beruvchi": "SuperShop",
                  "belgi_bor": False, "sabab": "homiylik"}
        self.m = self.monitor(FakeSource(POSTS))
        self.m._save("alerts/aaaaaaaaaaaa.json", {"id": "aaaaaaaaaaaa", "hisobot_id": orig["id"], "holat": "yangi",
                                                  "kanal": "bloger1", "tasnif": tasnif})
        KreativStore(Path(self.svc.data_dir)).add(fingerprint(orig, up / "orig.mp4"),
                                                  {"turi": "reklama", "kanal": "bloger1", "reklama_beruvchi": "SuperShop"})
        self.quote = q

    def fake_analyze(self, text):
        svc = self.svc

        def run(data, ext, **kw):
            up = Path(svc.data_dir) / "uploads"
            (up / "new.mp4").write_bytes(data)
            r = video_report("abcdefabcdef", [(0, 4, "salom"), (4, 9, text)], "new.mp4", caption=kw.get("izoh_matn", ""))
            svc.save(r)
            return r
        return run

    def post(self):
        return {"kanal": "bloger2", "id": 7, "platforma": "instagram", "matn": "Yangi video", "video": self.video,
                "video_ext": ".mp4", "sana": "2026-02-01"}

    def test_reused_without_llm(self):
        with mock.patch.dict(os.environ, {"KREATIV": "1"}), \
                mock.patch.object(self.svc, "analyze_video", side_effect=self.fake_analyze(
                    f"{self.quote}, eng arzon narx faqat bizda")) as av, \
                mock.patch.object(self.svc, "claude_backend", side_effect=AssertionError("LLM chaqirilmasligi kerak")):
            out = self.m._kreativ_reuse(self.post(), {})
        self.assertEqual(av.call_args.kwargs["llm"], "none")
        tasnif, rep = out
        self.assertEqual(tasnif["manba"], "kreativ")
        self.assertFalse(tasnif["belgi_bor"])  # this post's own marker
        self.assertTrue(rep["kreativ"]["qayta_ishlatildi"])
        self.assertEqual(rep["kreativ"]["tejaldi"]["narx_usd"], 0.004)
        ids = [f["qoida_id"] for f in rep["topilmalar"]]
        self.assertIn("R-SUPERLATIV", ids)
        self.assertIn("R-IDENT", ids)  # blogger + sponsorship + promo code + no marker, decided for this post
        sup = next(f for f in rep["topilmalar"] if f["qoida_id"] == "R-SUPERLATIV")
        self.assertEqual(sup["oraliqlar_s"], [[4.0, 9.0]])  # the new post's time, not the original's
        self.assertEqual(rep["daraja"], "SARIQ")
        self.assertIn("Kreativ #K-0001 asosida", rep["eslatmalar"][0]["matn"])

    def test_marked_post_gets_no_hidden_ad_finding(self):
        with mock.patch.dict(os.environ, {"KREATIV": "1"}), \
                mock.patch.object(self.svc, "analyze_video", side_effect=self.fake_analyze(
                    f"#reklama {self.quote}, eng arzon narx faqat bizda")):
            tasnif, rep = self.m._kreativ_reuse(self.post(), {})
        self.assertTrue(tasnif["belgi_bor"])
        self.assertNotIn("R-IDENT", [f["qoida_id"] for f in rep["topilmalar"]])

    def test_guard_refuses_and_rules_report_is_removed(self):
        stages = {}
        with mock.patch.dict(os.environ, {"KREATIV": "1"}), \
                mock.patch.object(self.svc, "analyze_video", side_effect=self.fake_analyze("butunlay boshqa gaplar")):
            self.assertIsNone(self.m._kreativ_reuse(self.post(), stages))
        self.assertIn("topilmadi", stages["kreativ_rad"])
        self.assertFalse((Path(self.svc.data_dir) / "reports" / "abcdefabcdef.json").exists())


class TestApiFlags(Base):
    def test_off_404_on_200(self):
        from fastapi.testclient import TestClient

        c = TestClient(self.app)
        with mock.patch.dict(os.environ, {"KREATIV": "", "TARMOQ": ""}):
            self.assertEqual(c.get("/api/health").json()["imkoniyatlar"], {"kreativ": False, "tarmoq": False})
            self.assertEqual(c.get("/api/kreativlar").status_code, 404)
            self.assertEqual(c.get("/api/tarmoq").status_code, 404)
        with mock.patch.dict(os.environ, {"KREATIV": "1", "TARMOQ": "1"}):
            self.assertEqual(c.get("/api/health").json()["imkoniyatlar"], {"kreativ": True, "tarmoq": True})
            self.assertEqual(c.get("/api/kreativlar").json()["jami"], 0)
            self.assertEqual(c.get("/api/tarmoq").status_code, 200)


if __name__ == "__main__":
    unittest.main()
