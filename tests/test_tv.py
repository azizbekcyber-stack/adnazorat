"""Live TV monitoring (app/tv.py, docs/18): air-time slots, source rules, one piece -> clip + alert + bot message,
clip deletion, the API routes. No network; ffmpeg makes a 2 s test piece (lavfi), the video analysis is stubbed."""
import datetime as dt
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import tv

FFMPEG = shutil.which("ffmpeg")


def make_piece(path: Path, seconds: int = 2) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"testsrc=size=320x240:rate=25:duration={seconds}", "-f", "lavfi", "-i",
                    f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-c:a", "aac", "-f", "mpegts",
                    str(path)], check=True)


class TestSlots(unittest.TestCase):
    def test_air_slot(self):
        at = lambda h, m=0: tv.air_slot(dt.datetime(2026, 12, 3, h, m))  # noqa: E731
        self.assertEqual(at(6, 59), "tv_tun")
        self.assertEqual(at(7), "tv_kunduz")
        self.assertEqual(at(14), "tv_kunduz")
        self.assertEqual(at(21, 59), "tv_kunduz")
        self.assertEqual(at(22), "tv_kechqurun")
        self.assertEqual(at(23), "tv_tun")

    def test_segment_time(self):
        t = tv.segment_time("20261203_140500.ts")
        self.assertEqual((t.hour, t.minute, t.utcoffset()), (14, 5, dt.timedelta(hours=5)))
        self.assertIsNone(tv.segment_time("../x.ts"))

    def test_time_rules(self):
        from app.rules import get_engine

        eng = get_engine()
        beer = "Реклама. Холодное пиво ДемоПиво! Освежает в жаркий день."
        ids = lambda text, st: {f.rule_id for f in eng.analyze(text, source_type=st).findings}  # noqa: E731
        self.assertIn("R-TV-PIVO", ids(beer, "tv_kunduz"))
        self.assertIn("R-TV-PIVO", ids(beer, "tv_kechqurun"))
        self.assertNotIn("R-TV-PIVO", ids(beer, "tv_tun"))
        energy = "Реклама. Энергетический напиток ДемоПауэр!"
        self.assertIn("R-TV-ENERGETIK", ids(energy, "tv_kunduz"))
        self.assertNotIn("R-TV-ENERGETIK", ids(energy, "tv_kechqurun"))


class TestStale(unittest.TestCase):
    def test_no_pid_file_and_foreign_pid(self):
        d = Path(tempfile.mkdtemp(prefix="tv_pid_"))
        try:
            tv._kill_stale(d)  # nothing to do
            (d / "ffmpeg.pid").write_text(str(__import__("os").getpid()), encoding="ascii")
            tv._kill_stale(d)  # this process is python, not ffmpeg: left alone, pid file removed
            self.assertFalse((d / "ffmpeg.pid").exists())
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestSource(unittest.TestCase):
    def test_local_only_demo_dir(self):
        with self.assertRaises(ValueError):
            tv.resolve_source("C:/Windows/win.ini")
        with self.assertRaises(ValueError):
            tv.resolve_source("data/demo/../../.env")

    def test_stream_url(self):
        args, kind = tv.resolve_source("https://example.org/live/index.m3u8")
        self.assertEqual(kind, "oqim")
        self.assertEqual(args[-2:], ["-i", "https://example.org/live/index.m3u8"])

    def test_demo_file(self):
        demo = tv.DEMO_DIR / "tv_efir_demo.mp4"
        if not demo.exists():
            self.skipTest("demo fayli yo'q")
        args, kind = tv.resolve_source("data/demo/tv_efir_demo.mp4")
        self.assertEqual(kind, "simulyatsiya")
        self.assertIn("-stream_loop", args)


class FakeSvc:
    def __init__(self, root: Path, level: str):
        self.data_dir = root
        self.level = level
        self.calls = []
        self.monitor = mock.Mock()
        self.monitor._alert.return_value = "a1b2c3d4e5f6"
        self.desk = mock.MagicMock()

    def analyze_video(self, data, ext, **kw):
        self.calls.append(kw)
        tops = [{"qoida_id": "R-TV-PIVO", "nomi": "Pivo", "moddalar": [39], "daraja": "QIZIL"}] if self.level == "QIZIL" else []
        return {"id": "abcdef123456", "daraja": self.level, "reklama_ehtimoli": "reklama", "topilmalar": tops}

    def get_monitor(self):
        return self.monitor

    def get_complaints(self):
        return self.desk


@unittest.skipUnless(FFMPEG, "ffmpeg yo'q")
class TestPiece(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tv_test_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_piece(self, level: str, name: str = "20261203_140000.ts"):
        svc = FakeSvc(self.tmp, level)
        mon = tv.TvMonitor(svc, self.tmp / "tv")
        mon.channels["demo"] = {"id": "demo", "nom": "DEMO TV", "manba": "x", "faol": False}
        mon.state["demo"] = {"turi": "simulyatsiya", "xatolar": []}
        seg = mon._seg_dir("demo") / name
        make_piece(seg)
        return svc, mon, seg, mon.process_segment("demo", seg)

    def test_violation_kept_as_clip(self):
        svc, mon, seg, kept = self.run_piece("QIZIL")
        self.assertTrue(kept)
        self.assertEqual(svc.calls[0]["manba_turi"], "tv_kunduz")
        self.assertEqual(svc.calls[0]["llm"], "noaniq")
        clip = mon.clips_list()[0]
        self.assertEqual((clip["daraja"], clip["moddalar"], clip["qoidalar"]), ("QIZIL", [39], ["R-TV-PIVO"]))
        self.assertEqual(clip["efir"]["boshlanish"][:19], "2026-12-03T14:00:00")
        self.assertTrue(mon.clip_path(clip["id"]).exists())
        self.assertFalse(seg.exists())
        post = svc.monitor._alert.call_args[0][0]
        self.assertEqual((post["platforma"], post["kanal"]), ("tv", "demo"))
        svc.desk._message.assert_called_once()
        self.assertIn("DEMO TV", svc.desk._message.call_args[0][2])
        # the inspector deletes the clip: the file goes, the record and the audit line stay
        self.assertTrue(mon.delete_clip(clip["id"], "inspektor"))
        self.assertIsNone(mon.clip_path(clip["id"]))
        self.assertIn("klip_ochirildi", (self.tmp / "tv" / "audit.jsonl").read_text(encoding="utf-8"))
        self.assertFalse(mon.delete_clip(clip["id"]))

    def test_clean_piece_not_kept(self):
        svc, mon, seg, kept = self.run_piece("YASHIL", "20261203_233000.ts")
        self.assertFalse(kept)
        self.assertEqual(svc.calls[0]["manba_turi"], "tv_tun")
        self.assertEqual(mon.clips_list(), [])
        svc.monitor._alert.assert_not_called()


class TestApi(unittest.TestCase):
    def test_routes_and_admin(self):
        from fastapi.testclient import TestClient

        from app.api import create_app

        tmp = Path(tempfile.mkdtemp(prefix="tv_api_"))
        try:
            with mock.patch.dict("os.environ", {"ADMIN_TOKEN": "k" * 20}):
                app = create_app(data_dir=tmp / "api", kesh_dir=tmp / "kesh", model_path="", web_dist=tmp / "web")
                tv.attach(app, resume=False)
                c = TestClient(app)
                self.assertEqual(c.get("/api/tv/channels").json()["kanallar"], [])
                self.assertEqual(c.post("/api/tv/channels", json={"nom": "Xyz", "manba": "C:/x.mp4"}).status_code, 401)
                r = c.post("/api/tv/channels", json={"nom": "Demo", "manba": "C:/Windows/win.ini"},
                           headers={"X-Admin-Token": "k" * 20})
                self.assertEqual(r.status_code, 422)
                self.assertEqual(c.get("/api/tv/clips/zzz").status_code, 404)
                self.assertEqual(c.delete("/api/tv/clips/abcdef123456").status_code, 401)
                self.assertEqual(c.post("/api/tv/channels/yoq/start").status_code, 401)
                self.assertEqual(c.post("/api/tv/channels/yoq/start", headers={"X-Admin-Token": "k" * 20}).status_code, 404)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
