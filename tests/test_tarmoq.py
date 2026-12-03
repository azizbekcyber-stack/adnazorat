"""Advertiser network (app/tarmoq.py): name normalisation, edges, manual merge / split with audit, the profile
"Brendlar" tab and native signal "f" from the network, TARMOQ=0 changing nothing."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from tests.test_monitoring import POSTS, Base, FakeSource


class TestNames(unittest.TestCase):
    def test_one_advertiser_many_spellings(self):
        from app.tarmoq import canon, display, similar

        keys = [canon(n) for n in ("1XBET", "IXBET OATANS", "1xBet Özbekiston")]
        self.assertTrue(all(similar(keys[0], k) for k in keys))
        self.assertEqual(display({"1XBET": 1, "IXBET OATANS": 1, "1xBet Özbekiston": 1}), "1xBet")
        self.assertEqual(canon("modaily_cis"), canon("MODAILY"))
        self.assertEqual(canon("TECNO (TECNO SPARK 50 Pro)"), "tecno")
        self.assertTrue(similar(canon("MODAILY"), canon("MODALIY (L'Ondon)")))  # an LLM misspelling
        self.assertFalse(similar(canon("TECNO"), canon("HliOS")))
        self.assertFalse(similar(canon("Uzum"), canon("Imkaan")))


class Net(Base):
    """Two bloggers advertising 1xBet under three spellings, one marked, one confirmed case."""

    def setUp(self):
        super().setUp()
        self.m = self.monitor(FakeSource(POSTS))
        self.svc.monitor = self.m
        reps = [("aaaaaaaaaaa1", "bloger_a", "1XBET", False, "yangi", "QIZIL", 1000),
                ("aaaaaaaaaaa2", "bloger_a", "IXBET OATANS", False, "tasdiqlangan", "QIZIL", 500),
                ("aaaaaaaaaaa3", "bloger_b", "1xBet Özbekiston", True, "yangi", "SARIQ", 200),
                ("aaaaaaaaaaa4", "bloger_b", "Imkaan", False, "yangi", "SARIQ", 50)]
        for i, (rid, ch, name, marked, state, level, views) in enumerate(reps):
            self.svc.save({"id": rid, "kirish_turi": "havola", "kanal": ch, "daraja": level, "topilmalar": [],
                           "dalil": {"manba": "kuzatuv", "platforma": "instagram", "havola": f"https://ig/{rid}",
                                     "izoh_matn": "@1xbet_uz bonus" if name == "1XBET" else ""}})
            self.m._save(f"alerts/bbbbbbbbbbb{i}.json", {
                "id": f"bbbbbbbbbbb{i}", "hisobot_id": rid, "holat": state, "kanal": ch, "platforma": "instagram",
                "post_id": str(i), "post_sanasi": f"2026-0{i + 1}-01", "yaratilgan": f"2026-0{i + 1}-01",
                "material": {"havola": f"https://ig/{rid}", "korishlar": views},
                "tasnif": {"turi": "reklama", "reklama_beruvchi": name, "belgi_bor": marked,
                           "reklama_shakli": "homiylik_integratsiya"}})


class TestBuild(Net):
    def test_table_and_edges(self):
        from app import tarmoq

        net = tarmoq.build(self.m)
        top = net["beruvchilar"][0]
        self.assertEqual(top["nomi"], "1xBet")
        self.assertEqual((top["blogerlar"], top["postlar"], top["ochiq_qizil"], top["ochiq_sariq"], top["tasdiqlangan"]),
                         (2, 3, 1, 1, 1))
        self.assertEqual(top["qamrov"], 1700)
        self.assertEqual(top["belgisiz_foiz"], 67)
        self.assertEqual({a["nom"] for a in top["aliaslar"]}, {"1XBET", "IXBET OATANS", "1xBet Özbekiston", "@1xbet_uz"})
        e = {x["manba"]: x for x in net["boglanishlar"] if x["beruvchi"] == top["id"]}
        self.assertEqual((e["instagram/bloger_a"]["postlar"], e["instagram/bloger_a"]["belgisiz"]), (2, 2))
        self.assertEqual(e["instagram/bloger_a"]["holat"], "qizil")
        self.assertEqual(e["instagram/bloger_b"]["holat"], "sariq")
        self.assertEqual(e["instagram/bloger_a"]["munosabat"], "homiylik")
        p = tarmoq.profile(self.m, top["id"])
        self.assertEqual(len(p["postlar_royxati"]), 3)
        self.assertEqual(len(p["haftalar"]), 3)

    def test_merge_and_split_are_audited_and_stick(self):
        from app import tarmoq

        net = tarmoq.build(self.m)
        ids = {r["nomi"]: r["id"] for r in net["beruvchilar"]}
        tarmoq.merge(self.m, ids["Imkaan"], ids["1xBet"], who="Ali")
        names = [r["nomi"] for r in tarmoq.build(self.m)["beruvchilar"]]
        self.assertNotIn("Imkaan", names)
        new = tarmoq.split(self.m, ids["1xBet"], ["Imkaan"], who="Ali")
        again = tarmoq.build(self.m)  # the split alias is not merged back by itself
        self.assertIn(new["id"], {r["id"] for r in again["beruvchilar"]})
        rows = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["amal"] for r in rows], ["beruvchi_birlashtirildi", "beruvchi_ajratildi"])
        self.assertEqual(rows[0]["kim"], "Ali")
        with self.assertRaises(ValueError):
            tarmoq.split(self.m, new["id"], ["imkaan"])  # the only alias: nothing would remain

    def test_brand_account_is_its_own_advertiser(self):
        from app import tarmoq

        self.m.registry = mock.Mock(source_type=lambda pl, ch: "brend" if ch == "brand_x" else "bloger")
        self.m.meta["ig:brand_x"] = {"nomi": "BrandX Official"}
        self.m._save("alerts/cccccccccccc.json", {
            "id": "cccccccccccc", "hisobot_id": "aaaaaaaaaaa1", "holat": "yangi", "kanal": "brand_x",
            "platforma": "instagram", "material": {"havola": "https://ig/brand"}, "tasnif": {"turi": "reklama"}})
        net = tarmoq.build(self.m)
        row = next(r for r in net["beruvchilar"] if r["nomi"] == "BrandX")
        e = next(x for x in net["boglanishlar"] if x["beruvchi"] == row["id"])
        self.assertEqual((e["munosabat"], row["blogerlar"]), ("o'z akkaunti", 0))


class TestHooks(Net):
    def test_flag_off_api_and_profile_unchanged(self):
        from fastapi.testclient import TestClient

        from app.profile import _brands, brands

        item = {"platforma": "instagram", "username": "bloger_a", "nom": "A"}
        with mock.patch.dict(os.environ, {"TARMOQ": ""}):
            self.assertEqual(TestClient(self.app).get("/api/tarmoq").status_code, 404)
            self.assertEqual(_brands(self.m, item), brands(self.m, item))
            self.assertFalse((Path(self.svc.data_dir) / "tarmoq").exists())
        with mock.patch.dict(os.environ, {"TARMOQ": "1"}):
            b = _brands(self.m, item)
            self.assertEqual([(x["brend"], x["postlar"]) for x in b], [("1xBet", 2)])  # two spellings, one brand
            self.assertTrue(b[0]["beruvchi"].startswith("B-"))
            r = TestClient(self.app).get(f"/api/tarmoq/beruvchi/{b[0]['beruvchi']}")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(TestClient(self.app).post("/api/tarmoq/birlashtirish",
                                                       json={"manba": "x", "ichiga": "y"}).status_code, 422)

    def test_native_f_uses_the_network(self):
        from app import tarmoq

        got = tarmoq.recurring_posts(self.m, "instagram", "bloger_a", "IXBET", {"https://ig/aaaaaaaaaaa2"})
        self.assertEqual(got, [{"havola": "https://ig/aaaaaaaaaaa1"}])  # "1XBET" in the other post: the same brand


if __name__ == "__main__":
    unittest.main()


class TestCleanNames(Base):
    """One post = one product = one advertiser; interface names and common words read on screen are not brands."""

    def setUp(self):
        super().setUp()
        self.m = self.monitor(FakeSource(POSTS))

    def report(self, rid, ch, *, tasnif=None, brend=None, segs=(), speech="", caption="", views=None):
        self.svc.save({"id": rid, "kirish_turi": "video", "kanal": ch, "daraja": "YASHIL", "topilmalar": [],
                       "yashirin_reklama": {"brend": brend} if brend else None,
                       "video": {"nutq": {"segmentlar": [{"boshlanish": 0, "tugash": 5, "matn": speech}]},
                                 "reklama_qismlari": [{"reklama_beruvchi": n} for n in segs]},
                       "dalil": {"manba": "kuzatuv", "platforma": "instagram", "havola": f"https://ig/{rid}",
                                 "izoh_matn": caption, "korishlar": views,
                                 "post_tasnifi": {"turi": "noaniq", "reklama_beruvchi": tasnif} if tasnif else None}})

    def test_interface_name_and_one_advertiser_per_post(self):
        from app import tarmoq

        self.report("ddddddddddd1", "n1zamoff", tasnif="HliOS", brend="TECNO", segs=["TECNO (TECNO SPARK 50 Pro)"])
        self.m._save("alerts/eeeeeeeeeee1.json", {
            "id": "eeeeeeeeeee1", "hisobot_id": "ddddddddddd1", "holat": "yangi", "kanal": "n1zamoff",
            "platforma": "instagram", "toifa": "yashirin_reklama_ehtimoli",
            "material": {"havola": "https://ig/ddddddddddd1", "korishlar": 6366},
            "tasnif": {"turi": "yashirin_reklama_ehtimoli", "reklama_beruvchi": "TECNO"}})
        net = tarmoq.build(self.m)
        self.assertEqual([r["nomi"] for r in net["beruvchilar"]], ["TECNO"])  # HliOS (interface) is not one
        self.assertTrue(tarmoq.is_os_name("HiOS") and tarmoq.is_os_name("One UI") and tarmoq.is_os_name("MIUI"))
        self.assertFalse(tarmoq.is_os_name("Androidshop") or tarmoq.is_os_name("Tecno"))
        self.assertEqual(net["jami"]["qamrov"], 6366)

    def test_common_word_from_screen_only(self):
        from app import tarmoq

        self.report("ddddddddddd2", "otabek", brend="NEW UZ", speech="creating new opportunities for business")
        self.report("ddddddddddd3", "otabek", brend="Korzinka")  # a real name read on screen: kept
        self.report("ddddddddddd4", "bloger", brend="NEW", caption="Bugun #new kolleksiya")  # a tag confirms
        self.report("ddddddddddd5", "bloger", tasnif="SALE", brend="Sale")  # the LLM names it: kept
        names = sorted(r["nomi"] for r in tarmoq.build(self.m)["beruvchilar"])
        self.assertEqual(names, ["Korzinka", "NEW", "Sale"])
        self.assertEqual(tarmoq.resolve({"nomlar": [("AB", "ocr")], "matn": "", "nutq": ""}), [])

    def test_two_segments_two_advertisers_reach_once(self):
        from app import tarmoq

        self.report("ddddddddddd6", "bloger", segs=["Uzum Market", "Korzinka"], views=1000)
        net = tarmoq.build(self.m)
        self.assertEqual(sorted(r["nomi"] for r in net["beruvchilar"]), ["Korzinka", "Uzum Market"])
        self.assertEqual([r["qamrov"] for r in net["beruvchilar"]], [1000, 1000])
        self.assertEqual((net["jami"]["postlar"], net["jami"]["qamrov"]), (1, 1000))  # the post once

    def test_not_an_advertiser_and_restore(self):
        from app import tarmoq

        self.report("ddddddddddd7", "bloger", tasnif="Gorilla")
        bid = tarmoq.build(self.m)["beruvchilar"][0]["id"]
        tarmoq.reject(self.m, bid, True, who="Ali")
        net = tarmoq.build(self.m)
        self.assertEqual(net["beruvchilar"], [])
        self.assertEqual([r["id"] for r in net["rad_etilganlar"]], [bid])
        tarmoq.reject(self.m, bid, False, who="Ali")
        self.assertEqual([r["id"] for r in tarmoq.build(self.m)["beruvchilar"]], [bid])
        rows = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["amal"] for r in rows], ["beruvchi_emas", "beruvchi_tiklandi"])


class TestAdvertiserPage(Net):
    """The advertiser page: summary line, risk, post cards (finding or why no case), open a case by hand."""

    def test_profile_fields(self):
        from app import tarmoq

        bid = tarmoq.build(self.m)["beruvchilar"][0]["id"]
        p = tarmoq.profile(self.m, bid)
        self.assertEqual(p["xavf"], "qizil")
        self.assertTrue(p["xulosa"].startswith("2 bloger, 3 post"))
        self.assertIn("1 ta ochiq QIZIL", p["xulosa"])
        self.assertIn("1 ta tasdiqlangan", p["xulosa"])
        self.assertEqual({c["holat"] for c in p["postlar_royxati"]}, {"qizil", "sariq", "tasdiqlangan"})
        self.assertTrue(all(c["ochish"].startswith("/kuzatuv/") and not c["ish_ochish"] for c in p["postlar_royxati"]))
        e = p["boglanishlar"][0]
        self.assertEqual((e["manba_id"], e["belgisiz_foiz"]), ("ig-bloger_a", 100))
        self.assertEqual(p["oz_akkaunt"]["username"], "1xbet_uz")  # a handle-like alias (@1xbet_uz), not monitored
        self.assertFalse(p["oz_akkaunt"]["kuzatuvda"])
        self.assertEqual(len(p["haftalar"]), 3)

    def no_evidence_post(self):
        self.svc.save({"id": "fffffffffff1", "kirish_turi": "havola", "kanal": "bloger_c", "daraja": "YASHIL",
                       "topilmalar": [], "dalil": {
                           "manba": "kuzatuv", "platforma": "instagram", "havola": "https://ig/fffffffffff1",
                           "post_sanasi": "2026-05-01",
                           "post_tasnifi": {"turi": "noaniq", "reklama_beruvchi": "Gorilla", "belgi_bor": False,
                                            "sabab": "Tijoriy manfaat dalili yo'q (promokod, havola...)"}}})

    def test_no_case_reason_and_open_by_hand(self):
        from app import tarmoq

        self.no_evidence_post()
        bid = next(r["id"] for r in tarmoq.build(self.m)["beruvchilar"] if r["nomi"] == "Gorilla")
        p = tarmoq.profile(self.m, bid)
        card = p["postlar_royxati"][0]
        self.assertEqual(card["sabab"], "Belgisiz, lekin tijoriy dalil topilmadi — ish ochilmagan")
        self.assertTrue(card["ish_ochish"])
        self.assertIsNone(p["xavf"])
        self.assertIn("Ochiq ish yo'q: tijoriy dalil yetarli emas", p["xulosa"])
        r = tarmoq.open_case(self.m, "fffffffffff1", who="Ali", reason="homiylik ehtimoli")
        self.assertEqual(r["toifa"], "yashirin_reklama_ehtimoli")  # no QIZIL/SARIQ finding: the payment fact to find
        a = self.m._load(f"alerts/{r['id']}.json", {})
        self.assertEqual((a["qolda_ochildi"]["kim"], a["holat"]), ("Ali", "yangi"))
        rows = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((rows[-1]["amal"], rows[-1]["manba"]), ("ish_qolda_ochildi", f"bildirishnoma/{r['id']}"))
        p = tarmoq.profile(self.m, bid)
        self.assertEqual(p["xavf"], "binafsha")
        self.assertFalse(p["postlar_royxati"][0]["ish_ochish"])
        with self.assertRaises(ValueError):
            tarmoq.open_case(self.m, "fffffffffff1")

    def test_api_open_case_flag(self):
        from fastapi.testclient import TestClient

        self.no_evidence_post()
        c = TestClient(self.app)
        with mock.patch.dict(os.environ, {"TARMOQ": ""}):
            self.assertEqual(c.post("/api/tarmoq/ish-ochish", json={"hisobot": "fffffffffff1"}).status_code, 404)
        with mock.patch.dict(os.environ, {"TARMOQ": "1"}):
            self.assertEqual(c.post("/api/tarmoq/ish-ochish", json={"hisobot": "fffffffffff1"}).status_code, 200)
            self.assertEqual(c.post("/api/tarmoq/ish-ochish", json={"hisobot": "fffffffffff1"}).status_code, 409)
