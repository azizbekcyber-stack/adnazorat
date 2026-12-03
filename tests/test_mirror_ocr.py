"""Mirror OCR (app/video_ads.ocr_both_ways): a frame with text reversed by a selfie camera or a mirror (MODALIY on a
bottle in a mirror) is read the right way; normal text stays as it was. Real OCR on a synthetic frame; skipped if
the OCR models or a font are missing."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _font(size):
    from PIL import ImageFont

    spec = importlib.util.spec_from_file_location("make_banners", ROOT / "scripts" / "make_banners.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return ImageFont.truetype(mod.find_font(), size)


def frame(path: Path, text: str, mirrored: bool, extra: str | None = None) -> None:
    from PIL import Image, ImageDraw, ImageOps

    img = Image.new("RGB", (720, 1280), (236, 226, 214))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((210, 380, 510, 900), 40, fill=(250, 250, 250), outline=(90, 90, 90), width=4)  # a bottle
    d.text((240, 560), text, font=_font(64), fill=(20, 20, 20))
    if mirrored:
        img = ImageOps.mirror(img)
    if extra:  # normal (not mirrored) text on the same frame, e.g. a caption sticker
        ImageDraw.Draw(img).text((60, 1100), extra, font=_font(48), fill=(10, 10, 120))
    img.save(path, quality=92)


class TestMirrorOcr(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            _font(10)
        except FileNotFoundError as e:
            raise unittest.SkipTest(str(e))
        cls.tmp = tempfile.TemporaryDirectory()
        try:
            from app.ocr import get_ocr

            cls.ocr = get_ocr()
            p = Path(cls.tmp.name) / "probe.jpg"
            frame(p, "TEST", False)
            cls.ocr(str(p))
        except Exception as e:  # noqa: BLE001 - no models / no network
            raise unittest.SkipTest(f"OCR ishlamadi: {e}")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, name, text, mirrored, extra=None):
        from app.video_ads import ocr_both_ways

        p = Path(self.tmp.name) / f"{name}.jpg"
        frame(p, text, mirrored, extra)
        return {(ln.text.replace(" ", "").upper(), ln.mirrored) for ln in ocr_both_ways(self.ocr, str(p))}

    def test_mirrored_brand_is_read(self):
        got = self.read("m", "MODALIY", True)
        self.assertIn(("MODALIY", True), got)
        plain = {t for t, _ in {(ln.text.upper(), 0) for ln in self.ocr(str(Path(self.tmp.name) / "m.jpg")).lines}}
        self.assertNotIn("MODALIY", plain)  # the one-way OCR did not read it

    def test_normal_text_stays_and_both_on_one_frame(self):
        self.assertIn(("MODALIY", False), self.read("n", "MODALIY", False))
        got = self.read("b", "MODALIY", True, extra="Ertalabki ritual")
        self.assertIn(("MODALIY", True), got)
        self.assertIn(("ERTALABKIRITUAL", False), got)

    def test_frames_pipeline_marks_the_line(self):
        from app.video_ads import ocr_frames

        d = Path(self.tmp.name) / "kadrlar"
        d.mkdir(exist_ok=True)
        for i in range(2):
            frame(d / f"{i}.jpg", "MODALIY", True)
        lines, counts = ocr_frames([{"indeks": 0, "vaqt_s": 25.0}, {"indeks": 1, "vaqt_s": 35.0}], d, self.ocr)
        brand = [ln for ln in lines if ln.text.replace(" ", "").upper() == "MODALIY"]
        self.assertEqual(len(brand), 1)
        self.assertTrue(brand[0].mirrored)
        self.assertEqual([o[1] for o in brand[0].occurrences], [25.0, 35.0])


if __name__ == "__main__":
    unittest.main()
