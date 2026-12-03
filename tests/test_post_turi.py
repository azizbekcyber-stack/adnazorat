"""Post type (app/post_turi.py): signals, LLM answer checks, R-IDENT only for unmarked sponsorship on a blogger."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class FakeBackend:
    name, label, model = "fake", "Fake", "fake-1"

    def __init__(self, data=None, error=None):
        self.data, self.error, self.calls = data, error, []

    def complete(self, system, user, schema):
        from app.llm import LLMError, LLMReply

        self.calls.append((system, user, schema))
        if self.error:
            raise LLMError(self.error)
        return LLMReply(self.data, self.model, {"input_tokens": 500, "output_tokens": 80}, 0.0001, 900.0, 1)


def answer(**kw):
    base = {"turi": "reklama", "reklama_shakli": "oz_mahsuloti", "reklama_beruvchi": "Alif Shop", "belgi_bor": False,
            "dalil": [], "sabab": "Do'kon o'z mahsulotini narx bilan reklama qilmoqda.", "ishonch": 0.9}
    base.update(kw)
    return base


AD = "11.11 aksiyasi! Smartfonlar 20% chegirma bilan, buyurtma: alifshop ilovasida. Narxi 2 499 000 so'm"


class TestSignals(unittest.TestCase):
    def test_every_signal_with_its_quote(self):
        from app.post_turi import signals

        s = signals("iPhone narxi 12 500 000 so'm, promokod KUZ30, -20% chegirma. Buyurtma: +998 90 123 45 67 "
                    "@mega_shop #reklama", own=["mega"])
        got = {(x["belgi"], x["iqtibos"]) for x in s}
        for pair in [("narx", "12 500 000 so'm"), ("promokod", "promokod"), ("chegirma", "-20%"),
                     ("buyurtma", "Buyurtma"), ("telefon", "+998 90 123 45 67"), ("belgilash", "@mega_shop"),
                     ("reklama_heshteg", "#reklama")]:
            self.assertIn(pair, got)

    def test_russian_link_in_profile_and_own_mention(self):
        from app.post_turi import signals

        s = signals("Скидка 30%! Ссылка в профиле. Ещё у @alifshop.uz #реклама", own=["alifshop.uz"])
        names = [x["belgi"] for x in s]
        self.assertIn("chegirma", names)
        self.assertIn("havola", names)  # "Ссылка в профиле"
        self.assertIn("reklama_heshteg", names)
        self.assertNotIn("belgilash", names)  # the account itself
        self.assertEqual(names.count("havola"), 1)  # @alifshop.uz is a mention, not a link

    def test_rules_without_llm(self):
        from app.post_turi import classify

        self.assertEqual(classify(None, "bloger", AD)["turi"], "reklama")
        self.assertEqual(classify(None, "bloger", "Ertaga bizda konsert, @dostim bilan")["turi"], "noaniq")
        r = classify(None, "bloger", "Tug'ilgan kuningiz bilan, onajon!")
        self.assertEqual((r["turi"], r["manba"]), ("oddiy", "qoidalar"))
        self.assertIsNone(classify(None, "bloger", AD)["reklama_shakli"])  # unknown without the LLM: no R-IDENT
        self.assertEqual(classify(None, "brend", AD)["reklama_shakli"], "oz_mahsuloti")


class TestLlmAnswer(unittest.TestCase):
    def test_valid_answer_with_real_quotes(self):
        from app.post_turi import PROMPT, classify

        b = FakeBackend(answer(dalil=["20% chegirma", "Narxi 2 499 000 so'm"]))
        r = classify(b, "brend", AD, ocr_text="11.11 Qaynoq narxlar", transcript="kelib qoling")
        self.assertEqual((r["turi"], r["reklama_shakli"], r["manba"]), ("reklama", "oz_mahsuloti", "llm"))
        system, user, schema = b.calls[0]
        self.assertEqual(system, PROMPT)
        for part in ("<manba_turi>brend", "11.11 Qaynoq narxlar", "kelib qoling", "- chegirma:"):
            self.assertIn(part, user)
        self.assertEqual(schema["required"][0], "turi")

    def test_invented_quote_makes_it_noaniq(self):
        from app.post_turi import classify

        r = classify(FakeBackend(answer(dalil=["20% chegirma", "100% kafolat beramiz"])), "bloger", AD)
        self.assertEqual((r["turi"], r["llm_turi"]), ("noaniq", "reklama"))
        self.assertIn("100% kafolat", r["muammolar"][0])
        self.assertIn("tekshiruvdan o'tmadi", r["sabab"])

    def test_reklama_without_evidence_is_noaniq(self):
        from app.post_turi import classify

        self.assertEqual(classify(FakeBackend(answer(dalil=[])), "bloger", AD)["turi"], "noaniq")

    def test_brand_account_noaniq_is_its_own_ad(self):
        """A brand's own account: a "noaniq" answer -> reklama / oz_mahsuloti; the model's answer is kept."""
        from app.post_turi import classify

        r = classify(FakeBackend(answer(turi="noaniq", reklama_shakli=None, dalil=[])), "brend", AD)
        self.assertEqual((r["turi"], r["reklama_shakli"], r["brend_qoidasi"]), ("reklama", "oz_mahsuloti", True))
        self.assertEqual(r["llm_asl"]["turi"], "noaniq")
        self.assertIn("Brendning o'z akkaunti", r["sabab"])
        r = classify(FakeBackend(answer(turi="noaniq", reklama_shakli=None, dalil=[])), "bloger", AD)
        self.assertEqual(r["turi"], "noaniq")  # a blogger: unchanged
        self.assertEqual(classify(None, "brend", "Bugun ob-havo yaxshi")["turi"], "oddiy")  # oddiy stays oddiy

    def test_broken_json_and_wrong_fields(self):
        from app.post_turi import classify

        r = classify(FakeBackend(error="LLM javobi olinmadi: Expecting value: line 1 column 1"), "bloger", AD)
        self.assertEqual(r["turi"], "noaniq")
        self.assertIn("Expecting value", r["llm"]["xato"])
        for bad in ({"turi": "reklamaa"}, ["reklama"], answer(reklama_shakli="banner"), answer(belgi_bor="ha"),
                    answer(ishonch="yuqori"), answer(dalil="20% chegirma")):
            self.assertEqual(classify(FakeBackend(bad), "bloger", AD)["turi"], "noaniq", bad)

    def test_ad_hashtag_overrules_the_llm(self):
        from app.post_turi import classify

        r = classify(FakeBackend(answer(reklama_shakli="homiylik_integratsiya", belgi_bor=False,
                                        dalil=["20% chegirma"])), "bloger", AD + " #reklama")
        self.assertTrue(r["belgi_bor"])

    def test_oddiy_drops_the_form(self):
        from app.post_turi import classify

        r = classify(FakeBackend(answer(turi="oddiy", reklama_shakli="oz_mahsuloti", dalil=[])), "bloger", "Salom")
        self.assertEqual((r["turi"], r["reklama_shakli"]), ("oddiy", None))


class TestIdentRule(unittest.TestCase):
    def test_matrix(self):
        from app.post_turi import ident_applies

        t = {"turi": "reklama", "reklama_shakli": "homiylik_integratsiya", "belgi_bor": False,
             "tijoriy_dalil": ["promokod NIZ10"]}
        self.assertTrue(ident_applies("bloger", t))
        self.assertTrue(ident_applies("ommaviy_kanal", {**t, "reklama_shakli": "hamkorlik_havola"}))
        self.assertFalse(ident_applies("brend", t))  # a brand account
        self.assertFalse(ident_applies("bloger", {**t, "belgi_bor": True}))  # marked
        self.assertFalse(ident_applies("bloger", {**t, "reklama_shakli": "oz_mahsuloti"}))  # blogger's own product
        self.assertFalse(ident_applies("bloger", {**t, "reklama_shakli": None}))
        self.assertFalse(ident_applies("bloger", {**t, "turi": "oddiy"}))
        self.assertFalse(ident_applies("bloger", {**t, "turi": "noaniq"}))  # noaniq: never an accusation
        self.assertFalse(ident_applies("bloger", {**t, "tijoriy_dalil": []}))  # no commercial evidence
        self.assertIsNone(ident_applies("bloger", None))  # manual upload: the old rule


class Base(unittest.TestCase):
    def setUp(self):
        from app.api import create_app

        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        self.svc = self.app.state.svc

    def tearDown(self):
        self.tmp.cleanup()


class TestIdentInAnalysis(Base):
    TEXT = "Yangi iPhone 16 Pro Max — narxi 14 990 000 so'm. Buyurtma: +998 90 123 45 67"

    def ids(self, rep):
        return {f["qoida_id"] for f in rep["topilmalar"]}

    def test_rules_r_ident_removed_when_the_classification_says_no(self):
        self.assertIn("R-IDENT", self.ids(self.svc.analyze_text(self.TEXT, manba_turi="bloger")))  # rules alone
        rep = self.svc.analyze_text(self.TEXT, manba_turi="bloger", ident=False)
        self.assertNotIn("R-IDENT", self.ids(rep))
        self.assertIn("qo'llanmadi", rep["dalil"]["ident_izoh"])

    def test_r_ident_added_for_an_unmarked_sponsorship(self):
        rep = self.svc.analyze_text(self.TEXT, ident=True, reklama_beruvchi="TechnoShop")
        f = next(f for f in rep["topilmalar"] if f["qoida_id"] == "R-IDENT")
        self.assertEqual(f["moddalar"], [18])
        self.assertIn("TechnoShop", f["izoh"])


class TestMonitorFlow(Base):
    """The monitor: classification -> analysis or the ordinary list; the alifshop case (brand, own product)."""

    def monitor(self, turi="bloger", kanal="alifshop.uz"):
        from app.monitoring import Monitor

        m = Monitor(self.svc, Path(self.tmp.name) / "api" / "monitoring",
                    platform_sources={"telegram": None, "instagram": None})
        m.registry.add("instagram", kanal, None, "test", turi=turi)
        return m

    def post(self, text, kanal="alifshop.uz", pid="p1"):
        return {"platforma": "instagram", "kanal": kanal, "id": pid, "matn": text, "sana": "2026-11-11T06:31:05+0000",
                "havola": f"https://www.instagram.com/p/{pid}/", "material_turi": "post"}

    def run_post(self, m, post, backend):
        from app.monitoring import Feed

        class NoMedia:
            name = "test"

            def load_media(self, post):
                pass

        counts = {k: 0 for k in ("yangi_postlar", "saralashdan_otdi", "tahlil", "bildirishnoma", "xato")}
        post["_feed"] = Feed("instagram", NoMedia(), [post["kanal"]])
        with mock.patch.object(m, "_llm_backend", return_value=backend):
            m._handle(post, {}, counts)
        rows = [json.loads(x) for x in (m.dir / "postlar.jsonl").read_text(encoding="utf-8").splitlines()]
        return counts, rows[-1]

    def test_alifshop_brand_own_product_has_no_r_ident(self):
        m = self.monitor("brend")
        text = AD + " Reklama emas, o'z do'konimiz."  # no marker needed on the brand's own page
        b = FakeBackend(answer(dalil=["20% chegirma"], belgi_bor=False))
        with mock.patch.object(self.svc, "analyze_text", wraps=self.svc.analyze_text) as spy:
            counts, row = self.run_post(m, self.post(text), b)
        self.assertEqual(row["tasnif"]["turi"], "reklama")
        self.assertIs(spy.call_args.kwargs["ident"], False)
        rep = self.svc.load(row["hisobot"])
        self.assertNotIn("R-IDENT", {f["qoida_id"] for f in rep["topilmalar"]})

    def test_blogger_unmarked_sponsorship_gets_r_ident(self):
        m = self.monitor("bloger", "n1zamoff")
        text = "Do'stlar, @mega_shop da iPhone narxi 12 500 000 so'm, mening promokodim NIZ10"
        b = FakeBackend(answer(reklama_shakli="homiylik_integratsiya", reklama_beruvchi="Mega Shop",
                               dalil=["iPhone narxi 12 500 000 so'm", "promokodim NIZ10"]))
        counts, row = self.run_post(m, self.post(text, "n1zamoff"), b)
        rep = self.svc.load(row["hisobot"])
        self.assertIn("R-IDENT", {f["qoida_id"] for f in rep["topilmalar"]})
        self.assertEqual(counts["bildirishnoma"], 1)
        alert = m.alerts()["bildirishnomalar"][0]
        self.assertEqual((alert["tasnif"]["turi"], alert["tasnif"]["reklama_shakli"]), ("reklama", "homiylik_integratsiya"))

    def test_free_feature_and_subscribe_call_is_no_alert(self):
        """Nizamoff reels: a blogger shows a free Telegram feature and asks to subscribe. The LLM calls it a
        sponsorship, but there is no commercial evidence -> noaniq, analysed, no alert, no R-IDENT."""
        m = self.monitor("bloger", "n1zamoff")
        text = ("Telegramda yangi bepul funksiya: ovozli xabar matnga aylanadi. Telegram premium shart emas. "
                "Videoni do'stlaringizga yuboring, obuna bo'ling, like bosing!")
        b = FakeBackend(answer(reklama_shakli="homiylik_integratsiya", reklama_beruvchi="Telegram",
                               dalil=["Telegramda yangi bepul funksiya", "obuna bo'ling"]))
        counts, row = self.run_post(m, self.post(text, "n1zamoff"), b)
        self.assertEqual((row["tasnif"]["turi"], row["tasnif"]["llm_turi"]), ("noaniq", "reklama"))
        self.assertEqual(row["tasnif"]["tijoriy_dalil"], [])
        self.assertIn("Tijoriy manfaat dalili yo'q", row["tasnif"]["sabab"])
        self.assertEqual((counts["bildirishnoma"], counts["tahlil"], counts.get("noaniq")), (0, 1, 1))
        self.assertEqual(m.alerts()["jami"], 0)
        rep = self.svc.load(row["hisobot"])
        self.assertNotIn("R-IDENT", {f["qoida_id"] for f in rep["topilmalar"]})
        noaniq = m.ordinary_posts(turi="noaniq")
        self.assertEqual((noaniq[0]["post_id"], noaniq[0]["hisobot"]["id"]), ("p1", rep["id"]))
        self.assertEqual(m.ordinary_posts(turi="oddiy"), [])
        # the inspector says it is an ad: the alert comes from the existing report (only if QIZIL/SARIQ)
        r = m.set_post_type("instagram", "n1zamoff", "p1", "reklama", "Inspektor")
        self.assertFalse(r["tahlil"])  # no second analysis
        self.assertEqual(m.ordinary_posts(turi="noaniq")[0]["qayta_tahlil"]["hisobot"], rep["id"])

    def test_brand_own_post_without_price_stays_reklama(self):
        from app.post_turi import classify

        r = classify(FakeBackend(answer(dalil=["sovuq qotadigan do'stingizga"])), "brend",
                     "Doim sovuq qotadigan do'stingizga yuborib qo'ying")
        self.assertEqual(r["turi"], "reklama")  # a brand's own account is commercial by itself

    def test_ordinary_post_is_not_analysed_and_inspector_can_mark_it(self):
        import time

        m = self.monitor("bloger", "n1zamoff")
        b = FakeBackend(answer(turi="oddiy", reklama_shakli=None, reklama_beruvchi=None, dalil=[],
                               sabab="Shaxsiy tabrik, mahsulot yo'q."))
        with mock.patch.object(self.svc, "analyze_text") as spy:
            counts, row = self.run_post(m, self.post("Ertaga Toshkentda narxi 50 000 so'm konsert!", "n1zamoff"), b)
            spy.assert_not_called()
        self.assertEqual((counts.get("oddiy"), row["hisobot"], row["saralash"]["otdi"]), (1, None, False))
        lst = m.ordinary_posts()
        self.assertEqual((lst[0]["post_id"], lst[0]["tasnif"]["sabab"]), ("p1", "Shaxsiy tabrik, mahsulot yo'q."))
        self.assertIn("narxi 50 000", lst[0]["kirish"]["caption"])

        r = m.set_post_type("instagram", "n1zamoff", "p1", "reklama", "Inspektor", "127.0.0.1", "narx bor")
        self.assertEqual((r["oldingi"], r["yangi"], r["tahlil"]), ("oddiy", "reklama", True))
        fix = [json.loads(x) for x in (m.dir / "tur_tuzatishlar.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((fix[0]["model_turi"], fix[0]["inspektor_turi"], fix[0]["kim"]), ("oddiy", "reklama", "Inspektor"))
        audit = [json.loads(x) for x in (m.dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(audit[-1]["amal"], "post_turi_ozgartirildi")
        for _ in range(100):  # the background analysis of the stored text
            rec = m.ordinary_posts()[0]
            if rec.get("qayta_tahlil"):
                break
            time.sleep(0.05)
        self.assertEqual(rec["inspektor_turi"], "reklama")
        self.assertTrue(self.svc.load(rec["qayta_tahlil"]["hisobot"]))
        with self.assertRaises(ValueError):
            m.set_post_type("instagram", "n1zamoff", "yoq", "reklama", "x")

    def test_api_type_change_and_ordinary_list(self):
        from fastapi.testclient import TestClient

        m = self.monitor("bloger", "n1zamoff")
        self.svc.monitor = m
        self.run_post(m, self.post("Salom do'stlar!", "n1zamoff"), FakeBackend(answer(
            turi="oddiy", reklama_shakli=None, dalil=[], sabab="Salomlashish.")))
        c = TestClient(self.app)
        lst = c.get("/api/monitoring/posts?turi=oddiy").json()
        self.assertEqual((len(lst), lst[0]["manba"]["platforma"]), (1, "instagram"))
        r = c.post("/api/monitoring/posts/turi", json={"platforma": "instagram", "kanal": "n1zamoff", "post_id": "p1",
                                                       "turi": "oddiy"})
        self.assertEqual((r.status_code, r.json()["tahlil"]), (200, False))
        self.assertEqual(c.post("/api/monitoring/posts/turi", json={"platforma": "instagram", "kanal": "n1zamoff",
                                                                    "post_id": "x", "turi": "oddiy"}).status_code, 404)
        self.assertEqual(c.post("/api/monitoring/posts/turi", json={"platforma": "instagram", "kanal": "n1zamoff",
                                                                    "post_id": "p1", "turi": "noaniq"}).status_code, 422)
        # the source type in the registry, through the API
        r = c.patch("/api/monitoring/sources/ig-n1zamoff", json={"turi": "brend"})
        self.assertEqual(r.json()["manba"]["turi"], "brend")
        self.assertEqual(c.patch("/api/monitoring/sources/ig-n1zamoff", json={"turi": "kanal"}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
