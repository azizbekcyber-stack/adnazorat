"""Native integration (app/native_ad.py) and the "Yashirin reklama ehtimoli — to'lov faktini aniqlash kerak" category:
MODALIY (mirrored brand on a bottle, praised, no "reklama") -> the category with signals a, b, c, d; Nizamoff (a free
Telegram feature) -> not (no a, no d); a kun_uz news item -> nothing; < 3 signals -> nothing. The alert of the
category: own count, no level, the inspector's payment decision (confirmed -> Article 18 SARIQ with a fine)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

MODAILY_SPEECH = [
    (0.0, "hammaga assalomu alaykum. bugun men uchun judayam muhim kun. hammanglar menga ko'p savol yozasizlar. "
          "tiniq yuzingizni sirlari nimada deb. har kuni yuzimiz tiniq va makiyajga tayyor bo'lib turish uchun biz"),
    (15.0, "bizga to'g'ri uxod kerak. va bu uxodni men modelli bilan birga qilaman va sizlarga hozir bugun "
           "ko'rsatib beraman. birinchi qadam bu kechki uxodimizdan keyin, chesheniya."),
    (30.0, "endi chayamiz. yuzimizni artib, yuzimizni quritib olganimizdan keyin, darrov tonir suramiz. tonirdan "
           "keyin yuzim qaranglar, yaxshilashib. kuz va qish."),
    (45.0, "faslda terimiz qurishni boshlaydi va shu narsani oldini olish uchun serum ishlatishimiz kerak."),
]
MODAILY_CAPTION = "Эрталабки севимли Ритуал💋  Пенка-Тонер-Сыворотка-Крем🤍 modaily_cis ❤️"

NIZAMOFF_SPEECH = [
    (0.0, "endi telegramda tekstlarni qo'lda yozishingiz umuman shart emas. xohlagan odamingizni chatiga kirib, "
          "mikrofonni bosib gapirishni boshlaysiz."),
    (15.0, "shundoq mikrofonni yoqasiz da, gapiraverasiz. ularga yozgan audioingiz tekst bo'lib boradi."),
    (30.0, "shunga kirib pastrog'idan o'zbek tilini yuklab olishingiz kerak bo'ladi. bo'ldi, ishlayveradi."),
]


def report(caption, speech, lines, kanal="akkaunt"):
    return {"id": "r1", "kanal": kanal, "kirish_turi": "video", "dalil": {"izoh_matn": caption},
            "video": {"nutq": {"segmentlar": [{"boshlanish": t, "tugash": t + 15, "matn": s} for t, s in speech]},
                      "satrlar": [{"matn": m, "vaqtlar": ts, **({"teskari": True} if mir else {})}
                                  for m, ts, mir in lines]}}


def modaily():
    return report(MODAILY_CAPTION, MODAILY_SPEECH,
                  [("MA", [4.8], False), ("MODAILY", [25.2, 35.03, 52.73, 59.2], True), ("LONDON", [59.2], True)],
                  "asalshodieva")


class FakeLlm:
    name = "fake"

    def __init__(self, data):
        self.data, self.calls = data, 0

    def complete(self, system, user, schema):
        self.calls += 1
        return SimpleNamespace(data=self.data, usage={"input_tokens": 900, "output_tokens": 120}, model="fake",
                               cost_usd=0.0004, ms=900.0)


def kinds(n):
    return "".join(s["kod"] for s in n["belgilar"] if s["bor"])


class TestSignals(unittest.TestCase):
    def test_modaily_rules(self):
        from app.native_ad import CATEGORY, native_check

        n = native_check(modaily(), owner=["asalshodieva"])
        self.assertEqual((kinds(n), n["xulosa"], n["brend"]), ("abcd", CATEGORY, "MODAILY"))
        a = n["belgilar"][0]
        self.assertEqual([d["vaqt_s"] for d in a["dalil"]], [25.2, 35.03, 52.73, 59.2])  # frame times
        self.assertIn("teskari", a["izoh"])
        b = n["belgilar"][1]
        # the caption names it as it is ("modaily_cis"): no sounding-alike evidence then
        self.assertEqual([(d["iqtibos"], d["manba"]) for d in b["dalil"]], [("modaily", "izoh")])
        # without the caption, the ASR error "modelli" (same syllables, 77 %) is the evidence
        r = modaily()
        r["dalil"]["izoh_matn"] = "Ertalabki ritual"
        b2 = native_check(r, owner=["asalshodieva"])["belgilar"][1]
        self.assertIn(("modelli", "nutq", 15.0), [(d["iqtibos"], d["manba"], d["vaqt_s"]) for d in b2["dalil"]])
        self.assertIn("shartnoma", n["nima_qilish"])

    def test_modaily_llm_quotes_are_checked(self):
        from app.native_ad import CATEGORY, native_check

        llm = FakeLlm({"brend": "Modaily", "mahsulot": "yuz parvarishi to'plami",
                       "samara_davolari": [{"iqtibos": "tonirdan keyin yuzim qaranglar, yaxshilashib", "manba": "nutq"},
                                           {"iqtibos": "ajinlarni butunlay yo'qotadi", "manba": "nutq"}],  # invented
                       "sotiladigan_tovar": {"bor": True, "sabab": "kosmetika mahsuloti sotiladi",
                                             "iqtibos": "Пенка-Тонер-Сыворотка-Крем", "manba": "izoh"}})
        n = native_check(modaily(), owner=["asalshodieva"], backend=llm)
        self.assertEqual((kinds(n), n["xulosa"], n["manba"], llm.calls), ("abcd", CATEGORY, "llm", 1))
        c = n["belgilar"][2]
        self.assertEqual([(d["iqtibos"][:14], d["vaqt_s"]) for d in c["dalil"]], [("tonirdan keyin", 30.0)])
        self.assertIn("ajinlarni butunlay", c["izoh"])  # the invented quote is dropped, and said so
        self.assertEqual(n["belgilar"][3]["dalil"][0]["manba"], "izoh")

    def test_nizamoff_free_platform_feature_is_not(self):
        from app.native_ad import native_check

        lines = [("Mirsamad editor", [10.0, 20.0], False), ("Сегодня", [10.0, 80.0], False), ("14:05", [10.0], False)]
        r = report("", NIZAMOFF_SPEECH, lines, "n1zamoff")
        llm = FakeLlm({"brend": "Telegram", "mahsulot": "ovozli xabarni matnga aylantirish funksiyasi",
                       "samara_davolari": [{"iqtibos": "tekstlarni qo'lda yozishingiz umuman shart emas", "manba": "nutq"}],
                       "sotiladigan_tovar": {"bor": False, "sabab": "Telegram ilovasining bepul funksiyasi",
                                             "iqtibos": None, "manba": None}})
        for backend in (None, llm):
            n = native_check(r, owner=["n1zamoff", "Nizamoff | Odil Nizomov"], backend=backend)
            sig = {s["kod"]: s["bor"] for s in n["belgilar"]}
            self.assertFalse(sig["a"] or sig["d"], n)
            self.assertIsNone(n["xulosa"])

    def test_kun_uz_news_is_nothing(self):
        from app.native_ad import native_check

        r = report("Toshkentda ertaga kuchli yomg'ir kutilmoqda. Batafsil saytda.",
                   [(0.0, "assalomu alaykum, kun uz yangiliklari. ertaga poytaxtda kuchli yomg'ir yog'ishi kutilmoqda."),
                    (12.0, "gidrometeorologiya xizmati haydovchilarni ehtiyot bo'lishga chaqirdi.")],
                   [("KUN.UZ", [0.0, 5.0, 10.0], False), ("YANGILIKLAR", [0.0, 5.0], False)], "kun_uz")
        n = native_check(r, owner=["kun_uz", "Kun.uz"])
        self.assertEqual((n["soni"], n["xulosa"]), (0, None))

    def test_fewer_than_three_signals_is_nothing(self):
        from app.native_ad import native_check

        r = report("", [(0.0, "bugun do'stlarim bilan maxway ga bordik, gaplashib o'tirdik.")],
                   [("MAXWAY", [3.0, 9.0], False)], "bloger1")
        n = native_check(r, owner=["bloger1"])
        self.assertEqual(kinds(n), "ab")
        self.assertIsNone(n["xulosa"])

    def test_history_signal_f(self):
        from app.native_ad import native_check

        hist = [{"havola": "https://www.instagram.com/p/A1/", "matn": "Kechki ritual: modaily kremi"},
                {"havola": "https://www.instagram.com/p/A2/", "matn": "Bugun sayohat"}]
        n = native_check(modaily(), owner=["asalshodieva"], history=hist)
        f = n["belgilar"][5]
        self.assertEqual((f["bor"], [d["iqtibos"] for d in f["dalil"]]), (True, ["https://www.instagram.com/p/A1/"]))
        self.assertEqual(n["soni"], 5)


class TestCategoryAlert(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from app.api import create_app

        self.tmp = tempfile.TemporaryDirectory()
        app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        self.c, self.svc = TestClient(app), app.state.svc
        self.m = self.svc.get_monitor()

    def tearDown(self):
        self.tmp.cleanup()

    def likely_alert(self, post_id="1"):
        from app.native_ad import apply_to_report, native_check

        rep = self.svc.analyze_text("Ertalabki ritual: penka, toner, krem. Yuzim tiniq bo'ldi.", kirish_turi="havola",
                                    kanal="asalshodieva", dalil_extra={"manba": "kuzatuv", "platforma": "instagram"})
        apply_to_report(rep, native_check(modaily(), owner=["asalshodieva"]))
        self.svc.save(rep)
        self.assertEqual(rep["reklama_ehtimoli"], "yashirin_reklama_ehtimoli")
        post = {"platforma": "instagram", "kanal": "asalshodieva", "id": post_id, "havola": "https://x/p/1",
                "_tasnif": {"turi": "yashirin_reklama_ehtimoli", "oldingi_turi": "noaniq"}}
        return self.m._alert(post, rep, []), rep

    def test_own_count_no_level_then_payment_confirmed(self):
        aid, rep = self.likely_alert()
        q = self.m.alerts()
        self.assertEqual((q["sanoqlar"]["navbat"]["ehtimol"], q["sanoqlar"]["navbat"]["ochiq"]), (1, 0))
        self.assertEqual(len(self.m.alerts(holat="ehtimol")["bildirishnomalar"]), 1)
        self.assertEqual(len(self.m.alerts(holat="faol")["bildirishnomalar"]), 0)  # not a QIZIL/SARIQ case
        a = self.c.get(f"/api/monitoring/alerts/{aid}").json()
        self.assertEqual(a["toifa"], "yashirin_reklama_ehtimoli")
        r = self.c.post(f"/api/monitoring/alerts/{aid}/tolov", json={"tasdiqlandi": True, "izoh": "shartnoma bor"})
        self.assertEqual(r.status_code, 200, r.text)
        a = r.json()
        self.assertIsNone(a["toifa"])
        ident = [f for f in a["hisobot"]["topilmalar"] if f["qoida_id"] == "R-IDENT"]
        self.assertEqual((ident[0]["daraja"], ident[0]["moddalar"]), ("SARIQ", [18]))
        self.assertTrue(a["hisobot"]["sanksiya"])  # with a fine now
        self.assertEqual([v["versiya"] for v in a["hisobot_tarixi"]], [1, 2])
        self.assertEqual(self.c.get(f"/api/reports/{rep['id']}").status_code, 200)  # v1 kept
        nav = self.m.alerts()["sanoqlar"]["navbat"]
        self.assertEqual((nav["ehtimol"], nav["ochiq"], nav["ochiq_sariq"]), (0, 1, 1))
        audit = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text().splitlines()]
        self.assertTrue(any(x["amal"] == "tolov_tasdiqlandi" for x in audit))
        self.assertEqual(self.c.post(f"/api/monitoring/alerts/{aid}/tolov", json={"tasdiqlandi": True}).status_code, 422)

    def test_reanalysis_keeps_a_likely_hidden_ad(self):
        from unittest import mock

        aid, rep = self.likely_alert("3")
        old = json.loads((self.m.dir / "alerts" / f"{aid}.json").read_text())
        old["tasnif"].update({"reklama_beruvchi": "HliOS", "sabab": "Native integratsiya: brend HliOS"})
        self.m._save(f"alerts/{aid}.json", old)
        with mock.patch.object(self.m, "_analyze", return_value=rep):
            self.m.reanalyze_alert(aid)
        a = json.loads((self.m.dir / "alerts" / f"{aid}.json").read_text())
        self.assertEqual((a["holat"], a["toifa"]), ("yangi", "yashirin_reklama_ehtimoli"))  # YASHIL, but not cancelled
        self.assertEqual(a["tasnif"]["reklama_beruvchi"], "MODAILY")  # the card follows the new report's brand
        self.assertIn("MODAILY", a["tasnif"]["sabab"])
        self.assertNotIn("HliOS", a["tasnif"]["sabab"])

    def test_payment_not_confirmed_closes(self):
        aid, _ = self.likely_alert("2")
        a = self.c.post(f"/api/monitoring/alerts/{aid}/tolov", json={"tasdiqlandi": False}).json()
        self.assertEqual(a["holat"], "rad_etilgan")
        nav = self.m.alerts()["sanoqlar"]["navbat"]
        self.assertEqual((nav["ehtimol"], nav["ochiq"]), (0, 0))

    def test_monitor_noaniq_post_becomes_the_category(self):
        from unittest import mock

        from app.native_ad import apply_to_report, native_check

        rep = self.svc.analyze_text("Ertalabki ritual", kirish_turi="havola", kanal="asalshodieva",
                                    dalil_extra={"manba": "kuzatuv", "platforma": "instagram"})
        apply_to_report(rep, native_check(modaily(), owner=["asalshodieva"]))
        tasnif = {"turi": "noaniq", "reklama_shakli": None, "sabab": "aniq emas", "manba_turi": "bloger"}
        feed = SimpleNamespace(source=SimpleNamespace(load_media=lambda p: None), key=lambda ch: f"ig:{ch}")
        post = {"platforma": "instagram", "kanal": "asalshodieva", "id": "9", "matn": MODAILY_CAPTION, "_feed": feed}
        with mock.patch.object(self.m, "_classify", return_value=(tasnif, {})), \
                mock.patch.object(self.m, "_analyze", return_value=rep):
            counts = {k: 0 for k in ("yangi_postlar", "saralashdan_otdi", "tahlil", "bildirishnoma", "xato")}
            row = self.m._handle_post(post, {}, counts)
        self.assertEqual(row["tasnif"]["turi"], "yashirin_reklama_ehtimoli")
        self.assertTrue(row["bildirishnoma"])
        a = json.loads((self.m.dir / "alerts" / f"{row['bildirishnoma']}.json").read_text())
        self.assertEqual(a["toifa"], "yashirin_reklama_ehtimoli")

    def test_reanalyzed_noaniq_post_becomes_the_category_with_versions(self):
        from unittest import mock

        from app.native_ad import apply_to_report, native_check

        old = self.svc.analyze_text("Ertalabki ritual", kirish_turi="havola", kanal="asalshodieva",
                                    dalil_extra={"manba": "kuzatuv", "platforma": "instagram"})
        tasnif = {"turi": "noaniq", "reklama_shakli": None, "sabab": "aniq emas", "manba_turi": "bloger"}
        self.m._save_ordinary({"platforma": "instagram", "kanal": "asalshodieva", "id": "77", "havola": "https://x/p/77"},
                              tasnif, {"caption": MODAILY_CAPTION}, old)
        new = self.svc.analyze_text("Ertalabki ritual", kirish_turi="havola", kanal="asalshodieva",
                                    dalil_extra={"manba": "kuzatuv", "platforma": "instagram"})
        apply_to_report(new, native_check(modaily(), owner=["asalshodieva"]))
        self.svc.save(new)
        with mock.patch.object(self.m, "_analyze", return_value=new):
            r = self.c.post("/api/monitoring/posts/qayta-tahlil",
                            params={"platforma": "instagram", "kanal": "asalshodieva", "post_id": "77"})
        self.assertEqual(r.status_code, 200, r.text)
        out = r.json()["yangi"]
        self.assertEqual((out["versiya"], out["turi"], out["belgilar"]), (2, "yashirin_reklama_ehtimoli", 4))
        a = self.c.get(f"/api/monitoring/alerts/{out['bildirishnoma']}").json()
        self.assertEqual(a["toifa"], "yashirin_reklama_ehtimoli")
        self.assertEqual([(v["versiya"], v["hisobot_id"]) for v in a["hisobot_tarixi"]], [(1, old["id"]), (2, new["id"])])
        self.assertEqual(self.m.ordinary_posts(10, "noaniq"), [])  # left the "Noaniq" list
        audit = [json.loads(x) for x in (self.m.dir / "audit.jsonl").read_text().splitlines()]
        self.assertTrue(any(x["amal"] == "qayta_tahlil" and x["manba"] == "post/ig-asalshodieva/77" for x in audit))


NIZAMOFF_SUBTITLES = [{"matn": "Mikrofonni yoqasiz va", "vaqtlar": [8.0]}, {"matn": "ozingiznt", "vaqtlar": [8.0]},
                      {"matn": "Telegram sizni", "vaqtlar": [8.0]}, {"matn": "gapiraverasiz ularga yozgan", "vaqtlar": [16.0]}]
NIZAMOFF_SPEECH_30 = ("endi telegramda tekstlarni qo'lda yozishingiz umuman shart emas. shundoq mikrofonni yoqasiz va "
                      "gapiraverasiz ularga yozgan audioingiz tekst bo'lib boradi. endi o'zingizni")


TECNO_SPEECH = [
    (0.0, "byudjet bo'lib smartfon olayotganingizda nimalarga e'tibor bersangiz kerakligini uchta qadam bilan o'rgataman."),
    (15.0, "qo'limdagi tecno spark ellik pro mana shu uchta jihati bilan bizga mos keladi."),
    (30.0, "ikkinchisi oltmish vatli tezkor quvvatlash, atigi o'ttiz daqiqada batareyani oltmish uch foizgacha to'ldiradi."),
    (45.0, "xullas mana shu texno spark ellik pro kundalik foydalanish uchun judayam mos keladi."),
]
TECNO_LINES = [("HliOS", [13.87, 39.1], False), ("Мой телефон", [13.87, 39.1], False), ("21:12", [13.87, 39.1], False),
               ("TECNO KOS", [13.87, 39.1], False), ("Задняя камера", [13.87, 39.1], False),
               ("SPARK 50 Pro", [41.77], False)]


class TestTecno(unittest.TestCase):
    """n1zamoff, TECNO SPARK 50 Pro: the phone's interface text (HiOS, menus, clock) is not the brand; "xullas" does
    not sound like HiOS; the brand said as it is wins."""

    def test_phonetic_rule_is_strict(self):
        from app.native_ad import exact_word, sounds_like

        self.assertFalse(sounds_like("xullas", "HliOS"))  # same consonants, but 60 %
        self.assertTrue(sounds_like("modelli", "MODAILY"))  # an ASR error: same syllables, 77 %
        self.assertFalse(sounds_like("mod", "MODAILY"))  # under 4 letters
        self.assertEqual(exact_word("TECNO SPARK 50 Pro", "qo'limdagi tecno spark ellik pro"), "tecno spark")
        self.assertEqual(exact_word("MODAILY", "Krem modaily_cis"), "modaily")

    def test_tecno_is_the_brand_not_hios(self):
        from app.native_ad import brand_candidates, native_check

        r = report("Hamyonbop smartfon olayotganda nimalarga e'tibor berish kerak? tecnouzbekistan", TECNO_SPEECH,
                   TECNO_LINES, "n1zamoff")
        names = [c["nomi"] for c in brand_candidates({"caption": "", "speech": TECNO_SPEECH,
                                                      "lines": [{"matn": m, "vaqtlar": t} for m, t, _ in TECNO_LINES]},
                                                     ["n1zamoff"])]
        self.assertNotIn("HliOS", names)
        self.assertNotIn("Мой телефон", names)
        llm = FakeLlm({"brend": "TECNO", "mahsulot": "TECNO SPARK 50 Pro",
                       "samara_davolari": [{"iqtibos": "atigi o'ttiz daqiqada batareyani oltmish uch foizgacha to'ldiradi",
                                            "manba": "nutq"}],
                       "sotiladigan_tovar": {"bor": True, "sabab": "smartfon", "iqtibos": "tecno spark ellik pro",
                                             "manba": "nutq"}})
        for backend in (None, llm):
            n = native_check(r, owner=["n1zamoff", "Nizamoff | Odil Nizomov"], backend=backend)
            sig = {s["kod"]: s for s in n["belgilar"]}
            self.assertIn("TECNO", (n["brend"] or "").upper(), n)
            b = [(d["iqtibos"], d["manba"]) for d in sig["b"]["dalil"]]
            self.assertTrue(b and all("tecno" in q for q, _ in b), b)  # said as it is; no "xullas"
            self.assertNotIn("xullas", str(b))
            if backend:
                self.assertEqual([d["vaqt_s"] for d in sig["a"]["dalil"]], [13.87, 39.1, 41.77])  # TECNO + SPARK 50 Pro
                self.assertTrue(sig["a"]["bor"] and sig["c"]["bor"] and sig["d"]["bor"])

    def test_category_is_electronics(self):
        from app.rules import get_engine

        res = get_engine().analyze(" ".join(t for _, t in TECNO_SPEECH) + " Hamyonbop smartfon", force=True)
        self.assertEqual(res.primary_category, "elektronika")
        res = get_engine().analyze("Chevrolet Spark 2019 sotiladi, probeg 80 ming km, narxi 7500$", force=True)
        self.assertEqual(res.primary_category, "kochmas_mulk_avto")


class TestCheapCheck(unittest.TestCase):
    """The "oddiy" gate without the LLM: >= 2 of a, b, d, e -> the full analysis."""

    def test_modaily_goes_to_analysis(self):
        from app.native_ad import cheap_signals

        c = cheap_signals(MODAILY_CAPTION, [{"matn": "MODAILY", "vaqtlar": [25.2], "teskari": True}],
                          " ".join(t for _, t in MODAILY_SPEECH[:2]), ["asalshodieva"])
        self.assertEqual({k for k, v in c["belgilar"].items() if v["bor"]}, {"a", "b", "d"})
        self.assertEqual((c["brend"], c["toifa"]), ("MODAILY", ["kosmetika"]))

    def test_nizamoff_subtitles_are_not_a_brand(self):
        from app.native_ad import cheap_signals, has_subtitles

        self.assertTrue(has_subtitles(NIZAMOFF_SUBTITLES, NIZAMOFF_SPEECH_30))
        c = cheap_signals("", NIZAMOFF_SUBTITLES, NIZAMOFF_SPEECH_30, ["n1zamoff"])
        self.assertEqual(c["soni"], 0, c)

    def test_kun_uz_and_a_topic_hashtag(self):
        from app.native_ad import cheap_signals

        c = cheap_signals("Toshkentda ertaga kuchli yomg'ir kutilmoqda.", [{"matn": "KUN.UZ", "vaqtlar": [1.0]}],
                          "kun uz yangiliklari. gidrometeorologiya xizmati ogohlantirdi", ["kun_uz", "Kun.uz"])
        self.assertEqual(c["soni"], 0)
        c = cheap_signals("No bullets. Just pixels #videography #filmmaking", [], "", ["n1zamoff"])
        self.assertEqual(c["soni"], 0)  # a topic hashtag is neither a brand tag (e) nor a named brand (b)


class FakeVision(FakeLlm):
    vision = True

    def __init__(self, data, frames):
        super().__init__(data)
        self.frames, self.images = frames, 0

    def complete(self, system, user, schema):
        if "kadrlar" in schema["properties"]:
            self.images = sum(1 for b in user if b.get("type") == "image")
            return SimpleNamespace(data={"kadrlar": self.frames}, usage={"input_tokens": 2000, "output_tokens": 300},
                                   model="fake", cost_usd=0.001, ms=3000.0)
        return super().complete(system, user, schema)


class TestVision(unittest.TestCase):
    def setUp(self):
        from PIL import Image

        self.tmp = tempfile.TemporaryDirectory()
        self.frames = []
        for i, t in enumerate((0.0, 25.2, 35.03, 59.2)):
            path = Path(self.tmp.name) / f"{i}.jpg"
            Image.new("RGB", (64, 112), (200, 30, 30)).save(path)
            self.frames.append((t, str(path)))

    def tearDown(self):
        self.tmp.cleanup()

    def llm(self):
        return {"brend": "Modaily", "mahsulot": "teri parvarishi", "samara_davolari": [],
                "sotiladigan_tovar": {"bor": True, "sabab": "kosmetika", "iqtibos": None, "manba": None}}

    def test_vision_adds_frames_to_a_and_ignores_invented_times(self):
        from app.native_ad import native_check

        v = FakeVision(self.llm(), [{"vaqt_s": 25.2, "mahsulot_korinadi": True, "mahsulot": "qizil sumka", "yaqin_plan": True},
                                    {"vaqt_s": 35.0, "mahsulot_korinadi": True, "mahsulot": "flakon", "yaqin_plan": False},
                                    {"vaqt_s": 77.0, "mahsulot_korinadi": True, "mahsulot": "uydirma", "yaqin_plan": True},
                                    {"vaqt_s": 0.0, "mahsulot_korinadi": False, "mahsulot": None, "yaqin_plan": False}])
        n = native_check(modaily(), owner=["asalshodieva"], backend=v, frames=self.frames)
        a = n["belgilar"][0]
        vis = [(d["vaqt_s"], d["iqtibos"]) for d in a["dalil"] if d["manba"] == "vision"]
        self.assertEqual(vis, [(25.2, "qizil sumka (yaqin plan)"), (35.03, "flakon")])  # 77 s was never sent
        self.assertEqual((v.images, n["vision"]["narx_usd"]), (4, 0.001))

    def test_product_without_text_still_gives_a(self):
        """No brand name on screen at all: the product seen in 2 frames (vision) + the brand said -> a."""
        from app.native_ad import native_check

        r = modaily()
        r["video"]["satrlar"] = []
        v = FakeVision(self.llm(), [{"vaqt_s": 25.2, "mahsulot_korinadi": True, "mahsulot": "sumka", "yaqin_plan": False},
                                    {"vaqt_s": 59.2, "mahsulot_korinadi": True, "mahsulot": "flakon", "yaqin_plan": False}])
        n = native_check(r, owner=["asalshodieva"], backend=v, frames=self.frames)
        self.assertTrue(n["belgilar"][0]["bor"])
        self.assertEqual({d["manba"] for d in n["belgilar"][0]["dalil"]}, {"vision"})
        self.assertIn("a", "".join(s["kod"] for s in n["belgilar"] if s["bor"]))


class TestMonitorPath(unittest.TestCase):
    """An "oddiy" post through the monitor: the cheap check sends MODAILY to the analysis (-> the category); Nizamoff
    stays "oddiy" and is not analysed."""

    setUp = TestCategoryAlert.setUp
    tearDown = TestCategoryAlert.tearDown

    def run_post(self, post, lines, rep=None):
        from unittest import mock

        tasnif = {"turi": "oddiy", "reklama_shakli": None, "sabab": "shaxsiy kontent", "manba_turi": "bloger"}
        feed = SimpleNamespace(source=SimpleNamespace(load_media=lambda p: None), key=lambda ch: f"ig:{ch}")
        post = {**post, "_feed": feed, "video": b"x", "video_bor": True}
        with mock.patch("app.post_turi.classify", return_value=dict(tasnif)), \
                mock.patch.object(self.m, "_cover_ocr", return_value=""), \
                mock.patch.object(self.m, "_first_seconds_transcript", return_value=post.pop("_speech")), \
                mock.patch.object(self.m, "_screen_lines", return_value=lines), \
                mock.patch.object(self.m, "_analyze", return_value=rep) as analyze:
            counts = {k: 0 for k in ("yangi_postlar", "saralashdan_otdi", "tahlil", "bildirishnoma", "xato")}
            return self.m._handle_post(post, {}, counts), analyze.call_count

    def test_modaily_oddiy_becomes_the_category(self):
        from app.native_ad import apply_to_report, native_check

        rep = self.svc.analyze_text("Ertalabki ritual", kirish_turi="havola", kanal="asalshodieva",
                                    dalil_extra={"manba": "kuzatuv", "platforma": "instagram"})
        apply_to_report(rep, native_check(modaily(), owner=["asalshodieva"]))
        row, analysed = self.run_post({"platforma": "instagram", "kanal": "asalshodieva", "id": "5", "matn": MODAILY_CAPTION,
                                       "_speech": " ".join(t for _, t in MODAILY_SPEECH[:2])},
                                      [{"matn": "MODAILY", "vaqtlar": [25.2], "teskari": True}], rep)
        self.assertEqual((row["tasnif"]["turi"], analysed), ("yashirin_reklama_ehtimoli", 1))
        self.assertEqual(row["tasnif"]["arzon_tekshiruv"]["soni"], 3)
        self.assertTrue(row["bildirishnoma"])

    def test_nizamoff_stays_oddiy_not_analysed(self):
        row, analysed = self.run_post({"platforma": "instagram", "kanal": "n1zamoff", "id": "6", "matn": "",
                                       "_speech": NIZAMOFF_SPEECH_30}, NIZAMOFF_SUBTITLES)
        self.assertEqual((row["tasnif"]["turi"], analysed, row["bildirishnoma"] if "bildirishnoma" in row else None),
                         ("oddiy", 0, None))
        self.assertEqual(row["tasnif"]["arzon_tekshiruv"]["soni"], 0)


if __name__ == "__main__":
    unittest.main()
