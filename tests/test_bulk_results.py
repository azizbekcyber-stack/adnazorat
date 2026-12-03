"""Bulk check results per post (app/bulk_results.py): seen posts listed with their stored result and counted in every
count, "natija saqlanmagan" when there is none, a missing alert made for a stored reklama QIZIL/SARIQ result (never
twice), old records rebuilt; the brand-account rule re-applied to stored results without the LLM (app/reevaluate.py)."""
import json
import unittest

from tests.test_bulk_check import Base

LINK = "https://www.instagram.com/brand.uz/"


class TestSeenPosts(Base):
    def link_check(self, n=6):  # all 6 posts of the fake account
        return self.wait(self.lc.start(LINK, n)["id"])

    def test_link_checked_posts_are_listed_counted_and_get_alerts(self):
        lc = self.link_check()
        before = self.svc.monitor.alerts()["jami"]
        r = self.wait(self.lc.start_bulk(["ig-brand.uz"], self.mode(n=10))["id"])  # all 6
        ads = [p for p in lc["postlar"] if p["tur"] == "reklama" and p["daraja"] in ("QIZIL", "SARIQ")]
        self.assertTrue(ads)
        s = r["manbalar"][0]
        c = s["sanoqlar"]
        self.assertEqual((c["avval_korilgan"], c["tekshirildi"], c["natijasiz"]), (6, 6, 0))
        self.assertEqual((c["reklama"], c["noaniq"], c["oddiy"]),
                         tuple(lc["sanoqlar"][k] for k in ("reklama", "noaniq", "oddiy")))
        self.assertEqual(c["QIZIL"] + c["SARIQ"], lc["sanoqlar"]["QIZIL"] + lc["sanoqlar"]["SARIQ"])
        self.assertEqual({p["avval"]["tekshiruv"] for p in s["postlar"]}, {lc["id"]})
        self.assertTrue(all(p["avval"]["tekshiruv_turi"] == "havola" and p["avval"]["sana"] for p in s["postlar"]))
        self.assertEqual(c["bildirishnoma"], len(ads))
        self.assertEqual(self.svc.monitor.alerts()["jami"], before + len(ads))
        # list order: QIZIL -> SARIQ -> noaniq -> oddiy
        order = [(p["tur"] != "reklama", {"QIZIL": 0, "SARIQ": 1}.get(p.get("daraja"), 2) if p["tur"] == "reklama"
                  else {"noaniq": 3, "oddiy": 4}[p["tur"]]) for p in s["postlar"]]
        self.assertEqual(order, sorted(order))
        # again: the same alerts, none made twice
        r2 = self.wait(self.lc.start_bulk(["ig-brand.uz"], self.mode(n=10))["id"])
        self.assertEqual(self.svc.monitor.alerts()["jami"], before + len(ads))
        self.assertEqual(r2["manbalar"][0]["sanoqlar"]["bildirishnoma"], len(ads))

    def test_seen_without_stored_result_is_not_counted_as_zero(self):
        for i in range(2):
            self.svc.monitor.mark_seen("ig:brand.uz", f"ig{i}")  # seen, but no stored result anywhere
        r = self.wait(self.lc.start_bulk(["ig-brand.uz"], self.mode(n=5))["id"])
        c = r["manbalar"][0]["sanoqlar"]
        self.assertEqual((c["avval_korilgan"], c["natijasiz"], c["tekshirildi"]), (2, 2, 3))
        self.assertEqual(c["reklama"] + c["noaniq"] + c["oddiy"], 3)
        rows = [p for p in r["manbalar"][0]["postlar"] if p["holat"] == "natijasiz"]
        self.assertEqual(sorted(p["post_id"] for p in rows), ["ig0", "ig1"])

    def test_old_record_without_post_list_is_rebuilt(self):
        from app.bulk_results import rebuild_bulk_record

        lc = self.link_check()
        old = {"id": "0123456789ab", "tur": "ommaviy_tekshiruv", "rejim": {"rejim": "n", "n": 5},
               "boshlangan": "2099-01-01T00:00:00+00:00", "tugagan": "2099-01-01T00:00:01+00:00",
               "manbalar": [{"id": "ig-brand.uz", "manba": "brand.uz", "platforma": "instagram", "holat": "tayyor",
                             "jami": 5, "tayyor": 5, "sanoqlar": {"avval_korilgan": 5}, "bildirishnomalar": []}],
               "sanoqlar": {"avval_korilgan": 5}}
        self.assertTrue(rebuild_bulk_record(self.lc, self.svc.monitor, old))
        c = old["manbalar"][0]["sanoqlar"]
        self.assertEqual((c["tekshirildi"], c["avval_korilgan"]), (5, 5))
        self.assertEqual(c["QIZIL"] + c["SARIQ"], lc["sanoqlar"]["QIZIL"] + lc["sanoqlar"]["SARIQ"])
        self.assertIn("qayta tiklandi", old["qayta_tiklandi"])
        self.assertFalse(rebuild_bulk_record(self.lc, self.svc.monitor, old))  # once


class TestBrandRule(Base):
    def test_stored_noaniq_of_a_brand_becomes_its_ad_with_alerts(self):
        from app.reevaluate import apply_brand_rule

        self.reg.add("instagram", "1x_test", None, "test", turi="brend")
        reps = [self.svc.analyze_text("DemoBet: sport stavkalari! 500% bonus, promokod SPORT500", kirish_turi="havola",
                                      dalil_extra={"manba": "kuzatuv", "platforma": "instagram"}) for _ in range(3)]
        self.assertTrue(all(r["daraja"] == "QIZIL" for r in reps))
        rows = [{"post_id": f"p{i}", "havola": f"https://www.instagram.com/p/X{i}/", "sana": "2026-12-01T10:00:00+0000",
                 "holat": "tayyor", "tur": "noaniq" if i else "reklama", "sabab": "aniq emas",
                 "reklama_shakli": None if i else "oz_mahsuloti", "hisobot": r["id"], "daraja": "QIZIL",
                 "sarlavha": "Qimor"} for i, r in enumerate(reps)]
        rec = {"id": "aaaaaaaaaaaa", "tur": "tekshiruv", "platforma": "instagram", "manba": "1x_test",
               "manba_turi": "brend", "tugagan": "2026-12-03T06:23:26+00:00", "postlar": rows,
               "sanoqlar": {"tekshirildi": 3, "reklama": 1, "noaniq": 2, "oddiy": 0, "QIZIL": 3, "SARIQ": 0}}
        (self.lc.dir / "aaaaaaaaaaaa.json").write_text(json.dumps(rec))
        self.assertEqual(len(apply_brand_rule(self.lc, self.svc.monitor, self.svc, dry_run=True)), 2)
        out = apply_brand_rule(self.lc, self.svc.monitor, self.svc)
        self.assertEqual(len(out), 2)
        rec = json.loads((self.lc.dir / "aaaaaaaaaaaa.json").read_text())
        self.assertEqual((rec["sanoqlar"]["reklama"], rec["sanoqlar"]["noaniq"]), (3, 0))
        self.assertTrue(all(p["tur"] == "reklama" and p["reklama_shakli"] == "oz_mahsuloti" for p in rec["postlar"]))
        self.assertEqual(rec["postlar"][1]["llm_asl"]["turi"], "noaniq")
        rep = self.svc.load(reps[1]["id"])
        self.assertEqual(rep["dalil"]["post_tasnifi"]["llm_asl"]["turi"], "noaniq")  # the model's answer is kept
        alerts = [a for a in self.svc.monitor._alerts_raw() if a["kanal"] == "1x_test"]
        self.assertEqual(len(alerts), 2)  # the 2 reclassified QIZIL (the 3rd was reklama before: its alert is not ours)
        audit = [json.loads(x) for x in (self.svc.monitor.dir / "audit.jsonl").read_text().splitlines()]
        self.assertEqual(sum(a["amal"] == "tizim_brend_qoidasi" for a in audit), 2)
        self.assertEqual(apply_brand_rule(self.lc, self.svc.monitor, self.svc), [])  # idempotent
        # the re-evaluation that follows (scripts/qayta_baholash.py) keeps them: the registry says "brend"
        from app.reevaluate import reevaluate

        rows = {r["id"]: r for r in reevaluate(self.svc.monitor, self.svc)}
        self.assertTrue(all(rows[a["id"]]["keyin"] == "yangi" for a in alerts), rows)
        # a cancellation by the system that the current rules do not support is undone (with an audit row)
        aid = alerts[0]["id"]
        a = json.loads((self.svc.monitor.dir / "alerts" / f"{aid}.json").read_text())
        a.update({"holat": "bekor_qilindi", "tizim_sababi": "Tizim tomonidan bekor qilindi (xato)"})
        self.svc.monitor._save(f"alerts/{aid}.json", a)
        reevaluate(self.svc.monitor, self.svc)
        a = json.loads((self.svc.monitor.dir / "alerts" / f"{aid}.json").read_text())
        self.assertEqual(a["holat"], "yangi")
        self.assertNotIn("tizim_sababi", a)
        audit = [json.loads(x) for x in (self.svc.monitor.dir / "audit.jsonl").read_text().splitlines()]
        self.assertTrue(any(x["amal"] == "tizim_qayta_ochdi" and x["manba"] == f"bildirishnoma/{aid}" for x in audit))


if __name__ == "__main__":
    unittest.main()
