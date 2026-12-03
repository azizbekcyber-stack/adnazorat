"""A browser screen recording (MediaRecorder WebM) has no duration in its header: the server rewraps it with FFmpeg
(-c copy), measures the duration, analyses the fixed file, and the evidence package holds that file with its hash
(the original recording's hash is kept in the manifest)."""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_video_ads import FFMPEG, HAS_FFMPEG


def live_webm(path: Path, seconds: float = 4.0, audio: bool = False) -> bytes:
    """Like MediaRecorder: written to a pipe, so the muxer cannot go back and write the duration."""
    cmd = [FFMPEG, "-v", "error", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=320x240:rate=25"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=duration={seconds}", "-c:a", "libopus"]
    cmd += ["-c:v", "libvpx", "-b:v", "500k", "-f", "webm", "pipe:1"]
    data = subprocess.run(cmd, check=True, capture_output=True, timeout=120).stdout
    path.write_bytes(data)
    return data


def probe_duration(path: Path) -> str:
    ffprobe = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
    return subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                          capture_output=True, text=True).stdout.strip()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg yo'q")
class TestWebm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = Path(self.tmp.name) / "ekran_yozuvi.webm"
        self.raw = live_webm(self.src)

    def tearDown(self):
        self.tmp.cleanup()

    def test_rewrap_writes_the_duration(self):
        from app.video_ads import remux_webm

        self.assertIn(probe_duration(self.src), ("", "N/A"))  # no duration, as from the browser
        fixed, changed = remux_webm(self.raw)
        self.assertTrue(changed)
        out = Path(self.tmp.name) / "fixed.webm"
        out.write_bytes(fixed)
        self.assertAlmostEqual(float(probe_duration(out)), 4.0, delta=0.2)
        self.assertEqual(remux_webm(b"not a video"), (b"not a video", False))  # FFmpeg fails: the original

    def test_api_accepts_it_and_the_evidence_holds_the_fixed_file(self):
        from fastapi.testclient import TestClient

        from app import evidence
        from app.api import create_app

        app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        c, svc = TestClient(app), app.state.svc
        r = c.post("/api/analyze/video?fayl_nomi=ekran_yozuvi.webm&havola=https%3A%2F%2Fwww.instagram.com%2Freel%2FX%2F",
                   content=self.raw, headers={"Content-Type": "video/webm"})
        self.assertEqual(r.status_code, 200, r.text)
        rep = r.json()
        self.assertAlmostEqual(rep["video"]["davomiylik_s"], 4.0, delta=0.2)
        d = rep["dalil"]
        self.assertEqual(d["qayta_oralgan"]["asl_sha256"], hashlib.sha256(self.raw).hexdigest())
        stored = svc.data_dir / "uploads" / d["fayl"]
        self.assertEqual(hashlib.sha256(stored.read_bytes()).hexdigest(), d["sha256"])  # the fixed file's hash
        self.assertNotEqual(d["sha256"], d["qayta_oralgan"]["asl_sha256"])
        self.assertAlmostEqual(float(probe_duration(stored)), 4.0, delta=0.2)
        # the evidence package (an alert made from this report) holds the fixed file and says it was rewrapped
        rep["topilmalar"] = [{"qoida_id": "R-IDENT", "nomi": "x", "daraja": "SARIQ", "moddalar": [18],
                              "oraliq_s": [1.0, 2.0], "parchalar": []}]
        alert = {"id": "abcdef012345", "platforma": "instagram", "kanal": "b", "post_id": "1", "material": {}}
        m = evidence.build(svc, alert, rep, svc.data_dir / "dalil")
        self.assertEqual(m["asl_video"]["sha256"], d["sha256"])
        self.assertEqual(m["asl_video"]["qayta_oralgan"]["asl_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(evidence.verify(svc.data_dir / "dalil", "abcdef012345"), [])


if __name__ == "__main__":
    unittest.main()
