"""Throughput: in one video the speech (ASR) and the screen text (OCR) are read at the same time; the ASR model runs
one inference at a time (ASR_RUN_LOCK) while several videos share a pool (VIDEO_WORKERS); stage times are kept."""
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.test_video_ads import HAS_FFMPEG, TRANSCRIPT, lavfi_video


class SlowOcr:
    def __init__(self, delay):
        self.delay = delay

    def __call__(self, path):
        time.sleep(self.delay)
        return SimpleNamespace(lines=[], width=0, height=0)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg yo'q")
class TestParallel(unittest.TestCase):
    def test_asr_and_ocr_overlap(self):
        from app.rules import get_engine
        from app.video_ads import VideoAdsPipeline

        def slow_asr(wav, til=None):
            time.sleep(0.8)
            return json.loads(json.dumps(TRANSCRIPT))

        with tempfile.TemporaryDirectory() as d:
            v = lavfi_video(Path(d) / "v.mp4", 6)
            pipe = VideoAdsPipeline(engine=get_engine(), model=None, resolver=None, ocr=SlowOcr(0.2), llm_mode="none",
                                    asr=slow_asr)
            r = pipe.run(v, "f" * 64, Path(d) / "kesh", Path(d) / "kadrlar", analyze_kw={"force": True})
        st = r["video"]["bosqichlar_ms"]
        self.assertGreaterEqual(st["nutq_ms"], 750)
        self.assertGreaterEqual(st["ocr_ms"], 150)
        # both together take about the longer one, not their sum
        self.assertLess(st["nutq_ocr_parallel_ms"], st["nutq_ms"] + st["ocr_ms"] - 120)

    def test_asr_runs_one_at_a_time(self):
        import numpy as np

        from app import video_ads

        active, peak = [0], [0]

        def fake(audio, cfg, til):
            active[0] += 1
            peak[0] = max(peak[0], active[0])
            time.sleep(0.2)
            active[0] -= 1
            return {"segmentlar": [], "asr_ms": 200.0}

        with mock.patch.object(video_ads, "_read_wav", return_value=np.zeros(32000, dtype=np.float32)), \
                mock.patch.object(video_ads, "_transcribe_locked", side_effect=fake):
            ts = [threading.Thread(target=video_ads.transcribe, args=(Path("x.wav"),)) for _ in range(3)]
            [t.start() for t in ts]
            [t.join() for t in ts]
        self.assertEqual(peak[0], 1)


class TestPool(unittest.TestCase):
    def test_video_workers_from_env(self):
        from app.api import create_app

        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"VIDEO_WORKERS": "3"}):
            svc = create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none").state.svc
        self.assertEqual(svc.video_workers, 3)
        got = [svc.video_lock.acquire(blocking=False) for _ in range(4)]
        self.assertEqual(got, [True, True, True, False])  # three videos at once, the fourth waits


if __name__ == "__main__":
    unittest.main()
