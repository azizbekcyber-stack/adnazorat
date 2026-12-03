"""Re-analysis of an alert's post with report versions (Monitor.reanalyze_alert, POST .../qayta-tahlil):
the new report is v2, v1 is kept and openable, the audit log has the row, a report without a violation cancels."""
import json
import tempfile
import unittest
from pathlib import Path

AD = "Faqat bugun! Eng arzon narxlar, 50% chegirma. Buyurtma: +998 90 123 45 67"


class TestReanalyze(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from app.api import create_app

        self.tmp = tempfile.TemporaryDirectory()
        app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        self.c, self.svc = TestClient(app), app.state.svc
        self.m = self.svc.get_monitor()
        rep = self.svc.analyze_text(AD, kirish_turi="havola", kanal="dokon",
                                    dalil_extra={"manba": "kuzatuv", "platforma": "telegram"})
        self.assertIn(rep["daraja"], ("QIZIL", "SARIQ"))
        rep.pop("qoidalar_versiyasi")  # a report from before the rules version was stored
        self.svc.save(rep)
        self.v1 = rep["id"]
        self.aid = self.m._alert({"platforma": "telegram", "kanal": "dokon", "id": "7", "havola": "https://t.me/dokon/7"},
                                 rep, [])

    def tearDown(self):
        self.tmp.cleanup()

    def test_v2_keeps_v1_and_writes_audit(self):
        from app.reevaluate import RULES_VERSION

        before = self.c.get(f"/api/monitoring/alerts/{self.aid}").json()["hisobot_tarixi"]
        self.assertEqual([(r["versiya"], r["qoidalar"], r["joriy"]) for r in before], [(1, "v4", True)])
        r = self.c.post(f"/api/monitoring/alerts/{self.aid}/qayta-tahlil?sabab=qoida%20v5")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["oldingi"]["versiya"], r.json()["yangi"]["versiya"]), (1, 2))
        a = self.c.get(f"/api/monitoring/alerts/{self.aid}").json()
        h = a["hisobot_tarixi"]
        self.assertEqual([(x["versiya"], x["qoidalar"], x["joriy"]) for x in h],
                         [(1, "v4", False), (2, RULES_VERSION, True)])
        self.assertEqual(h[0]["hisobot_id"], self.v1)
        self.assertNotEqual(a["hisobot"]["id"], self.v1)
        self.assertEqual(a["hisobot"]["id"], h[1]["hisobot_id"])
        self.assertEqual(self.c.get(f"/api/reports/{self.v1}").status_code, 200)  # v1 is not deleted, it opens
        audit = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text().splitlines()]
        row = next(x for x in audit if x["amal"] == "qayta_tahlil")
        self.assertEqual((row["manba"], row["oldin"]["hisobot_id"], row["keyin"]["versiya"], row["keyin"]["sabab"]),
                         (f"bildirishnoma/{self.aid}", self.v1, 2, "qoida v5"))
        # general: a third run is v3
        self.c.post(f"/api/monitoring/alerts/{self.aid}/qayta-tahlil")
        self.assertEqual([x["versiya"] for x in self.c.get(f"/api/monitoring/alerts/{self.aid}").json()["hisobot_tarixi"]],
                         [1, 2, 3])

    def test_no_violation_left_cancels_not_deletes(self):
        clean = self.svc.analyze_text("Salom, bugun ob-havo yaxshi.", kirish_turi="havola",
                                      dalil_extra={"manba": "kuzatuv", "platforma": "telegram"})
        self.m._analyze = lambda post: clean
        self.m.reanalyze_alert(self.aid)
        a = json.loads((self.m.dir / "alerts" / f"{self.aid}.json").read_text())
        self.assertEqual(a["holat"], "bekor_qilindi")
        self.assertIn("qayta tahlilda", a["tizim_sababi"])
        self.assertEqual(len(a["hisobot_tarixi"]), 2)

    def test_unknown_alert_404(self):
        self.assertEqual(self.c.post("/api/monitoring/alerts/000000000000/qayta-tahlil").status_code, 404)


if __name__ == "__main__":
    unittest.main()
