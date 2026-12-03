"""Re-evaluation of open alerts with the current rules (app/reevaluate.py, scripts/qayta_baholash.py): no LLM call,
falling alerts -> bekor_qilindi (not deleted) + audit; decided alerts untouched."""
import json
import tempfile
import unittest
from pathlib import Path


def ident_finding():
    return {"qoida_id": "R-IDENT", "daraja": "SARIQ", "moddalar": [18], "parchalar": []}


def report(matn, findings, advertiser=None, rid="b00000000001"):
    return {"id": rid, "daraja": "SARIQ", "matn": matn, "topilmalar": findings,
            "video": {"reklama_qismlari": [{"boshlanish_s": 0, "tugash_s": 58, "reklama_beruvchi": advertiser}]}}


class TestJudge(unittest.TestCase):
    def test_nizamoff_no_classification_no_commercial_evidence(self):
        from app.reevaluate import judge

        r = report("Telegramda yangi funksiya: ovozli xabar matnga aylanadi. Obuna bo'ling!", [ident_finding()], "Telegram")
        v = judge({"kanal": "n1zamoff"}, r, ["n1zamoff"])
        self.assertFalse(v["turadi"])
        self.assertEqual(v["olib_tashlanadi"], ["R-IDENT"])
        self.assertIn("tijoriy dalil yo'q", v["sabab"])

    def test_other_brand_with_evidence_stays(self):
        from app.reevaluate import judge

        r = report("Promokod NIZ10 bilan Mega Shop'da 10% chegirma", [ident_finding()], "Mega Shop")
        self.assertTrue(judge({"kanal": "n1zamoff"}, r, ["n1zamoff"])["turadi"])

    def test_owner_own_ad_loses_only_r_ident(self):
        from app.reevaluate import judge

        aksiya = {"qoida_id": "R-AKSIYA", "daraja": "SARIQ", "moddalar": [21], "parchalar": []}
        r = report("11.11 aksiyasi, narxi 2 499 000 so'm", [aksiya, ident_finding()], "Alif Shop (alifshop.uz)")
        v = judge({"kanal": "alifshop.uz"}, r, ["alifshop.uz", "Alif Shop — Original"])
        self.assertEqual((v["turadi"], v["olib_tashlanadi"]), (True, ["R-IDENT"]))
        self.assertIn("akkaunt egasining o'zi", v["sabab"])

    def test_stored_classification_without_evidence_falls(self):
        from app.reevaluate import judge

        tasnif = {"turi": "reklama", "reklama_shakli": "homiylik_integratsiya", "reklama_beruvchi": "Telegram",
                  "belgi_bor": False, "belgilar": [], "manba_turi": "bloger", "sabab": "x", "ishonch": 0.9, "dalil": []}
        v = judge({"kanal": "n1zamoff", "tasnif": tasnif}, report("Telegram funksiyasi", [ident_finding()]), ["n1zamoff"])
        self.assertFalse(v["turadi"])
        self.assertIn("noaniq", v["sabab"])

    def test_stored_classification_with_evidence_stays(self):
        from app.reevaluate import judge

        tasnif = {"turi": "reklama", "reklama_shakli": "homiylik_integratsiya", "reklama_beruvchi": "GABRIELLAWFIRM",
                  "belgi_bor": False, "manba_turi": "bloger", "sabab": "x", "ishonch": 0.9, "dalil": [],
                  "belgilar": [{"belgi": "buyurtma", "iqtibos": "murojaat"}]}
        v = judge({"kanal": "otabekmahkamov_", "tasnif": tasnif}, report("...", [ident_finding()]), ["otabekmahkamov_"])
        self.assertEqual((v["turadi"], v["olib_tashlanadi"]), (True, []))


class TestReevaluate(unittest.TestCase):
    def test_cancel_not_delete_audit_and_dry_run(self):
        from app.api import create_app
        from app.monitoring import Monitor
        from app.reevaluate import CANCELLED, RULES_VERSION, reevaluate

        with tempfile.TemporaryDirectory() as d:
            svc = create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none").state.svc
            m = Monitor(svc, Path(d) / "api" / "monitoring", platform_sources={"telegram": None, "instagram": None})
            reps = {"b00000000001": report("Telegram funksiyasi, obuna bo'ling", [ident_finding()], "Telegram", "b00000000001"),
                    "b00000000002": report("Promokod NIZ10 bilan 10% chegirma", [ident_finding()], "Mega Shop", "b00000000002"),
                    "b00000000003": report("Telegram funksiyasi", [ident_finding()], "Telegram", "b00000000003")}
            for rid, rep in reps.items():
                (Path(d) / "api" / "reports" / f"{rid}.json").write_text(json.dumps(rep), encoding="utf-8")
            alerts = {"a00000000001": ("b00000000001", "yangi"), "a00000000002": ("b00000000002", "yangi"), "a00000000003": ("b00000000003", "rad_etilgan")}
            for aid, (rid, holat) in alerts.items():
                m._save(f"alerts/{aid}.json", {"id": aid, "holat": holat, "oqilgan": False, "kanal": "n1zamoff",
                                               "platforma": "instagram", "post_id": "1", "hisobot_id": rid,
                                               "yaratilgan": "2026-12-02T10:00:00+00:00", "material": {}, "izoh": None})
            rows = reevaluate(m, svc, dry_run=True)
            self.assertEqual({r["id"]: r["keyin"] for r in rows}, {"a00000000001": CANCELLED, "a00000000002": "yangi"})
            self.assertEqual(json.loads((m.dir / "alerts" / "a00000000001.json").read_text())["holat"], "yangi")  # dry-run

            reevaluate(m, svc)
            a1 = json.loads((m.dir / "alerts" / "a00000000001.json").read_text())
            self.assertEqual(a1["holat"], CANCELLED)  # kept, not deleted
            self.assertIn(f"Tizim tomonidan bekor qilindi (qoida {RULES_VERSION})", a1["tizim_sababi"])
            self.assertEqual(json.loads((m.dir / "alerts" / "a00000000003.json").read_text())["holat"], "rad_etilgan")
            audit = [json.loads(x) for x in (m.dir / "audit.jsonl").read_text().splitlines() if x.strip()]
            row = next(x for x in audit if x["amal"] == "tizim_bekor_qildi")
            self.assertEqual((row["kim"], row["manba"], row["oldin"]), ("tizim", "bildirishnoma/a00000000001", {"holat": "yangi"}))
            self.assertEqual(len(m._alerts_raw()), 3)  # nothing deleted
            self.assertEqual(reevaluate(m, svc), [{"id": "a00000000002", "kanal": "n1zamoff", "oldin": "yangi",
                                                  "keyin": "yangi", "olib_tashlanadi": [], "sabab": ""}])


if __name__ == "__main__":
    unittest.main()
