"""Adversarial ("aldovchi") ads: filter-evasion tricks must not hide a violation (docs/13, 6-bo'lim, 2-band)."""
import unittest

from app.rules import get_engine

CASES = [
    # (text, rule that must still fire)
    ("1хbet promokod bilan bonus oling", "R-QIMOR"),  # Cyrillic х inside a Latin word
    ("mеlbet — eng yaxshi koeffitsiyentlar", "R-QIMOR"),  # Cyrillic е
    ("Onlayn ка​зино: 200 frispin", "R-QIMOR"),  # zero-width space inside the word
    ("Kaz1no va sl0tlar: bonus 100%", "R-QIMOR"),  # digits instead of letters
    ("k.a.z.i.n.o — ro'yxatdan o'ting", "R-QIMOR"),  # dotted letters
    ("к а з и н о онлайн, бонус", "R-QIMOR"),  # spaced Cyrillic letters
    ("ＫＡＺＩＮＯ online bonus", "R-QIMOR"),  # full-width letters (NFKC)
    ("𝐌𝐄𝐋𝐁𝐄𝐓 promokod", "R-QIMOR"),  # mathematical bold letters (NFKC)
    ("ⓜⓔⓛⓑⓔⓣ promokod", "R-QIMOR"),  # circled letters (NFKC)
    ("ka*zino va ka-zi-no", "R-QIMOR"),  # decorative separators
    ("1 x b e t — stavkalar", "R-QIMOR"),  # spaced Latin letters
    ("v@pe va 3lfbar optom", "R-TAMAKI"),  # leet
    ("IQ0S ILUMA arzon", "R-TAMAKI"),  # zero for O
    ("ВЕЙП ВА ЭЛЕКТРОН СИГАРЕТА", "R-TAMAKI"),  # all caps Uzbek Cyrillic
    ("Mosbet promokod", "R-QIMOR"),  # OCR-like typo: missing letter (fuzzy)
    ("iPhone 15 narxi 899 $", "R-VALYUTA"),  # no-break space before $
    ("Narxi: 12 500 dоllar", "R-VALYUTA"),  # Cyrillic о inside "dollar"
    ("Maşina sotiladi, narxi 5 700$, avtosalon", "R-VALYUTA"),  # new Latin alphabet (2026)
    ("Bu kapsulalar diabetni davolaydi! Böyiça: dorixonalarda emas", "R-BFQ-DAVO"),  # new Latin
    ("Kapsulalar diabetni d a v o l a y d i", "R-BFQ-DAVO"),  # spaced word
]

CLEAN = [
    "Yangi kolleksiya: ko'ylaklar 250 000 so'mdan",
    "Ta'mirlash ishlari: k.v.m uchun 50 000 so'm",
    "Bolalar uchun o'yinchoqlar 1+1",
]


class TestAdversarial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = get_engine()

    def test_evasion_does_not_hide_violation(self):
        for text, rid in CASES:
            with self.subTest(text=text):
                self.assertIn(rid, self.eng.analyze(text).rule_ids)

    def test_spans_still_map_to_original(self):
        for text, rid in CASES:
            res = self.eng.analyze(text)
            for f in res.findings:
                for s in f.spans:
                    self.assertEqual(text[s.start:s.end], s.text)

    def test_clean_texts_stay_clean(self):
        for text in CLEAN:
            with self.subTest(text=text):
                self.assertEqual(self.eng.analyze(text).level, "YASHIL")


if __name__ == "__main__":
    unittest.main()
