import unittest

from app.law import CitationError, load_law


class TestLaw(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.law = load_law()

    def test_cite_is_verbatim(self):
        c = self.law.cite(16, ["Reklamada quyidagilar taqiqlanadi:", "chet el valyutasida"])
        self.assertEqual(c.article, 16)
        paras = self.law.article(16)["paragraphs"]
        for i, part in zip(c.paragraphs, c.parts):
            self.assertEqual(paras[i], part)
        self.assertIn("valyutasida", c.text)

    def test_anchor_must_be_unique(self):
        with self.assertRaises(CitationError):
            self.law.cite(16, ["reklama"])  # many paragraphs
        with self.assertRaises(CitationError):
            self.law.cite(16, ["bunday matn qonunda yo'q"])
        with self.assertRaises(CitationError):
            self.law.cite(99, ["x"])

    def test_verify_quote(self):
        self.assertTrue(self.law.verify_quote("narxlarni (tariflarni) chet el valyutasida ko'rsatish", 16))
        self.assertTrue(self.law.verify_quote("Reklamada quyidagilar taqiqlanadi: … chet el valyutasida ko‘rsatish", 16))
        self.assertFalse(self.law.verify_quote("narxlarni chet el valyutasida ko'rsatish mumkin", 16))
        self.assertFalse(self.law.verify_quote("narxlarni (tariflarni) chet el valyutasida ko'rsatish", 46))
        self.assertTrue(self.law.verify_quote("narxlarni (tariflarni) chet el valyutasida ko'rsatish"))  # any article


if __name__ == "__main__":
    unittest.main()
