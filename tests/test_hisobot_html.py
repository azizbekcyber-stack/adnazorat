"""Report HTML/PDF: fine by the alert state, the ad text in three parts, long numbers masked (display only)."""
import unittest


def report(**kw):
    r = {"id": "abc123def456", "kirish_turi": "video", "daraja": "SARIQ", "matn": "x",
         "sanksiya": {"bhm": [100, 100], "som": [44000000, 44000000], "izoh": None, "kodlar": ["S100"]},
         "topilmalar": [{"id": "T1", "daraja": "SARIQ", "qoida_id": "R-X", "nomi": "Test", "moddalar": [16],
                         "izoh": "izoh", "parchalar": [{"matn": "promokod NIZ10", "start": 0, "end": 1}],
                         "iqtiboslar": []}],
         "dalil": {"sha256": "0" * 64, "izoh_matn": "Karta: 8600 1234 5678 7926, tel +998 90 123 45 67, kod 12345"},
         "video": {"davomiylik_s": 40, "reklama_qismlari": [{"boshlanish_s": 3, "tugash_s": 18, "davolar": [
             {"iqtibos": "eng arzon narx", "manba": "nutq", "vaqt_s": 5, "turi": "x", "tasdiqlandi": True}]}],
                   "nutq": {"til": "uz", "segmentlar": [
                       {"boshlanish": 0, "tugash": 5, "matn": "Salom do'stlar."},
                       {"boshlanish": 5, "tugash": 9, "matn": "Bugun eng arzon narx va promokod NIZ10."},
                       {"boshlanish": 16, "tugash": 30, "matn": "Ikkinchi paragraf."}]},
                   "satrlar": [{"matn": "SALE", "birinchi_vaqt_s": 1.0, "kadrlar": [0]},
                               {"matn": "sale", "birinchi_vaqt_s": 2.0, "kadrlar": [1]},
                               {"matn": "•", "birinchi_vaqt_s": 2.0, "kadrlar": [1]},
                               {"matn": "--", "birinchi_vaqt_s": 2.0, "kadrlar": [1]},
                               {"matn": "a", "birinchi_vaqt_s": 2.0, "kadrlar": [1]},
                               {"matn": "-50%", "birinchi_vaqt_s": 6.0, "kadrlar": [2]}]}}
    r.update(kw)
    return r


class TestMasking(unittest.TestCase):
    def test_long_numbers_masked_short_kept(self):
        from app.api import mask_numbers

        self.assertEqual(mask_numbers("karta 5616123412347926"), "karta 5616••••7926")
        self.assertEqual(mask_numbers("8600 1234 5678 7926"), "8600••••7926")
        self.assertEqual(mask_numbers("tel +998 90 123 45 67"), "tel +9989••••4567")
        self.assertEqual(mask_numbers("narxi 12 500 000 so'm, kod 12345"), "narxi 12 500 000 so'm, kod 12345")


class TestSections(unittest.TestCase):
    def test_paragraphs_of_15_seconds(self):
        from app.api import speech_paragraphs

        p = speech_paragraphs(report()["video"]["nutq"]["segmentlar"])
        self.assertEqual([(x["boshlanish"], x["tugash"]) for x in p], [(0, 9), (16, 30)])
        self.assertIn("Salom do'stlar. Bugun", p[0]["matn"])

    def test_ocr_grouped_deduplicated_noise_filtered(self):
        from app.api import ocr_groups

        g = ocr_groups(report()["video"])
        self.assertEqual(g, [{"vaqt_s": 1.0, "satrlar": ["SALE"]}, {"vaqt_s": 6.0, "satrlar": ["-50%"]}])


class TestHtml(unittest.TestCase):
    def html(self, holat, **kw):
        from app.api import render_html

        return render_html(report(**kw), alert_holat=holat)

    def test_unconfirmed_alert_shows_a_small_fine(self):
        h = self.html("yangi")
        self.assertIn("Tasdiqlansa: ~44 mln so'm", h)
        self.assertNotIn("Taxminiy sanksiya", h)
        self.assertIn('class="jarima-kichik"', h)

    def test_confirmed_alert_shows_the_fine(self):
        h = self.html("tasdiqlangan")
        self.assertIn("Jarima (47-m.):", h)
        self.assertNotIn("Tasdiqlansa", h)

    def test_manual_check_keeps_the_estimate(self):
        self.assertIn("Taxminiy sanksiya (47-m.)", self.html(None))

    def test_three_parts_with_evidence_and_masking(self):
        h = self.html("yangi")
        for part in ("Post matni", "Nutq", "Ekrandagi matn (OCR)"):
            self.assertIn(f'<h3 class="bolim">{part}</h3>', h)
        self.assertIn('<mark class="dalil">eng arzon narx</mark>', h)
        self.assertIn('<mark class="dalil">promokod NIZ10</mark>', h)
        self.assertIn("<b>0:16</b>", h)  # the second paragraph's time
        self.assertIn("8600••••7926", h)
        self.assertIn("+9989••••4567", h)
        self.assertNotIn("1234 5678", h)
        self.assertNotIn("123 45 67", h)
        self.assertIn("kod 12345", h)  # short numbers stay

    def test_text_report_keeps_the_highlighted_text(self):
        h = self.html(None, kirish_turi="matn", video=None, matn="Tel: +998 90 123 45 67")
        self.assertNotIn('<h3 class="bolim">', h)
        self.assertIn("+9989••••4567", h)


class TestApi(unittest.TestCase):
    def test_video_endpoint_only_for_video_reports(self):
        import tempfile
        from pathlib import Path

        from fastapi.testclient import TestClient

        from app.api import create_app

        with tempfile.TemporaryDirectory() as d:
            app = create_app(data_dir=Path(d), model_path="", llm_mode="none")
            c = TestClient(app)
            rep = c.post("/api/analyze/text", json={"matn": "Chegirma 50%! Tel +998 90 123 45 67"}).json()
            self.assertEqual(c.get(f"/api/reports/{rep['id']}/video").status_code, 404)
            h = c.get(f"/api/reports/{rep['id']}/html").text
            self.assertIn("+9989••••4567", h)
            self.assertIn("Taxminiy sanksiya", h) if rep.get("sanksiya") else None


if __name__ == "__main__":
    unittest.main()
