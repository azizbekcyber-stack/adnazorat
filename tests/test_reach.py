"""Reach (qamrov) orders the queue (QIZIL -> SARIQ, each by views; followers when there are no views) and never
changes the level; Instagram reels give view_count / like_count / comments_count; the originals check refreshes it."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class TestReach(unittest.TestCase):
    def setUp(self):
        from app.api import create_app

        self.tmp = tempfile.TemporaryDirectory()
        self.svc = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none").state.svc
        self.m = self.svc.get_monitor()

    def tearDown(self):
        self.tmp.cleanup()

    def alert(self, text, views, kanal="b1", pid="1"):
        rep = self.svc.analyze_text(text, kirish_turi="havola", kanal=kanal,
                                    dalil_extra={"manba": "kuzatuv", "platforma": "instagram"})
        post = {"platforma": "instagram", "kanal": kanal, "id": pid, "havola": "https://x", "korishlar": views,
                "layklar": 10, "izohlar": 2}
        return self.m._alert(post, rep, []), rep["daraja"]

    def test_ig_fields(self):
        from app.monitoring import IG_FIELDS, _ig_post

        self.assertTrue({"view_count", "like_count", "comments_count"} <= set(IG_FIELDS.split(",")))
        p = _ig_post("b", {"id": "9", "media_type": "VIDEO", "media_product_type": "REELS", "view_count": 930520,
                           "like_count": 30044, "comments_count": 872})
        self.assertEqual((p["korishlar"], p["layklar"], p["izohlar"]), (930520, 30044, 872))

    def test_queue_order_level_then_reach(self):
        red = "1xBet stavkalar: depozitga 500% bonus, kazino o'yinlari, promokod BET500"
        yellow = "Faqat bugun eng zo'r narxlar! Chegirma 50%"
        low_red, l1 = self.alert(red, 1_000, pid="1")
        high_red, l2 = self.alert(red, 900_000, pid="2")
        high_yellow, l3 = self.alert(yellow, 5_000_000, pid="3")
        self.assertEqual((l1, l2, l3), ("QIZIL", "QIZIL", "SARIQ"))
        rows = self.m.alerts()["bildirishnomalar"]
        self.assertEqual([r["id"] for r in rows], [high_red, low_red, high_yellow])  # reach never beats the level
        r = next(x for x in rows if x["id"] == high_red)
        self.assertEqual((r["qamrov"]["son"], r["qamrov"]["turi"], r["qamrov"]["layklar"]), (900_000, "korishlar", 10))
        self.assertEqual(r["daraja"], "QIZIL")

    def test_followers_when_no_views_and_refresh(self):
        aid, _ = self.alert("Faqat bugun chegirma 50%", None)
        with mock.patch.object(self.m, "source_row", return_value={"auditoriya": 2_400_000, "platforma": "instagram"}):
            q = self.m.alerts()["bildirishnomalar"][0]["qamrov"]
        self.assertEqual((q["son"], q["turi"]), (2_400_000, "obunachilar"))

        def found(a, pages=None):
            a["_qamrov"] = {"korishlar": 12_345, "layklar": 600, "izohlar": 7}
            return True

        with mock.patch.object(self.m, "original_exists", side_effect=found):
            self.m.check_originals()
        a = json.loads((self.m.dir / "alerts" / f"{aid}.json").read_text())
        self.assertEqual((a["material"]["korishlar"], a["material"]["layklar"]), (12_345, 600))
        self.assertEqual(a["asl_post"]["holat"], "bor")


if __name__ == "__main__":
    unittest.main()
