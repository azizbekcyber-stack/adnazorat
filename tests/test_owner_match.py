"""Account owner = the person shown: R-SHAXS-ROZILIK does not apply (app/owner_match)."""
import unittest

from app.owner_match import finding_is_owner, names_owner, phon_key


def finding(quote: str | None, izoh: str = "", rule: str = "R-SHAXS-ROZILIK") -> dict:
    return {"qoida_id": rule, "daraja": "SARIQ", "izoh": izoh,
            "parchalar": [{"start": 0, "end": len(quote), "matn": quote}] if quote else []}


class TestPhonetic(unittest.TestCase):
    def test_username_name_and_cyrillic_share_a_key(self):
        self.assertEqual(phon_key("asalshodieva"), phon_key("Asal Shodiyeva"))
        self.assertEqual(phon_key("asalshodieva"), phon_key("Асал Шодиева"))

    def test_owner_named(self):
        o = ["asalshodieva"]
        self.assertEqual(names_owner("men asal shodiyeva", o), "asal shodiyeva")
        self.assertTrue(names_owner("Асал Шодиева тавсия қилади", o))
        self.assertTrue(names_owner("Shodiyeva", o))  # the surname alone (7+ letters)
        self.assertTrue(names_owner("salom, men Otabek", ["otabek_blog"]))  # username tail dropped

    def test_someone_else_not_owner(self):
        o = ["asalshodieva", "Asal Shodieva"]
        for t in ("Mirziyoyev tavsiya qiladi", "Gulnoza Karimova", "salom asal", "Asal opa"):
            self.assertIsNone(names_owner(t, o), t)


class TestFinding(unittest.TestCase):
    def test_quote_decides(self):
        o = ["asalshodieva"]
        self.assertTrue(finding_is_owner(finding("men asal shodiyeva"), o))
        # the quote names somebody else: kept, even if the explanation mentions the owner
        self.assertIsNone(finding_is_owner(finding("Mirziyoyev tavsiya qilgan", "Asal Shodiyeva postida"), o))
        self.assertIsNone(finding_is_owner(finding("men asal shodiyeva", rule="R-IDENT"), o))

    def test_no_quote_uses_explanation(self):  # an image finding has no quote
        self.assertTrue(finding_is_owner(finding(None, "Rasmda Asal Shodiyeva tasviri"), ["asalshodieva"]))


class TestReevaluate(unittest.TestCase):
    def test_owner_person_falls_other_findings_stay(self):
        from app.reevaluate import judge

        rep = {"topilmalar": [finding("men asal shodiyeva"),
                              {"qoida_id": "R-SOGLIQ", "daraja": "SARIQ", "parchalar": [], "izoh": ""}]}
        v = judge({}, rep, ["asalshodieva"])
        self.assertTrue(v["turadi"])
        self.assertEqual(v["olib_tashlanadi"], ["R-SHAXS-ROZILIK"])
        v = judge({}, {"topilmalar": [finding("men asal shodiyeva")]}, ["asalshodieva"])
        self.assertFalse(v["turadi"])  # nothing left: the alert falls

    def test_native_alert_is_not_cancelled(self):  # a likely hidden ad: an alert by design, without a level
        from app.reevaluate import judge

        a = {"tasnif": {"turi": "yashirin_reklama_ehtimoli", "manba_turi": "bloger", "belgilar": []}}
        self.assertTrue(judge(a, {"topilmalar": []}, ["n1zamoff"])["turadi"])


class TestEngine(unittest.TestCase):
    def test_drop_from_engine_result(self):
        from app.api import create_app
        from app.owner_match import drop_owner_person
        from app.guard import check_llm_finding
        import tempfile

        svc = create_app(data_dir=tempfile.mkdtemp(), llm_mode="none").state.svc
        eng = svc.engine
        text = "Salom, men Asal Shodiyeva, bugun sizga krem haqida aytaman"
        res = eng.analyze(text, force=True)
        g = check_llm_finding(eng, {"qoida_id": "R-SHAXS-ROZILIK", "modda": 16, "iqtibos": "", "daraja": "SARIQ",
                                    "parcha": "men Asal Shodiyeva", "izoh": "taniqli shaxs"}, text)
        eng.add_finding(res, g.finding)
        self.assertIn("R-SHAXS-ROZILIK", [f.rule_id for f in res.findings])
        note = drop_owner_person(eng, res, ["asalshodieva"])
        self.assertTrue(note)
        self.assertNotIn("R-SHAXS-ROZILIK", [f.rule_id for f in res.findings])
        self.assertIn("N-AKKAUNT-EGASI", [n.id for n in res.notes])
        self.assertIsNone(drop_owner_person(eng, res, ["boshqa_akkaunt"]))


if __name__ == "__main__":
    unittest.main()
