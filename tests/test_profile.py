"""Source profile (app/profile.py, GET /api/monitoring/sources/{id}/profil): the platform's profile cached for 6 h,
the post grid with each post's state, the brands found in the account's posts, the audit history."""
import json
import tempfile
import unittest
from pathlib import Path


class FakeIg:
    def __init__(self):
        self.calls = 0

    def profile(self, username, media=30):
        self.calls += 1
        posts = [{"platforma": "instagram", "kanal": username, "id": str(i), "sana": f"2026-12-0{i}T10:00:00+0000",
                  "havola": f"https://www.instagram.com/reel/P{i}/", "video_bor": True, "material_turi": "reels",
                  "thumbnail_url": f"https://cdn/x{i}.jpg", "korishlar": 1000 * i} for i in (1, 2, 3)]
        return {"profil": {"username": username, "name": "Bloger Bir", "profile_picture_url": "https://cdn/a.jpg",
                           "followers_count": 120000, "follows_count": 80, "media_count": 345,
                           "biography": "Hayot haqida", "website": "https://bloger.uz"}, "postlar": posts}

    def avatar(self, url):
        return b"\xff\xd8\xff fake jpeg"


class TestProfile(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from app.api import create_app

        self.tmp = tempfile.TemporaryDirectory()
        app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        self.c, self.svc = TestClient(app), app.state.svc
        self.m = self.svc.get_monitor()
        self.ig = FakeIg()
        self.m.platform_sources["instagram"] = self.ig
        self.m.registry.add("instagram", "bloger1", None, "test")

    def tearDown(self):
        self.tmp.cleanup()

    def alert(self, pid, text, toifa=None, brand=None):
        rep = self.svc.analyze_text(text, kirish_turi="havola", kanal="bloger1",
                                    dalil_extra={"manba": "kuzatuv", "platforma": "instagram",
                                                 "havola": f"https://www.instagram.com/reel/P{pid}/"})
        post = {"platforma": "instagram", "kanal": "bloger1", "id": pid, "havola": f"https://www.instagram.com/reel/P{pid}/",
                "_tasnif": {"turi": toifa or "reklama", "reklama_beruvchi": brand, "belgi_bor": False}}
        return self.m._alert(post, rep, [])

    def test_profile_grid_brands_and_cache(self):
        self.alert("1", "1xBet stavkalar: depozitga 500% bonus, kazino, promokod BET500", brand="1xBet")
        self.alert("2", "Ertalabki ritual: krem", toifa="yashirin_reklama_ehtimoli", brand="Modaily")
        r = self.c.get("/api/monitoring/sources/ig-bloger1/profil")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        p = d["profil"]
        self.assertEqual((p["nomi"], p["obunachilar"], p["kuzatadi"], p["postlar"], p["bio"], p["website"]),
                         ("Bloger Bir", 120000, 80, 345, "Hayot haqida", "https://bloger.uz"))
        self.assertEqual(p["avatar"], "/api/monitoring/sources/ig-bloger1/avatar")
        self.assertEqual(self.c.get(p["avatar"]).status_code, 200)
        states = {g["post_id"]: g["holat"] for g in d["postlar"]}
        self.assertEqual(states, {"1": "qizil", "2": "ehtimol", "3": "tekshirilmagan"})
        g1 = next(g for g in d["postlar"] if g["post_id"] == "1")
        self.assertTrue(g1["ochish"].startswith("/kuzatuv/"))
        self.assertEqual((g1["muqova"], g1["korishlar"]), ("https://cdn/x1.jpg", 1000))
        k = d["korsatkichlar"]
        self.assertEqual((k["ochiq_qizil"], k["ehtimol"], k["tekshirilgan_postlar"]), (1, 1, 2))
        self.assertEqual(len(d["ochiq_ishlar"]), 2)
        self.assertEqual(sorted(b["brend"] for b in d["brendlar"]), ["1xBet", "Modaily"])
        self.assertTrue(all(b["postlar"] == 1 for b in d["brendlar"]))  # an alert and its report: one post
        self.assertEqual(next(b for b in d["brendlar"] if b["brend"] == "1xBet")["belgi"]["yoq"], 1)
        # cached for 6 h; ?yangilash=1 asks again
        self.c.get("/api/monitoring/sources/ig-bloger1/profil")
        self.assertEqual(self.ig.calls, 1)
        self.c.get("/api/monitoring/sources/ig-bloger1/profil?yangilash=1")
        self.assertEqual(self.ig.calls, 2)
        self.assertEqual(self.c.get("/api/monitoring/sources/ig-yoq/profil").status_code, 404)

    def test_api_down_keeps_last_data_and_history(self):
        self.c.get("/api/monitoring/sources/ig-bloger1/profil")

        def down(*a, **k):
            raise RuntimeError("limit")

        self.ig.profile = down
        d = self.c.get("/api/monitoring/sources/ig-bloger1/profil?yangilash=1").json()
        self.assertIn("limit", d["xato"])
        self.assertEqual(d["profil"]["obunachilar"], 120000)  # the last good data stays
        good = d["yangilangan"]
        self.assertTrue(good)
        again = self.c.get("/api/monitoring/sources/ig-bloger1/profil?yangilash=1").json()
        self.assertEqual(again["yangilangan"], good)  # a second failure keeps the last good time
        self.c.patch("/api/monitoring/sources/ig-bloger1", json={"turi": "brend"})
        hist = self.c.get("/api/monitoring/sources/ig-bloger1/profil").json()["tarix"]
        self.assertTrue(any(h["amal"] == "ozgartirildi" for h in hist))

    def test_presentation_mode_only_from_env(self):
        import os
        from unittest import mock

        self.assertFalse(self.c.get("/api/health").json()["taqdimot"])  # off by default
        with mock.patch.dict(os.environ, {"TAQDIMOT": "1"}):
            self.assertTrue(self.c.get("/api/health").json()["taqdimot"])

    def test_native_f_reads_the_brands(self):
        from app.native_ad import history_texts

        rep = self.svc.analyze_text("Bugungi kun", kirish_turi="havola", kanal="bloger1",
                                    dalil_extra={"manba": "kuzatuv", "platforma": "instagram", "havola": "https://x/1",
                                                 "post_tasnifi": {"reklama_beruvchi": "Modaily"}})
        hist = history_texts(self.svc.data_dir, "bloger1", set())
        self.assertTrue(any("Modaily" in h["matn"] and h["havola"] == "https://x/1" for h in hist), hist)
        self.assertTrue(rep)


if __name__ == "__main__":
    unittest.main()
