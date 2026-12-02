"""Promotion end dates (app/dates.py) for R-AKSIYA-MUDDAT."""
import datetime as dt
import unittest

from app.dates import exif_date, expired_promotions, parse_date, promo_end_dates
from app.normalize import fold_key

REF = dt.date(2026, 12, 1)


def ends(text, ref=REF):
    return [(m.date.isoformat(), m.kind) for m in promo_end_dates(fold_key(text), ref)]


class TestPromoEndDates(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(ends("Aksiya 30.11.2026 gacha"), [("2026-11-30", "gacha")])
        self.assertEqual(ends("Aksiya 30-noyabrgacha davom etadi"), [("2026-11-30", "gacha")])
        self.assertEqual(ends("Акция 30-ноябргача"), [("2026-11-30", "gacha")])
        self.assertEqual(ends("Скидки до 30 ноября!"), [("2026-11-30", "do")])
        self.assertEqual(ends("Акция с 1 по 30 ноября 2026 г."), [("2026-11-30", "do")])
        self.assertEqual(ends("Chegirma 1–30 noyabr"), [("2026-11-30", "range")])
        self.assertEqual(ends("Aksiya 01.11.2026 – 30.11.2026"), [("2026-11-30", "range")])
        self.assertEqual(ends("Chegirmalar 30-noyabrda tugaydi"), [("2026-11-30", "tugaydi")])
        self.assertEqual(ends("Aksiya muddati: 28.11.2026"), [("2026-11-28", "do")])

    def test_year_inference(self):
        # no year: the year closest to the reference date
        self.assertEqual(ends("Акция действует до 15.01"), [("2027-01-15", "do")])
        self.assertEqual(ends("Aksiya 25-noyabrgacha"), [("2026-11-25", "gacha")])
        self.assertEqual(ends("Aksiya 30.11.26 gacha"), [("2026-11-30", "gacha")])

    def test_not_dates(self):
        for t in ["Narxi 12.50 dollar, aksiya", "Tel: 90-123-45-67 aksiya", "narx 1.250.000 so'm aksiya",
                  "Aksiya 1-noyabrdan boshlandi"]:
            self.assertEqual(ends(t), [], t)

    def test_expired_needs_promo_context(self):
        self.assertTrue(expired_promotions(fold_key("Aksiya 30.11.2026 gacha"), REF))
        self.assertFalse(expired_promotions(fold_key("Qabul 30-noyabrgacha davom etadi"), REF))
        self.assertFalse(expired_promotions(fold_key("Aksiya 31-dekabrgacha"), REF))
        self.assertFalse(expired_promotions(fold_key("Aksiya 30.11.2026 gacha"), dt.date(2026, 11, 30)))

    def test_parse_and_exif(self):
        self.assertEqual(parse_date("2026-11-26T09:15:00+00:00"), dt.date(2026, 11, 26))
        self.assertIsNone(parse_date(""))
        from PIL import Image

        img = Image.new("RGB", (10, 10))
        exif = img.getexif()
        exif.get_ifd(0x8769)[36867] = "2026:12:01 07:22:14"
        import io

        buf = io.BytesIO()
        img.save(buf, format="JPEG", exif=exif.tobytes())
        buf.seek(0)
        self.assertEqual(exif_date(Image.open(buf)), dt.date(2026, 12, 1))
        self.assertIsNone(exif_date(Image.new("RGB", (5, 5))))


if __name__ == "__main__":
    unittest.main()
