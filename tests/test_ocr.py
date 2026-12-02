"""OCR smoke tests on synthetic banners (scripts/make_banners.py). Skipped if the OCR models or a
font are not available (models are downloaded by RapidOCR on first use)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_banners():
    spec = importlib.util.spec_from_file_location("make_banners", ROOT / "scripts" / "make_banners.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestOcrBanners(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        banners = _load_banners()
        try:
            banners.find_font()
        except FileNotFoundError as e:
            raise unittest.SkipTest(str(e))
        cls.tmp = tempfile.TemporaryDirectory()
        cls.paths = banners.make_all(cls.tmp.name)
        try:
            from app.ocr import get_ocr

            cls.ocr = get_ocr()
            cls.ocr(cls.paths["toza"])
        except Exception as e:  # noqa: BLE001 - no models / no network
            raise unittest.SkipTest(f"OCR ishlamadi: {e}")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def analyze(self, name):
        from app.ocr import analyze_image

        return analyze_image(self.paths[name], ocr=self.ocr)

    def test_latin_dollar(self):
        a = self.analyze("valyuta_uz")
        self.assertIn("899$", a.ocr.text)
        self.assertEqual(a.result.level, "QIZIL")
        self.assertIn("R-VALYUTA", a.result.rule_ids)
        i = next(i for i, f in enumerate(a.result.findings) if f.rule_id == "R-VALYUTA")
        self.assertTrue(a.finding_boxes[i], "topilma rasmdagi qutiga bog'lanmadi")

    def test_uzbek_cyrillic(self):
        a = self.analyze("bfq_kirill")
        self.assertIn("даволайди", a.ocr.text)
        self.assertTrue({"R-BFQ-DAVO", "R-BFQ-OGOH"} <= set(a.result.rule_ids))

    def test_russian_gambling(self):
        a = self.analyze("qimor_ru")
        self.assertIn("R-QIMOR", a.result.rule_ids)
        self.assertIn("депозит", a.ocr.text)

    def test_small_print(self):
        a = self.analyze("kredit_mayda")
        self.assertEqual(a.ocr.small_lines(), [len(a.ocr.lines) - 1])
        yash = [f for f in a.result.findings if f.rule_id == "R-YASHIRIN-SHART"]
        self.assertTrue(yash)
        self.assertIn("mayda_shrift", yash[0].signal)

    def test_clean_banner(self):
        a = self.analyze("toza")
        self.assertIn("Ko'ylaklar", a.ocr.text)  # apostrophe kept by line-level recognition
        self.assertEqual(a.result.level, "YASHIL")

    def test_translation_size_outdoor(self):
        from app.ocr import analyze_image

        a = analyze_image(self.paths["tarjima_teng"], ocr=self.ocr, source_type="banner")
        til = [f for f in a.result.findings if f.rule_id == "R-TIL"]
        self.assertTrue(til, a.ocr.text)
        self.assertEqual(til[0].level, "SARIQ")
        self.assertIn("tarjima_olchami", til[0].signal)
        self.assertEqual(til[0].citations[0].article, 6)
        self.assertEqual(a.result.ad_status, "reklama")  # outdoor medium: always an ad
        b = analyze_image(self.paths["tarjima_kichik"], ocr=self.ocr, source_type="banner")
        self.assertNotIn("R-TIL", b.result.rule_ids, b.ocr.text)
        c = analyze_image(self.paths["tarjima_teng"], ocr=self.ocr)  # not outdoor: no size rule
        self.assertFalse([f for f in c.result.findings if "tarjima_olchami" in f.signal])

    def test_promo_date_from_exif(self):
        from PIL import Image

        from app.ocr import analyze_image

        img = Image.open(self.paths["aksiya_muddat"]).convert("RGB")
        exif = img.getexif()
        exif.get_ifd(0x8769)[36867] = "2026:12:01 07:22:14"
        photo = Path(self.tmp.name) / "aksiya_exif.jpg"
        img.save(photo, format="JPEG", quality=95, exif=exif.tobytes())
        a = analyze_image(photo, ocr=self.ocr, source_type="banner")
        f = [f for f in a.result.findings if f.rule_id == "R-AKSIYA-MUDDAT"]
        self.assertTrue(f, a.ocr.text)
        self.assertIn("EXIF", f[0].explanation)
        self.assertEqual(a.result.reference_date, "2026-12-01")
        b = analyze_image(photo, ocr=self.ocr, source_type="banner", reference_date="2026-11-25")
        self.assertNotIn("R-AKSIYA-MUDDAT", b.result.rule_ids)

    def _ogoh(self, a):
        ogoh = [f for f in a.result.findings if f.rule_id == "R-BFQ-OGOH"]
        self.assertTrue(ogoh, a.ocr.text)
        return ogoh[0]

    def test_missing_warning_small_print_policy(self):
        """Leader (2nd decision): clear digital image whose small print was read reliably -> QIZIL;
        a small block that could not be read reliably -> SARIQ; a camera photo / outdoor ad -> always SARIQ."""
        from app.ocr import RELIABLE_SCORE, analyze_image

        a = self.analyze("bfq_mayda")
        self.assertGreater(a.ocr.small_blocks(), 0)
        self.assertEqual(a.ocr.small_blocks(RELIABLE_SCORE), 0, [(l.text, l.score) for l in a.ocr.lines])
        self.assertEqual(self._ogoh(a).level, "QIZIL")
        old = analyze_image(self.paths["bfq_mayda"], ocr=self.ocr, small_print_policy="eski")
        self.assertEqual(self._ogoh(old).level, "SARIQ")  # first version of the rule (benchmark report)
        # a small block read with low confidence (fixed OCR output: deterministic)
        from app.ocr import OcrLine, OcrResult

        def box(y, h, w=600):
            return [[20, y], [20 + w, y], [20 + w, y + h], [20, y + h]]

        lines = [OcrLine("Kollagen kapsulalari", box(20, 80), 0.99, "latin"),
                 OcrLine("teri va bo'g'imlar uchun", box(120, 60), 0.99, "latin"),
                 OcrLine("Narxi 250 000 so'm", box(200, 60), 0.99, "latin"),
                 OcrLine("Ishlab chiqaruvchi: Vitam1n Lab", box(290, 12), 0.62, "latin")]

        class FixedOcr:
            def __call__(self, image):
                r = OcrResult(lines, 1080, 320, 1.0)
                pos = 0
                for line in lines:
                    r.line_offsets.append((pos, pos + len(line.text)))
                    pos += len(line.text) + 1
                return r

        unread = analyze_image(self.paths["bfq_mayda"], ocr=FixedOcr())
        self.assertGreater(unread.ocr.small_blocks(RELIABLE_SCORE), 0)
        f = self._ogoh(unread)
        self.assertEqual(f.level, "SARIQ")
        self.assertIn("mayda yoki o'qilmadi", f.question)
        photo = analyze_image(self.paths["bfq_mayda"], ocr=self.ocr, source_type="banner")
        f = self._ogoh(photo)
        self.assertEqual(f.level, "SARIQ")
        self.assertIn("Kamera fotosi", f.explanation)

    def test_small_print_needs_a_condition(self):
        """R-YASHIRIN-SHART "mayda shrift" only for small lines with a condition sign (leader)."""
        from app.ocr import analyze_image

        a = self.analyze("bfq_mayda")  # small line = manufacturer address, no condition
        self.assertFalse([f for f in a.result.findings if "mayda_shrift" in f.signal])
        old = analyze_image(self.paths["bfq_mayda"], ocr=self.ocr, small_print_finding="eski")
        self.assertTrue([f for f in old.result.findings if "mayda_shrift" in f.signal])

    def test_exif_rotated_phone_photo(self):
        """A portrait phone photo: pixels stored sideways + EXIF Orientation 6. OCR, boxes and size must be upright."""
        from PIL import Image

        from app.ocr import analyze_image, open_upright

        up = Image.open(self.paths["valyuta_uz"]).convert("RGB")
        w, h = up.size
        side = up.rotate(90, expand=True)  # what the phone writes
        exif = side.getexif()
        exif[0x0112] = 6  # "rotate 90 clockwise to view"
        photo = Path(self.tmp.name) / "telefon.jpg"
        side.save(photo, format="JPEG", quality=95, exif=exif.tobytes())
        self.assertEqual(open_upright(photo).size, (w, h))
        for src in (photo, photo.read_bytes()):
            a = analyze_image(src, ocr=self.ocr)
            self.assertEqual((a.ocr.width, a.ocr.height), (w, h))
            self.assertIn("899$", a.ocr.text)
            self.assertIn("R-VALYUTA", a.result.rule_ids)
            for line in a.ocr.lines:
                self.assertTrue(all(0 <= x <= w and 0 <= y <= h for x, y in line.box))

    def test_lines_have_box_and_score(self):
        a = self.analyze("valyuta_uz")
        for line in a.ocr.lines:
            self.assertEqual(len(line.box), 4)
            self.assertGreaterEqual(line.score, 0.5)
            self.assertIn(line.model, ("latin", "cyrillic"))


def _fixed_ocr(lines_spec, size=(4080, 3072)):
    """An OCR stand-in returning fixed lines [(text, y, height, score)], to test the Claude reader logic."""
    from app.ocr import OcrLine, OcrResult

    def box(y, h, w=1800):
        return [[100, y], [100 + w, y], [100 + w, y + h], [100, y + h]]

    lines = [OcrLine(t, box(y, h), sc, "latin") for t, y, h, sc in lines_spec]

    class FixedOcr:
        def __call__(self, image):
            r = OcrResult(lines, size[0], size[1], 1.0)
            pos = 0
            for line in lines:
                r.line_offsets.append((pos, pos + len(line.text)))
                pos += len(line.text) + 1
            return r

    return FixedOcr()


class TestClaudeReader(unittest.TestCase):
    """Leader: a camera photo with unreliable OCR is read by Claude (LLM_MODE=claude only). Here a
    fake reader stands in for Claude (no network)."""

    HARD = [("Elf Bar 5OOO vap", 400, 160, 0.71), ("15O OOO so'rn", 700, 90, 0.62),
            ("yetkaz1b ber1sh", 900, 60, 0.66), ("TOSHKENT", 2800, 40, 0.97)]

    def setUp(self):
        self.calls = []

    def reader(self, image, o):
        self.calls.append(o.text)
        return "Elf Bar 5000 vape\n150 000 so'm\nyetkazib berish", {"chaqiruvlar": 1, "model": "soxta", "narx_usd": 0.01}

    def test_hard_photo_is_read_by_claude(self):
        from app.ocr import analyze_image, ocr_unreliable

        ocr = _fixed_ocr(self.HARD)
        self.assertTrue(ocr_unreliable(ocr(None))[0])
        a = analyze_image(b"", ocr=ocr, source_type="banner", reader=self.reader, reference_date="2026-12-01")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(a.text_source, "claude")
        self.assertIn("R-TAMAKI", a.result.rule_ids)
        d = a.to_dict()
        self.assertEqual(d["matn_manbasi"], "claude")
        self.assertTrue(d["ocr"]["claude_oqidi"])
        self.assertIn("Elf Bar 5OOO", d["ocr"]["ocr_matni"])
        self.assertIn("sabab", d["claude_oqish"])
        tam = next(i for i, f in enumerate(a.result.findings) if f.rule_id == "R-TAMAKI")
        self.assertTrue(a.finding_boxes[tam])  # the finding text was found among the OCR lines -> box

    def test_reader_not_used_when_not_needed(self):
        from app.ocr import analyze_image

        good = [(t, y, h, 0.98) for t, y, h, _ in self.HARD]
        a = analyze_image(b"", ocr=_fixed_ocr(good), source_type="banner", reader=self.reader)
        self.assertEqual((a.text_source, self.calls), ("ocr", []))  # OCR reliable
        b = analyze_image(b"", ocr=_fixed_ocr(self.HARD, size=(1080, 1080)), reader=self.reader)
        self.assertEqual((b.text_source, self.calls), ("ocr", []))  # not a camera photo (Telegram image)

    def test_reader_failure_keeps_ocr(self):
        from app.ocr import analyze_image

        a = analyze_image(b"", ocr=_fixed_ocr(self.HARD), source_type="banner", reader=lambda image, o: None)
        self.assertEqual(a.text_source, "ocr")
        self.assertNotIn("claude_oqidi", a.to_dict()["ocr"])


class TestRowGrouping(unittest.TestCase):
    def test_words_on_one_row_merge(self):
        from app.ocr import group_rows

        def box(x0, y0, x1, y1):
            return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]

        boxes = [box(39, 125, 102, 168), box(93, 120, 256, 176), box(261, 124, 339, 164),  # row 1
                 box(30, 195, 150, 225), box(156, 194, 305, 226),  # row 2
                 box(700, 196, 800, 224)]  # far away on row 2 -> own segment
        self.assertEqual(group_rows(boxes), [[0, 1, 2], [3, 4], [5]])

    @staticmethod
    def _tilted(x0, y0, width, height, deg):
        """A text box of the given size whose top-left corner is (x0, y0), turned by deg (y down)."""
        import math

        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        return [[x0 + dx * c - dy * s, y0 + dx * s + dy * c] for dx, dy in ((0, 0), (width, 0), (width, height),
                                                                           (0, height))]

    def test_tilted_lines_stay_apart(self):
        """Dev photo: paragraph lines at 5-6 degrees were merged into one box (read as garbage)."""
        from app.ocr import group_rows, line_box, text_skew

        # four 1600 px lines, 120 px high, 125 px apart, tilted 5.6 degrees; each split into two word boxes
        boxes = []
        for k in range(4):
            boxes.append(self._tilted(760, 2400 + 125 * k, 700, 120, 5.6))
            x1, y1 = self._tilted(760, 2400 + 125 * k, 760, 120, 5.6)[1]
            boxes.append(self._tilted(x1, y1, 840, 120, 5.6))
        self.assertLess(len(group_rows(boxes)), 4)  # the old grouping merges neighbouring lines
        skew = text_skew(boxes)
        self.assertAlmostEqual(skew, 5.6, places=1)
        rows = group_rows(boxes, skew=skew)
        self.assertEqual(rows, [[0, 1], [2, 3], [4, 5], [6, 7]])
        # the merged box follows the line: height ~ line height, not the 280 px of an upright rectangle
        b = line_box(boxes, rows[0], skew)
        height = ((b[3][0] - b[0][0]) ** 2 + (b[3][1] - b[0][1]) ** 2) ** 0.5
        self.assertLess(height, 130)

    def test_straight_image_is_unchanged(self):
        from app.ocr import line_box, text_skew

        boxes = [[[39, 125], [102, 125], [102, 168], [39, 168]], [[93, 120], [256, 121], [256, 176], [93, 176]]]
        self.assertEqual(text_skew(boxes), 0.0)  # below DESKEW_MIN_DEG
        self.assertEqual(line_box(boxes, [0, 1]).tolist(), [[39, 120], [256, 120], [256, 176], [39, 176]])

    def test_straight_headline_on_tilted_page_keeps_its_height(self):
        from app.ocr import line_box

        boxes = [self._tilted(400, 900, 500, 200, 0.0), self._tilted(950, 900, 600, 200, 0.0)]
        b = line_box(boxes, [0, 1], skew=5.6)  # the page is tilted, this headline is not
        self.assertAlmostEqual(b[3][1] - b[0][1], 200, delta=1)


class TestScriptChoice(unittest.TestCase):
    """Latin/Cyrillic reading choice (dev photos, checked on the Telegram dev images)."""

    def test_cyrillic_read_as_latin(self):
        from app.ocr import choose_reading

        cases = [({"latin": ("AEHb OTKPbITbIX", 0.96), "cyrillic": ("ДЕНЬ ОТКРЫТЫХ", 0.95)}, "cyrillic"),
                 ({"latin": ("ABEPE", 0.99), "cyrillic": ("ДВЕРЕЙ", 0.92)}, "cyrillic"),
                 ({"latin": ("HICHXOJIOTHIK", 0.82), "cyrillic": ("ПСИХОЛОГИК", 0.77)}, "cyrillic")]
        for options, want in cases:
            self.assertEqual(choose_reading(options), "latin")  # old choice
            self.assertEqual(choose_reading(options, script_rule=True), want, options)

    def test_latin_text_is_kept(self):
        from app.ocr import choose_reading

        # Latin text whose Cyrillic reading has only look-alike letters: no reason to switch
        self.assertEqual(choose_reading({"latin": ("MAKTAB", 0.95), "cyrillic": ("МАКТАВ", 0.94)}, True), "latin")
        self.assertEqual(choose_reading({"latin": ("TOSHKENT", 0.97), "cyrillic": ("ТОШКЕНТ", 0.90)}, True), "latin")

    def test_uzbek_apostrophe(self):
        from app.ocr import choose_reading

        self.assertEqual(choose_reading({"latin": ("Boshlang'ich", 0.92), "cyrillic": ("Boshlangich", 0.96)}),
                         "cyrillic")
        self.assertEqual(choose_reading({"latin": ("Boshlang'ich", 0.92), "cyrillic": ("Boshlangich", 0.96)}, True),
                         "latin")
        # a different reading is not switched (Telegram dev image: a gold bar "999.9")
        self.assertEqual(choose_reading({"latin": ("399.9", 0.97), "cyrillic": ("999.9", 0.99)}, True), "cyrillic")

    def test_engine_default_is_unchanged(self):
        import inspect

        from app.ocr import OcrEngine

        params = inspect.signature(OcrEngine.__init__).parameters
        self.assertIs(params["deskew"].default, False)
        self.assertIs(params["script_rule"].default, False)


if __name__ == "__main__":
    unittest.main()
