"""HTTP API (app/api.py) with FastAPI's TestClient. No network: Telegram is replaced by fakes, the channel cache
is a temporary folder. The response format must match models/namuna_natija.json (the UI is built on it)."""
import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import api as api_module
from app.api import create_app, find_browser

ROOT = Path(__file__).resolve().parent.parent
DOCS07 = "iPhone 15 Pro atigi 899$! Faqat bugun -50%. Toshkentdagi eng arzon narx!"


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        kesh = d / "kesh"
        kesh.mkdir()
        posts = [{"kanal": "sinov_dokon", "id": i, "havola": f"https://t.me/sinov_dokon/{i}",
                  "sana": f"2026-11-{10 + i:02d}T10:00:00+00:00", "matn": f"Faqat bugun! {i}-tovarga -30% chegirma."}
                 for i in range(1, 5)]
        (kesh / "sinov_dokon.jsonl").write_text("\n".join(json.dumps(p, ensure_ascii=False) for p in posts),
                                                encoding="utf-8")
        cls.app = create_app(data_dir=d / "api", kesh_dir=kesh, model_path="", llm_mode="none")
        cls.c = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.app.state.svc.executor.shutdown(wait=True)
        cls.tmp.cleanup()

    def test_health_and_meta(self):
        h = self.c.get("/api/health").json()
        self.assertEqual(h["holat"], "ok")
        self.assertGreaterEqual(h["qoidalar"], 32)
        m = self.c.get("/api/meta").json()
        self.assertIn("R-VALYUTA", {r["id"] for r in m["qoidalar"]})
        self.assertIn("yangiliklar", m["kanal_turlari"])

    def test_text_report_format(self):
        r = self.c.post("/api/analyze/text", json={"matn": DOCS07})
        self.assertEqual(r.status_code, 200)
        rep = r.json()
        self.assertEqual(rep["daraja"], "QIZIL")
        self.assertEqual(rep["kirish_turi"], "matn")
        self.assertEqual([f["id"] for f in rep["topilmalar"]], ["T1", "T2", "T3"])
        self.assertEqual(rep["topilmalar"][0]["qoida_id"], "R-VALYUTA")
        self.assertEqual(len(rep["dalil"]["sha256"]), 64)
        # same keys as the sample the UI is built on
        sample = json.loads((ROOT / "models" / "namuna_natija.json").read_text(encoding="utf-8"))["matn_tahlili"]
        self.assertEqual(set(rep), set(sample))
        self.assertEqual(set(rep["topilmalar"][0]), set(sample["topilmalar"][0]))
        self.assertEqual(self.c.get(f"/api/reports/{rep['id']}").json()["id"], rep["id"])

    def test_english_aliases_and_channel(self):
        body = "Yangi iPhone 16 Pro Max — narxi 14 990 000 so'm. Buyurtma: +998 90 123 45 67"
        rep = self.c.post("/api/analyze/text", json={"text": body, "channel": "https://t.me/Daryo/1"}).json()
        self.assertEqual((rep["kanal"], rep["kanal_turi"]), ("daryo", "yangiliklar"))
        self.assertIn("R-IDENT", [f["qoida_id"] for f in rep["topilmalar"]])
        rep = self.c.post("/api/analyze/text", json={"matn": "Aksiya 30.11.2026 gacha! 50% chegirma",
                                                     "sana": "2026-12-01"}).json()
        self.assertIn("R-AKSIYA-MUDDAT", [f["qoida_id"] for f in rep["topilmalar"]])

    def test_force_note_for_inspector_material(self):
        rep = self.c.post("/api/analyze/text",
                          json={"matn": "Melbet sayti bloklandi.\n\nBatafsil — https://daryo.uz/p/1/"}).json()
        self.assertIn("R-QIMOR", [f["qoida_id"] for f in rep["topilmalar"]])
        self.assertIn("N-REKLAMA-EMAS-EHTIMOLI", [n["id"] for n in rep["eslatmalar"]])

    def test_html_and_review(self):
        rep = self.c.post("/api/analyze/text", json={"matn": DOCS07}).json()
        page = self.c.get(f"/api/reports/{rep['id']}/html")
        self.assertEqual(page.status_code, 200)
        self.assertIn("R-VALYUTA", page.text)
        self.assertIn("<mark", page.text)
        ok = self.c.post(f"/api/reports/{rep['id']}/review", json={"topilma": "T1", "qaror": "tasdiqlash"})
        self.assertEqual(ok.json()["korib_chiqish"][0]["qaror"], "tasdiqlash")
        en = self.c.post(f"/api/reports/{rep['id']}/review", json={"finding_id": "R-SUPERLATIV", "verdict": "reject"})
        self.assertEqual(en.json()["korib_chiqish"][1]["qaror"], "rad_etish")
        self.assertEqual(self.c.post(f"/api/reports/{rep['id']}/review",
                                     json={"topilma": "T9", "qaror": "tasdiqlash"}).status_code, 404)
        self.assertEqual(self.c.post(f"/api/reports/{rep['id']}/review",
                                     json={"topilma": "T1", "qaror": "balki"}).status_code, 422)

    def test_errors(self):
        self.assertEqual(self.c.post("/api/analyze/text", json={"matn": ""}).status_code, 422)
        self.assertEqual(self.c.get("/api/reports/000000000000").status_code, 404)
        self.assertEqual(self.c.get("/api/reports/..%2F..%2Fx").status_code, 404)
        self.assertEqual(self.c.post("/api/analyze/image", content=b"abc",
                                     headers={"Content-Type": "text/plain"}).status_code, 415)
        self.assertEqual(self.c.post("/api/analyze/url", json={"havola": "https://instagram.com/p/abc"}).status_code, 422)
        self.assertEqual(self.c.post("/api/channels/scan", json={"kanal": "a b"}).status_code, 422)
        self.assertEqual(self.c.get("/api/channels/yoq").status_code, 404)

    def test_cors_for_frontend_dev_server(self):
        r = self.c.options("/api/analyze/text", headers={"Origin": "http://localhost:5173",
                                                         "Access-Control-Request-Method": "POST"})
        self.assertEqual(r.headers.get("access-control-allow-origin"), "http://localhost:5173")

    def test_url_with_fake_telegram(self):
        from app import telegram

        post = {"kanal": "daryo", "id": 7, "havola": "https://t.me/daryo/7", "sana": "2026-11-30T09:00:00+00:00",
                "matn": "Yangi iPhone 16 Pro Max — narxi 14 990 000 so'm. Buyurtma: +998 90 123 45 67",
                "rasm_urllar": [], "korishlar": "12K"}
        orig = telegram.fetch_post
        telegram.fetch_post = lambda url: post
        try:
            rep = self.c.post("/api/analyze/url", json={"url": "https://t.me/daryo/7"}).json()
        finally:
            telegram.fetch_post = orig
        self.assertEqual(rep["kirish_turi"], "havola")
        self.assertEqual(rep["kanal_turi"], "yangiliklar")
        self.assertIn("R-IDENT", [f["qoida_id"] for f in rep["topilmalar"]])
        self.assertEqual(rep["dalil"]["post_sanasi"], post["sana"])

    def test_channel_scan_from_cache(self):
        job = self.c.post("/api/channels/scan", json={"kanal": "@sinov_dokon", "limit": 10, "manba": "kesh"})
        self.assertEqual(job.status_code, 202)
        jid = job.json()["id"]
        for _ in range(100):
            j = self.c.get(f"/api/channels/{jid}").json()
            if j["holat"] in ("tayyor", "xato"):
                break
            time.sleep(0.05)
        self.assertEqual(j["holat"], "tayyor", j.get("xato"))
        n = j["natija"]
        self.assertEqual(n["manba"], "kesh")
        self.assertEqual(len(n["postlar_royxati"]), 4)
        self.assertTrue(n["takroriy_shoshirish"])  # "Faqat bugun" on 4 different days

    def test_image_upload(self):
        spec = importlib.util.spec_from_file_location("make_banners", ROOT / "scripts" / "make_banners.py")
        mb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mb)
        try:
            mb.find_font()
        except FileNotFoundError as e:
            self.skipTest(str(e))
        paths = mb.make_all(Path(self.tmp.name) / "bannerlar")
        data = Path(paths["valyuta_uz"]).read_bytes()
        r = self.c.post("/api/analyze/image?manba_turi=tg_oz_kanali", content=data,
                        headers={"Content-Type": "image/png"})
        self.assertEqual(r.status_code, 200)
        rep = r.json()
        self.assertEqual(rep["kirish_turi"], "rasm")
        val = [f for f in rep["topilmalar"] if f["qoida_id"] == "R-VALYUTA"]
        self.assertTrue(val and val[0]["rasmdagi_joylar"])
        self.assertIn("satrlar", rep["ocr"])
        img = self.c.get(f"/api/reports/{rep['id']}/rasm?belgilangan=1")
        self.assertEqual(img.headers["content-type"], "image/png")

    def test_rotated_phone_upload(self):
        import hashlib
        import io

        from PIL import Image

        spec = importlib.util.spec_from_file_location("make_banners", ROOT / "scripts" / "make_banners.py")
        mb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mb)
        try:
            mb.find_font()
        except FileNotFoundError as e:
            self.skipTest(str(e))
        paths = mb.make_all(Path(self.tmp.name) / "bannerlar2")
        up = Image.open(paths["valyuta_uz"]).convert("RGB")
        w, h = up.size
        side = up.rotate(90, expand=True)
        exif = side.getexif()
        exif[0x0112] = 6
        buf = io.BytesIO()
        side.save(buf, format="JPEG", quality=95, exif=exif.tobytes())
        data = buf.getvalue()
        rep = self.c.post("/api/analyze/image", content=data, headers={"Content-Type": "image/jpeg"}).json()
        self.assertEqual(rep["ocr"]["olcham"], [w, h])
        val = [f for f in rep["topilmalar"] if f["qoida_id"] == "R-VALYUTA"]
        self.assertTrue(val)
        for box in val[0]["rasmdagi_joylar"]:
            self.assertTrue(all(0 <= x <= w and 0 <= y <= h for x, y in box))
        shown = Image.open(io.BytesIO(self.c.get(f"/api/reports/{rep['id']}/rasm").content))
        self.assertEqual(shown.size, (w, h))  # upright for display, same coordinates as the boxes
        marked = Image.open(io.BytesIO(self.c.get(f"/api/reports/{rep['id']}/rasm?belgilangan=1").content))
        self.assertEqual(marked.size, (w, h))
        orig = self.c.get(f"/api/reports/{rep['id']}/rasm?asl=1").content
        self.assertEqual(hashlib.sha256(orig).hexdigest(), rep["dalil"]["sha256"])  # evidence unchanged

    @unittest.skipUnless(find_browser(), "Edge yoki Chrome yo'q")
    def test_pdf(self):
        rep = self.c.post("/api/analyze/text", json={"matn": DOCS07}).json()
        r = self.c.get(f"/api/reports/{rep['id']}/pdf")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"%PDF"))


def _eval_report(golden, llm, model, variant, n, qizil, moddalar, acc, ms, llm_stats=None):
    m = {"variant": variant, "n": n, "daraja_aniqligi": acc, "belgilandi": {"f1": 0.8},
         "qizil": dict(zip(("tp", "fp", "fn"), qizil)), "moddalar": dict(zip(("tp", "fp", "fn"), moddalar), f1=0.5),
         "vaqt_ms": {"ortacha": ms}}
    if llm_stats:
        m["llm"] = llm_stats
    return {"golden": golden, "ocr": True, "llm": llm, "llm_model": model, "tamoyil": "yangi", "natijalar": [m]}


class TestBenchmark(unittest.TestCase):
    def test_benchmark_table(self):
        with tempfile.TemporaryDirectory() as d:
            md = Path(d)
            files = {
                "eval_C_ocr.json": _eval_report("data/golden/nomzodlar_claude.csv", "none", None, "gibrid", 25,
                                                (2, 1, 3), (10, 2, 8), 0.64, 400.0),
                "eval_B_ocr.json": _eval_report("data/golden/nomzodlar_banner.csv", "none", None, "qoidalar", 18,
                                                (0, 0, 0), (5, 5, 5), 0.67, 2000.0),
                "eval_C_ocr_llm_local.json": _eval_report(
                    "data/golden/nomzodlar_claude.csv", "local", "qwen3:4b", "llm:local:qwen3:4b", 25, (2, 2, 3),
                    (10, 4, 8), 0.56, 8000.0,
                    {"oylab_topilgan_moddalar": 4, "tasdiqlanmagan_iqtiboslar": 7, "narx_usd": 0.0}),
            }
            old = _eval_report("data/golden/nomzodlar_claude.csv", "none", None, "gibrid", 25, (0, 0, 5), (0, 0, 5),
                               0.1, 1.0)
            old["tamoyil"] = "eski"  # old small-print rules: not in the table
            files["eval_C_ocr_eski.json"] = old
            for name, data in files.items():
                (md / name).write_text(json.dumps(data), encoding="utf-8")
            c = TestClient(create_app(data_dir=md / "api", model_path="", llm_mode="none", models_dir=md))
            b = c.get("/api/benchmark").json()
        self.assertEqual(b["toplam"], "C: 25 ta Telegram posti; B: 18 ta ko'cha banneri")
        rows = {r["rejim"]: r for r in b["rejimlar"]}
        self.assertEqual(list(rows), ["none", "local", "claude", "claude_only", "deepseek"])
        none = rows["none"]
        self.assertEqual(none["qizil_f1"], round(2 * (2 / 3) * (2 / 5) / ((2 / 3) + (2 / 5)), 3))  # C and B summed
        self.assertEqual(none["daraja_aniqligi"], round((0.64 * 25 + 0.67 * 18) / 43, 3))
        self.assertEqual(none["vaqt_ms"], round((400 * 25 + 2000 * 18) / 43, 1))
        self.assertFalse(none["chetga_chiqadi"])
        self.assertEqual(rows["local"]["toqima_modda"], 11)
        # unfounded accusations: QIZIL false positives of both sets (C: 1 of 3 QIZIL verdicts; B: none)
        self.assertEqual(none["asossiz_ayblov"], {"soni": 1, "jami": 43, "ulushi": round(1 / 43, 3),
                                                  "qizil_hukmlar": 3, "qizil_ichida_ulushi": round(1 / 3, 3)})
        self.assertEqual(rows["local"]["asossiz_ayblov"]["soni"], 2)
        self.assertIsNone(rows["claude"]["asossiz_ayblov"])
        self.assertEqual(rows["local"]["model"], "qwen3:4b")
        self.assertEqual(rows["claude"]["holat"], "kutilmoqda")
        self.assertIsNone(rows["claude"]["qizil_f1"])
        self.assertTrue(rows["claude_only"]["chetga_chiqadi"])

    def test_benchmark_final_sets(self):
        """scripts/eval.py --toplamlar reports: the total per row, every set under `toplamlar`; older single-set
        reports and other small-print rules are left out; the standard local model first (synthetic numbers)."""
        import os

        from app.llm import DEFAULT_LOCAL_MODEL

        sets = {"C_eski": _set_metrics(25, (2, 1, 3), 0.64, 500.0), "B": _set_metrics(18, (0, 0, 0), 0.61, 1500.0),
                "video": _set_metrics(10, (5, 0, 3), 0.7, 8000.0)}
        local = {"narx_usd": 0.0, "narx_1000_reklama_usd": 0.0}
        files = {
            "eval_toplamlar.json": _sets_report("none", None, "gibrid", sets, _set_metrics(53, (7, 1, 6), 0.64, 1600.0)),
            "eval_toplamlar_qoidalar.json": _sets_report("none", None, "qoidalar", sets,
                                                         _set_metrics(53, (0, 0, 13), 0.1, 1.0)),
            "eval_toplamlar_local_a.json": _sets_report(
                "local", "kichik:1b", "llm:local:kichik:1b", sets,
                _set_metrics(53, (7, 2, 6), 0.62, 9000.0,
                             {**local, "oylab_topilgan_moddalar": 10, "tasdiqlanmagan_iqtiboslar": 25})),
            "eval_toplamlar_local_b.json": _sets_report(
                "local", DEFAULT_LOCAL_MODEL, f"llm:local:{DEFAULT_LOCAL_MODEL}", sets,
                _set_metrics(53, (7, 1, 6), 0.63, 22000.0,
                             {**local, "oylab_topilgan_moddalar": 0, "tasdiqlanmagan_iqtiboslar": 27})),
            "eval_toplamlar_eski.json": {**_sets_report("none", None, "gibrid", sets,
                                                        _set_metrics(53, (0, 0, 13), 0.1, 1.0)), "tamoyil": "eski"},
            "eval_C_ocr.json": _eval_report("data/golden/nomzodlar_claude.csv", "none", None, "gibrid", 25,
                                            (0, 0, 5), (0, 0, 5), 0.1, 1.0),
        }
        with tempfile.TemporaryDirectory() as d:
            md = Path(d)
            for i, (name, data) in enumerate(files.items()):
                (md / name).write_text(json.dumps(data), encoding="utf-8")
                os.utime(md / name, (1_000_000 + i, 1_000_000 + i))  # rules-only is newer: the hybrid still wins
            c = TestClient(create_app(data_dir=md / "api", model_path="", llm_mode="none", models_dir=md))
            b = c.get("/api/benchmark").json()
        self.assertEqual(b["toplam"], "53 ta reklama (C_eski: 25 ta Telegram posti; B: 18 ta ko'cha banneri; "
                                      "video: 10 ta video)")
        self.assertEqual([r["id"] for r in b["rejimlar"]],
                         ["none", f"local:{DEFAULT_LOCAL_MODEL}", "local:kichik:1b", "claude", "claude_only", "deepseek"])
        none, std, other = b["rejimlar"][:3]
        self.assertEqual((none["n"], none["qizil_f1"], none["daraja_aniqligi"], none["vaqt_ms"]),
                         (53, round(2 * (7 / 8) * (7 / 13) / ((7 / 8) + (7 / 13)), 3), 0.64, 1600.0))
        self.assertEqual(none["fayl"], "eval_toplamlar.json")
        self.assertEqual(none["asossiz_ayblov"]["soni"], 1)  # the total's QIZIL false positive
        self.assertEqual(list(none["toplamlar"]), ["C_eski", "B", "video"])  # the report's order
        self.assertEqual(none["toplamlar"]["C_eski"]["nomi"], "Telegram postlari (eski)")
        self.assertIsNone(none["toplamlar"]["B"]["qizil_f1"])  # no QIZIL in the set: no F1, not 0
        self.assertEqual(none["toplamlar"]["video"]["qizil_f1"], round(2 * 1 * (5 / 8) / (1 + 5 / 8), 3))
        self.assertEqual((std["nomi"], std["toqima_modda"]), (f"+ Ollama (lokal): {DEFAULT_LOCAL_MODEL}", 27))
        self.assertEqual((other["nomi"], other["toqima_modda"]), ("+ Ollama (lokal): kichik:1b", 35))
        self.assertFalse(std["chetga_chiqadi"])
        self.assertEqual(b["rejimlar"][3]["holat"], "kutilmoqda")


def _set_metrics(n, qizil, acc, ms, llm_stats=None):
    m = {"n": n, "daraja_aniqligi": acc, "belgilandi": {"f1": 0.8}, "qizil": dict(zip(("tp", "fp", "fn"), qizil)),
         "moddalar": {"tp": 1, "fp": 1, "fn": 1, "f1": 0.5}, "vaqt_ms": {"ortacha": ms}}
    if llm_stats:
        m["llm"] = llm_stats
    return m


def _sets_report(llm, model, variant, sets, total):
    return {"turi": "toplamlar", "variant": variant, "golden_papka": "data/golden", "llm": llm, "llm_model": model,
            "tamoyil": "yangi", "mayda_shrift": "yangi", "claude_oqish": False, "toplamlar": sets,
            "umumiy": total}


class TestLlmModel(unittest.TestCase):
    def test_service_uses_the_given_model(self):
        """scripts/eval.py passes --llm-model to the in-process app (video set): the LLM step must use it."""
        from unittest import mock

        with tempfile.TemporaryDirectory() as d:
            app = create_app(data_dir=Path(d) / "api", kesh_dir=Path(d) / "kesh", model_path="", llm_mode="local",
                             llm_model="kichik:1b", web_dist=Path(d) / "web")
            inner = mock.Mock(return_value=("natija", {}))
            with mock.patch("app.llm.make_resolver", return_value=inner) as mr:
                svc = app.state.svc
                self.assertEqual(svc.resolver("matn", None, {}), ("natija", {}))  # wrapped by the outage guard
                self.assertEqual(svc.llm_model(), "kichik:1b")
        mr.assert_called_once_with("local", "kichik:1b")


class TestClaudeReaderApi(unittest.TestCase):
    def test_report_marks_claude_reading(self):
        import io

        from PIL import Image

        from app import ocr as ocr_module

        with tempfile.TemporaryDirectory() as d:
            app = create_app(data_dir=Path(d) / "api", model_path="", llm_mode="claude")
            svc = app.state.svc
            svc._image_reader = lambda image, o: ("Elf Bar 5000 vape\n150 000 so'm", {"chaqiruvlar": 1})
            svc._llm_error = "test: LLM qadami o'chiq"  # only the photo reader is tested here
            line = ocr_module.OcrLine("Elf Bar 5OOO", [[10, 10], [900, 10], [900, 90], [10, 90]], 0.55, "latin")

            class FixedOcr:
                def __call__(self, image):
                    r = ocr_module.OcrResult([line], 4080, 3072, 1.0, unread_heights=[30.0],
                                             unread_boxes=[[[10, 200], [500, 200], [500, 230], [10, 230]]])
                    r.line_offsets.append((0, len(line.text)))
                    return r

            svc._ocr = FixedOcr()
            buf = io.BytesIO()
            Image.new("RGB", (64, 48), (255, 255, 255)).save(buf, format="JPEG")
            rep = TestClient(app).post("/api/analyze/image?manba_turi=banner", content=buf.getvalue(),
                                       headers={"Content-Type": "image/jpeg"}).json()
        self.assertEqual(rep["matn_manbasi"], "claude")
        self.assertTrue(rep["rejim"]["chetga_chiqdi"])
        self.assertIn("R-TAMAKI", [f["qoida_id"] for f in rep["topilmalar"]])

    def test_llm_less_mode_never_reads(self):
        with tempfile.TemporaryDirectory() as d:
            app = create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none")
            self.assertIsNone(app.state.svc.image_reader)
            self.assertFalse(TestClient(app).post("/api/analyze/text", json={"matn": DOCS07}).json()["rejim"]["chetga_chiqdi"])


class TestHistory(unittest.TestCase):
    def test_reports_list_filters(self):
        with tempfile.TemporaryDirectory() as d:
            c = TestClient(create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none"))
            ids = [c.post("/api/analyze/text", json={"matn": t}).json()["id"]
                   for t in [DOCS07, "Eng zo'r taklif! Chegirma 30%", "Yangi kolleksiya: ko'ylaklar 250 000 so'm"]]
            c.post(f"/api/reports/{ids[0]}/review", json={"topilma": "T1", "qaror": "tasdiqlash"})
            c.post(f"/api/reports/{ids[1]}/review", json={"topilma": "T1", "qaror": "rad_etish"})
            h = c.get("/api/reports").json()
            self.assertEqual(h["jami"], 3)
            self.assertEqual([r["id"] for r in h["hisobotlar"]], ids[::-1])  # newest first
            row = h["hisobotlar"][-1]
            for k in ("id", "yaratilgan", "kirish_turi", "daraja", "kategoriya", "matn_boshi", "topilmalar_soni",
                      "qaror", "kanal"):
                self.assertIn(k, row)
            self.assertEqual((row["daraja"], row["qaror"], row["topilmalar_soni"]), ("QIZIL", "tasdiqlangan", 3))
            self.assertEqual(c.get("/api/reports?qaror=rad_etilgan").json()["hisobotlar"][0]["id"], ids[1])
            self.assertEqual(c.get("/api/reports?qaror=korilmagan").json()["jami"], 1)
            self.assertEqual(c.get("/api/reports?daraja=QIZIL&kirish_turi=matn").json()["jami"], 1)
            self.assertEqual(c.get("/api/reports?dan=2000-01-01&gacha=2000-12-31").json()["jami"], 0)
            page = c.get("/api/reports?limit=1&offset=1").json()
            self.assertEqual([r["id"] for r in page["hisobotlar"]], [ids[1]])
            self.assertEqual(c.get("/api/reports?daraja=qizil").status_code, 422)


class TestWebUi(unittest.TestCase):
    """docs/11 request 5: with web/dist the same server gives the UI at / (one command, one address)."""

    def test_ui_and_api_on_one_address(self):
        with tempfile.TemporaryDirectory() as d:
            dist = Path(d) / "dist"
            (dist / "assets").mkdir(parents=True)
            # the shape of a Vite build (web/: HashRouter, relative /api/... URLs)
            (dist / "index.html").write_text('<!doctype html><title>UI</title><script type="module" '
                                             'src="/assets/index-abc123.js"></script><div id=root></div>',
                                             encoding="utf-8")
            (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
            (dist / "assets" / "index-abc123.js").write_text("console.log(2)", encoding="utf-8")
            c = TestClient(create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none", web_dist=dist))
            r = c.get("/")
            self.assertEqual(r.status_code, 200)
            self.assertIn("id=root", r.text)
            self.assertEqual(c.get("/assets/app.js").text, "console.log(1)")
            js = c.get("/assets/index-abc123.js")
            self.assertEqual(js.status_code, 200)
            self.assertIn("javascript", js.headers["content-type"])
            self.assertIn("id=root", c.get("/natija/abc123").text)  # client-side route -> index.html
            self.assertEqual(c.get("/assets/yoq.js").status_code, 404)  # a missing file stays 404
            self.assertTrue(c.get("/api/health").json()["web"])
            miss = c.get("/api/yoq")
            self.assertEqual(miss.status_code, 404)
            self.assertIn("application/json", miss.headers["content-type"])
            self.assertEqual(c.post("/api/analyze/text", json={"matn": "iPhone 15 Pro atigi 899$!"}).json()["daraja"],
                             "QIZIL")
            self.assertEqual(c.get("/docs").status_code, 200)

    def test_api_only_without_dist(self):
        with tempfile.TemporaryDirectory() as d:
            dist = Path(d) / "dist"
            c = TestClient(create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none", web_dist=dist))
            r = c.get("/")
            self.assertEqual(r.status_code, 404)
            self.assertIn("npm run build", r.text)  # a short page explaining how to build the UI
            self.assertFalse(c.get("/api/health").json()["web"])
            self.assertEqual(c.get("/api/health").status_code, 200)
            # the UI is built after the server started: served without a restart
            (dist / "assets").mkdir(parents=True)
            (dist / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
            self.assertIn("id=root", c.get("/").text)
            self.assertTrue(c.get("/api/health").json()["web"])


class TestTelegramParsing(unittest.TestCase):
    def test_post_link(self):
        from app.telegram import parse_post_link

        self.assertEqual(parse_post_link("https://t.me/Daryo/139706"), ("Daryo", 139706))
        self.assertEqual(parse_post_link("t.me/s/texnomart/18329"), ("texnomart", 18329))
        self.assertIsNone(parse_post_link("https://instagram.com/p/x"))

    def test_parse_page(self):
        from app.telegram import parse_page

        html = ('<div class="tgme_widget_message" data-post="sinov/12"><div class="tgme_widget_message_text">'
                'Salom<br>dunyo</div><a class="tgme_widget_message_date"><time datetime="2026-11-30T10:00:00+00:00">'
                '</time></a><a class="tgme_widget_message_photo_wrap" style="background-image:url(\'https://cdn/x.jpg\')">'
                '</a></div>')
        p = parse_page(html)[0]
        self.assertEqual((p["kanal"], p["id"], p["matn"]), ("sinov", 12, "Salom\ndunyo"))
        self.assertEqual(p["rasm_urllar"], ["https://cdn/x.jpg"])


class TestUploadLimits(unittest.TestCase):
    """X3 and X4 (docs/17): uploads are read only up to the limit, background videos are capped, a decompression
    bomb is refused before the OCR."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        self.svc = self.app.state.svc
        self.c = TestClient(self.app)

    def tearDown(self):
        self.svc.executor.shutdown(wait=True)
        self.tmp.cleanup()

    def test_body_is_read_only_up_to_the_limit(self):
        import asyncio

        from starlette.requests import Request

        with mock.patch.object(api_module, "MAX_UPLOAD", 1024):
            r = self.c.post("/api/analyze/image", content=b"\xff" * 2048, headers={"Content-Type": "image/jpeg"})
        self.assertEqual(r.status_code, 413)  # the declared Content-Length is enough
        chunks = [b"x" * 8, b"x" * 8, b"never read"]
        seen = []

        async def receive():  # a chunked upload without Content-Length
            body = chunks.pop(0)
            seen.append(body)
            return {"type": "http.request", "body": body, "more_body": bool(chunks)}

        req = Request({"type": "http", "method": "POST", "headers": []}, receive)
        with self.assertRaises(api_module.HTTPException) as e:
            asyncio.run(api_module.read_body(req, 10, "Rasm"))
        self.assertEqual(e.exception.status_code, 413)
        self.assertEqual(len(seen), 2)  # stopped as soon as the limit was passed
        bad = self.c.post("/api/analyze/image", content=b"\xff", headers={"Content-Type": "image/jpeg",
                                                                         "Content-Length": "abc"})
        self.assertIn(bad.status_code, (400, 422))

    def test_background_video_queue_is_capped(self):
        for i in range(api_module.MAX_VIDEO_JOBS):
            self.svc.jobs[f"{i:012d}"] = {"tur": "video", "holat": "ishlamoqda"}
        r = self.c.post("/api/analyze/video?fon=true", content=b"\x00" * 100, headers={"Content-Type": "video/mp4"})
        self.assertEqual(r.status_code, 429)
        with self.assertRaises(api_module.HTTPException):
            self.svc.start_video_job(b"\x00", ".mp4")
        self.svc.jobs["0" * 12]["holat"] = "tayyor"  # one finished: there is room again
        self.assertEqual(self.svc.video_jobs_active(), api_module.MAX_VIDEO_JOBS - 1)

    def test_decompression_bomb_is_refused_before_ocr(self):
        import io

        from PIL import Image

        buf = io.BytesIO()
        Image.new("1", (7000, 7000)).save(buf, "PNG")  # 49 megapixels in a few kilobytes
        self.assertLess(len(buf.getvalue()), 1024 * 1024)
        r = self.c.post("/api/analyze/image", content=buf.getvalue(), headers={"Content-Type": "image/png"})
        self.assertEqual(r.status_code, 413)
        self.assertIn("megapiksel", r.json()["detail"])
        self.assertIsNone(self.svc._ocr)  # the OCR models were never even loaded


class TestOcrLock(unittest.TestCase):
    """T1 (docs/17): the OCR lock covers the OCR call only; the rules and a slow LLM step run without it."""

    def test_lock_only_around_the_ocr(self):
        import types

        with tempfile.TemporaryDirectory() as d:
            svc = create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none").state.svc
            seen = {}
            svc._ocr = lambda image: seen.setdefault("ocr", svc.ocr_lock.locked())

            def fake_analyze(path, *, ocr, **kw):
                ocr(path)  # the OCR step
                seen["keyin"] = svc.ocr_lock.locked()  # the rules and the LLM step
                res = svc.engine.analyze(DOCS07)
                return types.SimpleNamespace(result=res, llm={}, to_dict=res.to_dict)

            with mock.patch("app.ocr.analyze_image", fake_analyze):
                rep = svc.analyze_image(b"\x89PNG\r\n\x1a\n fake", ".png")
            self.assertEqual(seen, {"ocr": True, "keyin": False})
            self.assertEqual(rep["daraja"], "QIZIL")
            svc.executor.shutdown(wait=True)


class TestTrustedHosts(unittest.TestCase):
    """X7 (docs/17): against DNS rebinding only loopback names (and the --host of serve.py) are answered."""

    def test_foreign_host_names_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            c = TestClient(create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none"))
            self.assertEqual(c.get("/api/health", headers={"Host": "evil.example"}).status_code, 400)
            for host in ("127.0.0.1:8000", "localhost:8000", "localhost"):
                self.assertEqual(c.get("/api/health", headers={"Host": host}).status_code, 200, host)
            with mock.patch.dict(os.environ, {"AI17_ALLOWED_HOSTS": "192.168.1.5"}):
                lan = TestClient(create_app(data_dir=Path(d) / "api2", model_path="", llm_mode="none"),
                                 base_url="http://192.168.1.5:8000")
                self.assertEqual(lan.get("/api/health").status_code, 200)
                self.assertEqual(lan.get("/api/health", headers={"Host": "evil.example"}).status_code, 400)

    def test_serve_adds_the_host_it_listens_on(self):
        spec = importlib.util.spec_from_file_location("serve_script", ROOT / "scripts" / "serve.py")
        serve = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(serve)
        with mock.patch.dict(os.environ, {"ADMIN_TOKEN": "maxfiy", "AI17_ALLOWED_HOSTS": ""}), \
                mock.patch("dotenv.load_dotenv"), mock.patch("uvicorn.run"), \
                mock.patch("app.monitoring.start_from_env", return_value=None):
            serve.main(["--host", "10.0.0.7", "--no-warmup"])
            self.assertEqual(os.environ["AI17_ALLOWED_HOSTS"], "10.0.0.7")
            os.environ["AI17_ALLOWED_HOSTS"] = ""
            with mock.patch.object(serve, "local_names", return_value=["noutbuk", "192.168.0.10"]):
                serve.main(["--host", "0.0.0.0", "--no-warmup"])  # all interfaces: this computer's names
            self.assertEqual(os.environ["AI17_ALLOWED_HOSTS"], "noutbuk,192.168.0.10")


class TestAtomicWrites(unittest.TestCase):
    """X8 (docs/17): reports, monitor files and the source registry are written atomically; a broken file is kept
    aside instead of being overwritten."""

    def test_write_is_all_or_nothing(self):
        from app import atomic

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.json"
            atomic.write_text(p, '{"v": 1}')
            with mock.patch("app.atomic.os.replace", side_effect=OSError("disk to'la")), self.assertRaises(OSError):
                atomic.write_text(p, '{"v": 2}')
            self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"v": 1})  # the old file is whole
            self.assertEqual([x.name for x in Path(d).iterdir()], ["a.json"])  # no temporary file left

    def test_report_save_is_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            svc = create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none").state.svc
            rep = svc.analyze_text(DOCS07)
            path = svc._report_path(rep["id"])
            with mock.patch("app.atomic.os.replace", side_effect=OSError("disk to'la")), self.assertRaises(OSError):
                svc.save({**rep, "daraja": "YASHIL"})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["daraja"], "QIZIL")
            self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
            svc.executor.shutdown(wait=True)

    def test_broken_registry_and_monitor_files_are_kept(self):
        from app.monitoring import SourceRegistry

        with tempfile.TemporaryDirectory() as d:
            reg = SourceRegistry(Path(d))
            reg.path.write_text('[{"id": "tg-savdo", "platforma": "tele', encoding="utf-8")  # cut off mid-write
            self.assertEqual(reg.all(), [])
            kept = list(Path(d).glob("manbalar_royxati.buzilgan-*.json"))
            self.assertEqual(len(kept), 1)  # the old content can still be recovered
            self.assertIn("tg-savdo", kept[0].read_text(encoding="utf-8"))
            with mock.patch.object(Path, "read_text", side_effect=PermissionError("band")), \
                    self.assertRaises(PermissionError):
                reg.path.write_bytes(b"[]")
                reg._read()  # a file that cannot be read now is an error, not "no sources"
            svc = create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none").state.svc
            mon = svc.get_monitor()
            (mon.dir / "seen.json").write_text("{buzilgan", encoding="utf-8")
            self.assertEqual(mon._load("seen.json", {}), {})
            self.assertEqual(len(list(mon.dir.glob("seen.buzilgan-*.json"))), 1)
            svc.executor.shutdown(wait=True)


class TestPdfSlots(unittest.TestCase):
    """X9 (docs/17): at most two browsers print PDFs at once; the next request gets 429 instead of a third Chrome."""

    def test_third_pdf_waits_then_429(self):
        api_module.PDF_SLOTS.acquire()
        api_module.PDF_SLOTS.acquire()  # two PDFs are being printed
        try:
            with mock.patch.object(api_module, "find_browser", return_value="chrome.exe"), \
                    mock.patch.object(api_module, "PDF_WAIT_S", 0.05), mock.patch("subprocess.run") as run:
                with self.assertRaises(api_module.HTTPException) as e:
                    api_module.html_to_pdf("<p>hisobot</p>")
            self.assertEqual(e.exception.status_code, 429)
            run.assert_not_called()  # no third browser was started
        finally:
            api_module.PDF_SLOTS.release()
            api_module.PDF_SLOTS.release()


class TestAdminGuards(unittest.TestCase):
    """X1 (docs/17): with ADMIN_TOKEN set every changing endpoint needs it; the server does not open to the network
    without it."""

    def test_changing_endpoints_need_the_key(self):
        env = {"ADMIN_TOKEN": "maxfiy", "TG_KANALLAR": "", "IG_AKKAUNTLAR": "", "DEMO_KANAL": ""}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, env):
            c = TestClient(create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none"))
            rep = c.post("/api/analyze/text", json={"matn": DOCS07}).json()  # analysis stays open (the UI's main path)
            review = {"topilma": "T1", "qaror": "tasdiqlash"}
            for method, url, kw in [("post", f"/api/reports/{rep['id']}/review", {"json": review}),
                                    ("post", "/api/monitoring/alerts/" + "0" * 12, {"json": {"holat": "korilmoqda"}}),
                                    ("post", "/api/monitoring/poll", {}),
                                    ("post", "/api/monitoring/poll/stop", {}),
                                    ("get", "/api/monitoring/audit", {})]:
                self.assertEqual(getattr(c, method)(url, **kw).status_code, 401, url)
            key = {"X-Admin-Token": "maxfiy"}
            ok = c.post(f"/api/reports/{rep['id']}/review", json=review, headers={**key, "X-Admin-Ism": "Inspektor"})
            self.assertEqual(ok.json()["korib_chiqish"][0]["kim"], "Inspektor")  # who decided, for the dataset
            self.assertEqual(c.post("/api/monitoring/alerts/" + "0" * 12, json={"holat": "korilmoqda"},
                                    headers=key).status_code, 404)
            self.assertEqual(c.post("/api/monitoring/poll/stop", headers=key).status_code, 409)
            self.assertEqual(c.get("/api/monitoring/audit", headers=key).status_code, 200)

    def test_server_needs_a_key_off_loopback(self):
        spec = importlib.util.spec_from_file_location("serve_script", ROOT / "scripts" / "serve.py")
        serve = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(serve)
        with mock.patch.dict(os.environ, {"ADMIN_TOKEN": ""}), mock.patch("dotenv.load_dotenv"), \
                mock.patch("uvicorn.run") as run, mock.patch("app.monitoring.start_from_env", return_value=None):
            self.assertEqual(serve.main(["--host", "0.0.0.0", "--no-warmup"]), 2)
            run.assert_not_called()
            self.assertEqual(serve.main(["--no-warmup"]), 0)  # this computer only: allowed without a key
            self.assertEqual(run.call_args.kwargs["host"], "127.0.0.1")
            with mock.patch.dict(os.environ, {"ADMIN_TOKEN": "maxfiy"}):
                self.assertEqual(serve.main(["--host", "0.0.0.0", "--no-warmup"]), 0)


if __name__ == "__main__":
    unittest.main()


class TestLinkedVideo(unittest.TestCase):
    """A Telegram post with a video: the video itself goes to the video pipeline, not only its thumbnail; when it
    cannot, the report says so (dalil.video_qolda)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.app = create_app(data_dir=Path(cls.tmp.name) / "api", model_path="", llm_mode="none")
        cls.c = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.app.state.svc.executor.shutdown(wait=True)
        cls.tmp.cleanup()

    POST = {"kanal": "bloger_demo", "id": 22, "havola": "https://t.me/bloger_demo/22", "sana": "2026-12-01T09:00:00+00:00",
            "matn": "TO'YDAN KEYIN..", "rasm_urllar": [], "video": True, "video_url": "https://cdn.example/v.mp4",
            "video_s": 17.0, "korishlar": "1K"}

    def test_video_is_analysed_not_the_thumbnail(self):
        svc = self.app.state.svc
        fake = {"id": "v" * 12, "kirish_turi": "video", "daraja": "YASHIL", "video": {"davomiylik_s": 17.0}}
        with mock.patch("app.telegram.fetch_post", return_value=dict(self.POST)), \
                mock.patch("app.telegram.download_video", return_value=b"mp4") as dl, \
                mock.patch.object(svc, "analyze_video", return_value=fake) as av:
            rep = self.c.post("/api/analyze/url", json={"havola": self.POST["havola"]}).json()
        self.assertEqual(rep["kirish_turi"], "video")
        dl.assert_called_once_with(self.POST["video_url"])
        self.assertEqual(av.call_args.kwargs["izoh_matn"], "TO'YDAN KEYIN..")

    def test_no_video_file_is_reported(self):
        with mock.patch("app.telegram.fetch_post", return_value=dict(self.POST)), \
                mock.patch("app.telegram.download_video", return_value=None):
            rep = self.c.post("/api/analyze/url", json={"havola": self.POST["havola"]}).json()
        self.assertIn("Video tekshirilmadi", rep["dalil"]["video_qolda"])
