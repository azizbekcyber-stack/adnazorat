"""scripts/eval.py on a small synthetic golden CSV (not the real test set)."""
import csv
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_eval():
    import sys

    if "eval_script" in sys.modules:
        return sys.modules["eval_script"]
    spec = importlib.util.spec_from_file_location("eval_script", ROOT / "scripts" / "eval.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["eval_script"] = mod  # dataclasses need the module registered
    spec.loader.exec_module(mod)
    return mod


COLS = ["id", "yigan", "sana", "manba_turi", "havola", "skrinshot_fayl", "matn", "til", "kategoriya",
        "sotuvchining_oz_sahifasi", "kutilgan_daraja", "qoida_idlar", "moddalar", "izoh"]
ROWS = [
    ("T001", "iPhone 15 Pro atigi 899$! Faqat bugun -50%. Toshkentdagi eng arzon narx!", "uz_latn", "boshqa",
     "QIZIL", "R-VALYUTA R-SUPERLATIV R-SOXTA-CHEGIRMA", "16 5"),
    ("T002", "Bu kapsulalar qandli diabetni 2 haftada davolaydi! 100% tabiiy.", "uz_latn", "bfq",
     "QIZIL", "R-BFQ-DAVO R-BFQ-OGOH", "35"),
    ("T003", "Yangi kolleksiya keldi! Ko'ylaklar 250 000 so'mdan.", "uz_latn", "boshqa", "YASHIL", "", ""),
    ("T004", "Toshkentdagi eng mazali osh!", "uz_latn", "boshqa", "SARIQ", "R-SUPERLATIV", "5 16"),
    ("T005", "", "", "", "", "", ""),  # unlabelled row is skipped
]


class TestEval(unittest.TestCase):
    def test_eval_end_to_end(self):
        ev = _load_eval()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "golden.csv"
            with p.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(COLS)
                for id_, text, til, kat, lvl, rules, arts in ROWS:
                    w.writerow([id_, "test", "", "", "", "", text, til, kat, "yoq", lvl, rules, arts, ""])
            items = ev.load_items(p, None)
            self.assertEqual(len(items), 4)
            preds = ev.run_rules(items, use_ocr=False)
            rep = ev.score(items, preds, "qoidalar")
            m = rep.metrics
            self.assertEqual(m["daraja_aniqligi"], 1.0)
            self.assertEqual(m["qoidalar"]["recall"], 1.0)
            self.assertEqual(m["belgilandi"]["f1"], 1.0)
            self.assertEqual(m["asossiz_ayblov"]["soni"], 0)
            self.assertEqual(m["asossiz_ayblov"]["qizil_hukmlar"], 2)
            out = Path(d) / "r.json"
            rc = ev.main(["--golden", str(p), "--out", str(out), "--details", str(Path(d) / "det.csv")])
            self.assertEqual(rc, 0)
            self.assertTrue(out.exists())

    def test_prf(self):
        ev = _load_eval()
        self.assertEqual(ev.prf(2, 1, 1)["f1"], 0.667)
        self.assertEqual(ev.prf(0, 0, 0)["f1"], 0.0)


if __name__ == "__main__":
    unittest.main()


class TestEvalHelpers(unittest.TestCase):
    def test_ocr_quality(self):
        ev = _load_eval()
        q = ev.ocr_quality("Aksiya 30.11.2026 gacha", "Aksiya 30.11.2026 gacha")
        self.assertEqual(q, {"cer": 0.0, "soz_recall": 1.0})
        q = ev.ocr_quality("Og‘riqdan kuchliroq", "og'riqdan kuchIiroq")  # apostrophe unified, one OCR error
        self.assertLess(q["cer"], 0.1)
        self.assertEqual(q["soz_recall"], 0.5)

    def test_exclude_and_channel(self):
        ev = _load_eval()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "g.csv"
            with p.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(COLS)
                w.writerow(["B009", "jamoa", "2026-12-01", "banner", "", "", "Aksiya 30.11.2026 gacha", "uz_latn",
                            "aksiya_konkurs", "yoq", "SARIQ", "R-AKSIYA-MUDDAT", "5 16", ""])
                w.writerow(["C005", "claude", "2026-11-28", "tg_uchinchi_tomon", "https://t.me/Uybor/492811", "",
                            "Kvartira 68 000 у.е.", "ru", "kochmas_mulk_avto", "yoq", "SARIQ", "R-VALYUTA", "16", ""])
            items = ev.load_items(p, None, {"B009"})
            self.assertEqual([it.id for it in items], ["C005"])
            self.assertEqual(items[0].channel, "Uybor")
            self.assertEqual(items[0].date, "2026-11-28")


VIDEO_COLS = ["id", "fayl", "havola", "kanal", "sana", "matn", "kategoriya", "kutilgan_daraja", "qoida_idlar",
              "moddalar", "izoh"]


class TestEvalSets(unittest.TestCase):
    """Per-set and per-category results, the video set through the API (docs/11); synthetic data."""

    def test_by_category(self):
        ev = _load_eval()

        def item(iid, cat, level):
            return ev.Item(iid, "", level, set(), set(), cat, "", None, None)

        def pred(level):
            return ev.Prediction(level, set(), set(), "boshqa", "", 1.0)

        items = [item("1", "qimor", "QIZIL"), item("2", "qimor", "SARIQ"), item("3", "boshqa", "YASHIL")]
        cats = ev.by_category(items, [pred("QIZIL"), pred("QIZIL"), pred("YASHIL")])
        q = cats["qimor"]
        self.assertEqual((q["n"], q["kutilgan"]), (2, {"QIZIL": 1, "SARIQ": 1, "YASHIL": 0}))
        self.assertEqual((q["qizil"]["tp"], q["qizil"]["fp"], q["asossiz_ayblov"]), (1, 1, 1))
        self.assertEqual(q["daraja_aniqligi"], 0.5)
        self.assertEqual(cats["boshqa"]["daraja_aniqligi"], 1.0)

    def test_video_uses_the_llm_model(self):
        """The video set goes through the API: it must get the same --llm-model as the other sets."""
        from unittest import mock

        ev = _load_eval()
        seen = {}

        class Stop(Exception):
            pass

        def fake_app(**kw):
            seen.update(kw)
            raise Stop

        with mock.patch("app.api.create_app", fake_app), self.assertRaises(Stop):
            ev.run_video([], llm="local", llm_model="kichik:1b")
        self.assertEqual((seen["llm_mode"], seen["llm_model"]), ("local", "kichik:1b"))

    def test_report_names_the_llm_model(self):
        """Without --llm-model the report names the mode's standard model; the golden path is repo-relative."""
        import json
        from unittest import mock

        from app.llm import DEFAULT_LOCAL_MODEL

        ev = _load_eval()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "g.csv"
            with p.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(COLS)
                w.writerow(["T003", "test", "", "", "", "", ROWS[2][1], "uz_latn", "boshqa", "yoq", "YASHIL", "", "",
                            ""])
            out, out2 = Path(d) / "r.json", Path(d) / "r2.json"
            with mock.patch("app.llm.make_resolver", return_value=lambda text, res, meta: (res, {})):
                self.assertEqual(ev.main(["--golden", str(p), "--llm", "local", "--out", str(out)]), 0)
                self.assertEqual(ev.main(["--golden", str(p), "--llm", "claude", "--llm-model", "haiku",
                                          "--out", str(out2)]), 0)
            rep = json.loads(out.read_text(encoding="utf-8"))
            rep2 = json.loads(out2.read_text(encoding="utf-8"))
        self.assertEqual(rep["llm_model"], DEFAULT_LOCAL_MODEL)
        self.assertEqual(rep["natijalar"][0]["variant"], f"llm:local:{DEFAULT_LOCAL_MODEL}")
        self.assertEqual(rep2["llm_model"], "claude-haiku-5-5")  # an alias is written as the full model ID
        self.assertEqual(ev.repo_path(ROOT / "data" / "golden"), "data/golden")

    def test_benchmark_reads_set_names_exactly(self):
        from app.benchmark import _set_of

        self.assertEqual(_set_of("data/golden/nomzodlar_banner.csv"), "B")
        self.assertIsNone(_set_of("data/golden/nomzodlar_banner2.csv"))  # B2 is not B
        self.assertIsNone(_set_of(""))

    @unittest.skipUnless(any(Path(f).exists() for f in ("C:/Windows/Fonts/segoeuib.ttf",
                                                        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                                                        "/System/Library/Fonts/Supplemental/Arial Bold.ttf")),
                         "shrift yo'q")
    def test_sets_with_video(self):
        import json

        ev = _load_eval()
        spec = importlib.util.spec_from_file_location("make_banners", ROOT / "scripts" / "make_banners.py")
        mb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mb)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            mb.make_video(d / "V001.mp4")  # vape on screen, then a fake discount
            with (d / "qizil_A.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(COLS)
                w.writerow(["V001", "test", "2026-11-28", "tg_oz_kanali", "", "", "Yangi ta'mlar!", "uz_latn",
                            "tamaki_vape", "yoq", "QIZIL", "R-TAMAKI", "", ""])  # cover + caption: video set only
                w.writerow(["T010", "test", "", "tg_uchinchi_tomon", "", "", ROWS[0][1], "uz_latn", "boshqa", "yoq",
                            "QIZIL", "R-VALYUTA", "16", ""])
            with (d / "video_nomzodlar_A.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(VIDEO_COLS)
                w.writerow(["V001", "V001.mp4", "", "vape_kanal", "2026-11-28", "Yangi ta'mlar!", "tamaki_vape",
                            "QIZIL", "R-TAMAKI", "", ""])
                w.writerow(["V002", "yoq.mp4", "", "", "", "", "boshqa", "YASHIL", "", "", ""])  # file missing
            # the file check: nothing is analysed, the problems are listed (qizil_B.csv, the missing video)
            out = d / "r.json"
            self.assertEqual(ev.main(["--toplamlar", "C_yangi,video", "--golden-dir", str(d), "--images", str(d),
                                      "--out", str(out), "--tekshir"]), 1)
            self.assertFalse(out.exists())
            # the video item is borrowed its source type and is dropped from the Telegram set
            items, missing, moved = ev.load_set("C_yangi", d, d, set(), ev.video_ids(d))
            self.assertEqual(([it.id for it in items], missing, moved), (["T010"], ["qizil_B.csv"], ["V001"]))
            vitems, _, _ = ev.load_set("video", d, d, set(), ev.video_ids(d))
            self.assertEqual(vitems[0].source_type, "tg_oz_kanali")
            self.assertEqual(vitems[0].channel, "vape_kanal")
            # the run: per set, total and per category
            rc = ev.main(["--toplamlar", "C_yangi,video", "--golden-dir", str(d), "--images", str(d),
                          "--out", str(out), "--details", str(d / "det.csv")])
            self.assertEqual(rc, 0)
            rep = json.loads(out.read_text(encoding="utf-8"))
            sets = rep["toplamlar"]
            self.assertEqual((sets["C_yangi"]["n"], sets["C_yangi"]["video_toplamiga_otdi"]), (1, ["V001"]))
            self.assertEqual(sets["video"]["n"], 2)
            self.assertEqual(sets["video"]["qizil"]["tp"], 1)  # the video through POST /api/analyze/video
            self.assertEqual(sets["video"]["tahlil_xatolari"]["idlar"], ["V002"])
            self.assertEqual(rep["umumiy"]["n"], 3)
            self.assertEqual(set(rep["umumiy"]["kategoriya_boyicha"]), {"tamaki_vape", "boshqa"})
            self.assertIn("V001", (d / "det.csv").read_text(encoding="utf-8"))
            # one video CSV on its own
            out2 = d / "v.json"
            self.assertEqual(ev.main(["--golden", str(d / "video_nomzodlar_A.csv"), "--video", "--out", str(out2)]), 0)
            v = json.loads(out2.read_text(encoding="utf-8"))
            self.assertTrue(v["video"])
            self.assertEqual(v["natijalar"][0]["qizil"]["tp"], 1)
