"""Evidence archive (app/evidence.py): the clip is the violation range +-3 s, every file's SHA-256 matches the
manifest, a changed file is detected (409 on download), the original is kept up to the size limit, the ZIP is
logged; a deleted post is marked on the alert and in the audit log."""
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tests.test_video_ads import HAS_FFMPEG, lavfi_video


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg yo'q")
class TestEvidence(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from app.api import create_app

        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name) / "api"
        app = create_app(data_dir=d, model_path="", llm_mode="none")
        self.c, self.svc = TestClient(app), app.state.svc
        self.m = self.svc.get_monitor()
        src = Path(self.tmp.name) / "v.mp4"
        lavfi_video(src, 10)
        data = src.read_bytes()
        self.sha = hashlib.sha256(data).hexdigest()
        (d / "uploads").mkdir(parents=True, exist_ok=True)
        (d / "uploads" / f"{self.sha}.mp4").write_bytes(data)
        fdir = d / "uploads" / f"{self.sha}_kadrlar"
        fdir.mkdir()
        from PIL import Image

        kadrlar = []
        for i, t in enumerate((0.0, 2.0, 4.5, 5.5, 8.0)):
            Image.new("RGB", (32, 32), (i * 40, 0, 0)).save(fdir / f"{i}.jpg")
            kadrlar.append({"indeks": i, "vaqt_s": t})
        self.rep = {
            "id": "c0ffee000001", "kirish_turi": "video", "daraja": "SARIQ", "matn": "x", "yaratilgan": "2026-12-03T10:00:00",
            "dalil": {"sha256": self.sha, "fayl": f"{self.sha}.mp4", "havola": "https://www.instagram.com/reel/ABC/",
                      "olingan_vaqt": "2026-12-03T10:00:00.000+00:00", "izoh_matn": "Promokod SPORT500", "manba": "kuzatuv",
                      "platforma": "instagram"},
            "topilmalar": [{"qoida_id": "R-IDENT", "nomi": "Yashirin reklama", "daraja": "SARIQ", "moddalar": [18],
                            "oraliq_s": [4.0, 6.0], "vaqt_s": 4.0, "kadrlar": [{"indeks": 2, "vaqt_s": 4.5}],
                            "parchalar": []}],
            "video": {"davomiylik_s": 10.0, "kadrlar": kadrlar,
                      "nutq": {"segmentlar": [{"boshlanish": 0.0, "tugash": 3.0, "matn": "salom"},
                                              {"boshlanish": 3.5, "tugash": 6.5, "matn": "promokod SPORT500 bilan"},
                                              {"boshlanish": 9.5, "tugash": 10.0, "matn": "xayr"}]}},
        }
        self.svc.save(self.rep)

    def tearDown(self):
        self.tmp.cleanup()

    def alert(self):
        post = {"platforma": "instagram", "kanal": "bloger", "id": "17", "havola": "https://www.instagram.com/reel/ABC/",
                "sana": "2026-12-03T09:00:00+0000"}
        return self.m._alert(post, self.rep, [])

    def test_clip_range_hashes_and_manifest(self):
        from app import evidence

        self.assertEqual(evidence.violation_range(self.rep), (4.0, 6.0))
        aid = self.alert()
        a = json.loads((self.m.dir / "alerts" / f"{aid}.json").read_text())
        note = a["dalil_paketi"]
        self.assertEqual((note["oraliq_s"], note["klip_oraliq_s"]), ([4.0, 6.0], [1.0, 9.0]))
        root = self.m.evidence_dir / aid
        self.assertAlmostEqual(duration(root / "klip.mp4"), 8.0, delta=0.3)  # [4, 6] +- 3 s
        m = json.loads((root / "manifest.json").read_text())
        for f in m["fayllar"]:
            self.assertEqual(evidence.sha256_file(root / f["nom"]), f["sha256"], f["nom"])
        self.assertEqual(m["asl_video"]["sha256"], self.sha)  # the original, byte for byte
        self.assertTrue(m["asl_video"]["saqlandi"])
        self.assertEqual((m["asl_havola"], m["olingan_vaqt_utc"]),
                         ("https://www.instagram.com/reel/ABC/", "2026-12-03T10:00:00.000+00:00"))
        names = {f["nom"] for f in m["fayllar"]}
        self.assertTrue({"klip.mp4", "asl_video.mp4", "transkript.txt", "caption.txt"} <= names)
        self.assertEqual(sorted(n for n in names if n.startswith("kadrlar/")),
                         ["kadrlar/0002.00s.jpg", "kadrlar/0004.50s.jpg", "kadrlar/0005.50s.jpg",
                          "kadrlar/0008.00s.jpg"])  # frames inside [1, 9] only
        tr = (root / "transkript.txt").read_text()
        self.assertIn("promokod SPORT500", tr)
        self.assertIn("salom", tr)  # 0-3 s overlaps the clip start (1 s)
        self.assertNotIn("xayr", tr)  # 9.5 s is outside
        self.assertEqual(note["manifest_sha256"], evidence.sha256_file(root / "manifest.json"))
        self.assertEqual(evidence.verify(self.m.evidence_dir, aid), [])
        audit = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text().splitlines()]
        self.assertTrue(any(x["amal"] == "dalil_paketi_yaratildi" and x["manba"] == f"bildirishnoma/{aid}" for x in audit))

    def test_zip_download_tamper_and_card(self):
        aid = self.alert()
        r = self.c.get(f"/api/monitoring/alerts/{aid}/dalil.zip", headers={"X-Admin-Ism": "Inspektor"})
        self.assertEqual(r.status_code, 200)
        z = zipfile.ZipFile(io.BytesIO(r.content))
        self.assertIn(f"dalil_{aid}/manifest.json", z.namelist())
        self.assertIn(f"dalil_{aid}/klip.mp4", z.namelist())
        card = self.c.get(f"/api/monitoring/alerts/{aid}").json()["dalil_paketi"]
        self.assertEqual(card["oraliq_s"], [4.0, 6.0])
        self.assertTrue(any(f["nom"] == "klip.mp4" and len(f["sha256"]) == 64 for f in card["fayllar"]))
        with open(self.m.evidence_dir / aid / "klip.mp4", "ab") as f:  # someone changed the clip
            f.write(b"0")
        r = self.c.get(f"/api/monitoring/alerts/{aid}/dalil.zip")
        self.assertEqual(r.status_code, 409)
        self.assertIn("klip.mp4: SHA-256 mos emas", r.json()["detail"])
        audit = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text().splitlines()]
        self.assertEqual(sum(x["amal"] == "dalil_paketi_yuklab_olindi" for x in audit), 1)

    def test_likely_hidden_ad_uses_its_signal_times(self):
        from app import evidence

        rep = {**self.rep, "topilmalar": [], "daraja": "YASHIL", "yashirin_reklama": {"xulosa": "yashirin_reklama_ehtimoli",
               "belgilar": [{"kod": "a", "bor": True, "dalil": [{"vaqt_s": 2.5}, {"vaqt_s": 4.0}]},
                            {"kod": "c", "bor": True, "dalil": [{"vaqt_s": None}]},
                            {"kod": "e", "bor": False, "dalil": [{"vaqt_s": 9.0}]}]}}
        self.assertEqual(evidence.violation_range(rep), (2.5, 9.0))  # 2.5 .. 4 + 5 s; e is not verified

    def test_original_over_the_limit_is_hashed_not_copied(self):
        with mock.patch.dict(os.environ, {"DALIL_ASL_MAX_MB": "0.001"}):
            aid = self.alert()
        m = json.loads((self.m.evidence_dir / aid / "manifest.json").read_text())
        self.assertEqual((m["asl_video"]["saqlandi"], m["asl_video"]["sha256"]), (False, self.sha))
        self.assertFalse(any(f["nom"].startswith("asl_video") for f in m["fayllar"]))

    def test_screen_recording_attached_to_a_manual_video_alert(self):
        """"Video qo'lda yuklansin": the API gave only the caption; the inspector recorded the reel from the screen
        (with its link) -> the report becomes v2 of the alert and the evidence package is built from it."""
        text = self.svc.analyze_text("Promokod SPORT500 bilan 50% chegirma", kirish_turi="havola", kanal="bloger",
                                     dalil_extra={"manba": "kuzatuv", "platforma": "instagram"})
        post = {"platforma": "instagram", "kanal": "bloger", "id": "21", "havola": "https://www.instagram.com/reel/ABC/",
                "video_qolda": True}
        aid = self.m._alert(post, text, [])
        self.assertIsNone(self.c.get(f"/api/monitoring/alerts/{aid}").json()["dalil_paketi"])  # no video yet
        self.assertEqual(self.c.post(f"/api/monitoring/alerts/{aid}/video", json={"hisobot_id": text["id"]}).status_code, 422)
        r = self.c.post(f"/api/monitoring/alerts/{aid}/video", json={"hisobot_id": self.rep["id"]},
                        headers={"X-Admin-Ism": "Inspektor"})
        self.assertEqual(r.status_code, 200, r.text)
        a = r.json()
        self.assertEqual([v["versiya"] for v in a["hisobot_tarixi"]], [1, 2])
        self.assertEqual(a["hisobot"]["id"], self.rep["id"])
        self.assertFalse(a["video_qolda"])
        self.assertEqual(a["dalil_paketi"]["oraliq_s"], [4.0, 6.0])
        m = json.loads((self.m.evidence_dir / aid / "manifest.json").read_text())
        self.assertEqual(m["asl_havola"], "https://www.instagram.com/reel/ABC/")  # the link the inspector gave
        audit = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text().splitlines()]
        self.assertTrue(any(x["amal"] == "qolda_video_biriktirildi" and x["kim"] == "Inspektor" for x in audit))
        self.assertEqual(self.c.post(f"/api/monitoring/alerts/{aid}/video", json={"hisobot_id": self.rep["id"]}).status_code,
                         422)  # not twice

    def test_deleted_post_is_marked_and_logged(self):
        aid = self.alert()
        with mock.patch.object(self.m, "original_exists", return_value=False):
            rows = self.m.check_originals()
        self.assertEqual(rows, [{"id": aid, "kanal": "bloger", "post_id": "17", "holat": "ochirilgan"}])
        a = self.c.get(f"/api/monitoring/alerts/{aid}").json()
        self.assertEqual(a["asl_post"]["holat"], "ochirilgan")
        self.assertEqual(self.c.get(f"/api/monitoring/alerts/{aid}/dalil.zip").status_code, 200)  # evidence stays
        audit = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text().splitlines()]
        self.assertTrue(any(x["amal"] == "asl_post_ochirilgan" for x in audit))
        with mock.patch.object(self.m, "original_exists", return_value=True) as again:
            self.m.check_originals()
            again.assert_not_called()  # a deleted post is not checked again


class TestOriginalChecks(unittest.TestCase):
    def test_telegram_post_exists(self):
        from app import telegram

        page = [{"id": 10, "albom": []}, {"id": 12, "albom": [[13, "u"]]}]
        with mock.patch.object(telegram, "fetch", return_value="<html>"), \
                mock.patch.object(telegram, "parse_page", return_value=page):
            self.assertTrue(telegram.post_exists("kanal", 12))
            self.assertTrue(telegram.post_exists("kanal", 13))  # an album photo
            self.assertFalse(telegram.post_exists("kanal", 11))  # deleted
        with mock.patch.object(telegram, "fetch", return_value=None):
            self.assertIsNone(telegram.post_exists("kanal", 12))  # the page did not load: unknown

    def test_instagram_pages_until_older_posts(self):
        from types import SimpleNamespace

        from app.monitoring import Monitor

        pages = {None: ([{"id": "3", "sana": "2026-12-03T10:00:00"}, {"id": "2", "sana": "2026-12-02T10:00:00"}], "c1"),
                 "c1": ([{"id": "1", "sana": "2026-11-30T10:00:00"}], None)}
        src = SimpleNamespace(fetch_page=lambda u, after, n: pages[after])
        m = SimpleNamespace(platform_sources={"instagram": src}, _error=lambda t: None)
        a = {"platforma": "instagram", "kanal": "b", "post_sanasi": "2026-12-01T09:00:00+0000"}
        self.assertTrue(Monitor.original_exists(m, {**a, "post_id": "2"}))
        self.assertFalse(Monitor.original_exists(m, {**a, "post_id": "9"}))  # older posts reached: deleted


if __name__ == "__main__":
    unittest.main()


class TestQuoteIntervals(unittest.TestCase):
    """Time ranges follow the quotes: two quotes far apart are two intervals, not one "0:00-4:00"."""

    def test_merge(self):
        from app.video_ads import merge_intervals

        self.assertEqual(merge_intervals([(195, 200), (0, 5), (201, 210), (225, 240)]),
                         [[0.0, 5.0], [195.0, 210.0], [225.0, 240.0]])

    def test_violation_intervals(self):
        from app.evidence import violation_intervals

        rep = {"topilmalar": [
            {"daraja": "SARIQ", "oraliq_s": [0, 136.6], "oraliqlar_s": [[0, 4.5], [130.2, 136.6]]},
            {"daraja": "SARIQ", "oraliq_s": [195, 240], "oraliqlar_s": [[195, 201], [225, 240]]},
            {"daraja": "SARIQ", "oraliq_s": [60, 70]},  # an older report: its envelope
            {"daraja": "YASHIL", "oraliqlar_s": [[100, 110]]}]}
        self.assertEqual(violation_intervals(rep),
                         [[0.0, 4.5], [60.0, 70.0], [130.2, 136.6], [195.0, 201.0], [225.0, 240.0]])


class TestOriginalsOneRequestPerAccount(unittest.TestCase):
    def test_alerts_of_one_account_share_the_page(self):
        from types import SimpleNamespace

        from app.monitoring import Monitor

        calls = []
        page = [{"id": str(i), "sana": f"2026-12-0{i}T10:00:00"} for i in range(9, 0, -1)]

        def fetch_page(u, after, n):
            calls.append((u, after))
            return page, None

        m = SimpleNamespace(platform_sources={"instagram": SimpleNamespace(fetch_page=fetch_page)}, _error=lambda t: None)
        cache: dict = {}
        for pid in ("2", "5", "8"):
            a = {"platforma": "instagram", "kanal": "b", "post_id": pid, "post_sanasi": "2026-12-01T00:00:00+0000"}
            self.assertTrue(Monitor.original_exists(m, a, cache))
        self.assertEqual(calls, [("b", None)])  # three alerts, one request
