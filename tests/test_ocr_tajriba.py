"""scripts/ocr_tajriba.py helpers: the OCR upgrade test must refuse the C/B test sets (docs/11)."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    if "ocr_tajriba" in sys.modules:
        return sys.modules["ocr_tajriba"]
    spec = importlib.util.spec_from_file_location("ocr_tajriba", ROOT / "scripts" / "ocr_tajriba.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ocr_tajriba"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestOcrTajriba(unittest.TestCase):
    def test_refuses_test_sets(self):
        t = _load()
        self.assertTrue(t.refuse_test_sets(ROOT / "data" / "golden" / "skrinshotlar", []))
        self.assertTrue(t.refuse_test_sets(ROOT / "data" / "raw" / "bannerlar" / "asl", []))
        self.assertTrue(t.refuse_test_sets(Path("boshqa"), [Path("B005.jpg")]))
        # internet PNG banners are test candidates (docs/11)
        self.assertTrue(t.refuse_test_sets(ROOT / "data" / "raw" / "bannerlar" / "internet", []))
        self.assertTrue(t.refuse_test_sets(ROOT / "data" / "raw" / "bannerlar" / "kech",
                                           [Path("IMG_0001.jpg"),
                                            Path("image_2025-01-01_00-00-00.png")]))
        self.assertIsNone(t.refuse_test_sets(ROOT / "data" / "raw" / "bannerlar" / "dev" / "fotolar",
                                             [Path("IMG_1.jpg")]))

    def test_quality(self):
        t = _load()
        q = t.quality("Kredit 0%* 5 daqiqada", "kredit 0%* 5 daqiqada")
        self.assertEqual((q["cer"], q["soz_recall"]), (0.0, 1.0))
        self.assertLess(t.quality("Dori vositasi emas", "Dori vositasi")["soz_recall"], 1.0)

    def test_configs_cover_the_plan(self):
        t = _load()
        for name in ("hozirgi", "det_v5_server", "det_v6_small", "det_v6_medium", "rec_v6_small",
                     "rec_v6_medium", "tiling_1280"):
            self.assertIn(name, t.CONFIGS)


if __name__ == "__main__":
    unittest.main()
