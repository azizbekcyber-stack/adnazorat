import unittest

from app.guard import check_llm_finding
from app.rules import get_engine

AD = "Bu kapsulalar qandli diabetni davolaydi!"


class TestGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = get_engine()

    def test_valid_finding_passes(self):
        g = check_llm_finding(self.eng, {
            "qoida_id": "R-BFQ-DAVO", "modda": 35, "daraja": "QIZIL", "parcha": "davolaydi",
            "iqtibos": "ular dori vositalari hisoblanadi va (yoki) davolash xossalariga ega degan taassurotni uyg'otmasligi",
        }, AD)
        self.assertTrue(g.ok, g.problems)
        self.assertEqual(g.finding.level, "QIZIL")
        self.assertEqual(g.finding.spans[0].text, "davolaydi")
        self.assertEqual(g.finding.citations[0].article, 35)  # shown citation comes from the JSON

    def test_invented_rule_is_dropped(self):
        g = check_llm_finding(self.eng, {"qoida_id": "R-OYLAB-TOPILGAN", "modda": 99}, AD)
        self.assertIsNone(g.finding)
        self.assertFalse(g.ok)

    def test_wrong_article_or_quote_becomes_sariq(self):
        g = check_llm_finding(self.eng, {"qoida_id": "R-BFQ-DAVO", "modda": 16, "daraja": "QIZIL"}, AD)
        self.assertFalse(g.ok)
        self.assertEqual(g.finding.level, "SARIQ")
        g = check_llm_finding(self.eng, {"qoida_id": "R-BFQ-DAVO", "modda": 35, "daraja": "QIZIL",
                                         "iqtibos": "BFQ reklamasi butunlay taqiqlanadi"}, AD)
        self.assertFalse(g.ok)
        self.assertEqual(g.finding.level, "SARIQ")
        self.assertIn("tasdiqlanmadi", g.finding.explanation)

    def test_llm_cannot_raise_severity(self):
        g = check_llm_finding(self.eng, {"qoida_id": "R-SUPERLATIV", "modda": 5, "daraja": "QIZIL"}, "Eng zo'r narx")
        self.assertTrue(g.ok)
        self.assertEqual(g.finding.level, "SARIQ")


if __name__ == "__main__":
    unittest.main()
