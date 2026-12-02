"""Minimal video (app/video.py, POST /api/analyze/video) on a synthetic mp4: frames every ~2 s or on a scene
change, OCR, merged lines, rules, the frame time and boxes of every finding."""
import io
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# the same fonts as scripts/make_banners.py (Windows, Linux, macOS)
FONT_BOLD = next((f for f in ("C:/Windows/Fonts/segoeuib.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                              "/System/Library/Fonts/Supplemental/Arial Bold.ttf") if Path(f).exists()),
                 "C:/Windows/Fonts/segoeuib.ttf")


def make_video(path: Path) -> Path:
    import importlib.util

    spec = importlib.util.spec_from_file_location("make_banners", ROOT / "scripts" / "make_banners.py")
    mb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mb)
    return mb.make_video(path)


@unittest.skipUnless(Path(FONT_BOLD).exists(), "shrift yo'q")
class TestVideo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.video = make_video(Path(cls.tmp.name) / "reklama.mp4")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_frames(self):
        from app.video import read_frames

        frames, info = read_frames(self.video)
        self.assertEqual(info["davomiylik_s"], 6.0)
        times = [f.t for f in frames]
        self.assertEqual(times[:2], [0.0, 2.0])
        self.assertIn(3.0, times)  # scene change between the 2 s steps
        self.assertTrue(next(f for f in frames if f.t == 3.0).scene)

    def test_too_long_is_refused(self):
        from app.video import VideoError, read_frames

        with self.assertRaises(VideoError):
            read_frames(self.video, max_seconds=2.0)

    def test_analysis_and_frame_times(self):
        from app.video import analyze_video

        d = analyze_video(self.video).to_dict()
        self.assertEqual(d["daraja"], "QIZIL")
        found = {f["qoida_id"]: f for f in d["topilmalar"]}
        self.assertTrue(all(k["vaqt_s"] < 3.0 for k in found["R-TAMAKI"]["kadrlar"]))
        self.assertTrue(all(k["vaqt_s"] >= 3.0 for k in found["R-SOXTA-CHEGIRMA"]["kadrlar"]))
        self.assertTrue(found["R-TAMAKI"]["kadrlar"][0]["joylar"])
        # the same on-screen line in several frames is merged
        vape = [s for s in d["video"]["satrlar"] if "Elf Bar" in s["matn"]]
        self.assertEqual(len(vape), 1)
        self.assertGreaterEqual(len(vape[0]["kadrlar"]), 2)
        self.assertIsNone(d["video"]["nutq"])

    def test_api(self):
        from fastapi.testclient import TestClient
        from PIL import Image

        from app.api import create_app

        c = TestClient(create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none"))
        r = c.post("/api/analyze/video", content=self.video.read_bytes(), headers={"Content-Type": "video/mp4"})
        self.assertEqual(r.status_code, 200)
        rep = r.json()
        self.assertEqual(rep["kirish_turi"], "video")
        self.assertEqual(rep["video"]["olingan_kadrlar"], len(rep["video"]["kadrlar"]))
        k = rep["topilmalar"][0]["kadrlar"][0]
        img = c.get(f"/api/reports/{rep['id']}/kadr/{k['indeks']}?belgilangan=1")
        self.assertEqual(img.headers["content-type"], "image/png")
        self.assertEqual(Image.open(io.BytesIO(img.content)).size, (640, 360))
        self.assertIn("Kadr", c.get(f"/api/reports/{rep['id']}/html").text)
        self.assertEqual(c.post("/api/analyze/video", content=b"xx", headers={"Content-Type": "video/mp4"}).status_code,
                         422)
        self.assertEqual(c.post("/api/analyze/video", content=b"xx",
                                headers={"Content-Type": "video/x-msvideo"}).status_code, 415)
        self.assertEqual(c.get(f"/api/reports/{rep['id']}/kadr/99").status_code, 404)


if __name__ == "__main__":
    unittest.main()
