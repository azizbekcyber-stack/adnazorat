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
        self.assertEqual(len(p["vaqt_chizigi"]), 3)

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
