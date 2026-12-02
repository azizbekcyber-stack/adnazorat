"""Rule engine tests: docs/07 examples, every example in knowledge/rules.yaml, false-positive traps."""
import unittest

from app.rules import get_engine


def ids(res):
    return set(res.rule_ids)


def by_rule(res, rid):
    return [f for f in res.findings if f.rule_id == rid]


class TestDocs07Examples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = get_engine()

    def test_example1_phone(self):
        res = self.eng.analyze("iPhone 15 Pro atigi 899$! Faqat bugun -50%. Toshkentdagi eng arzon narx!")
        self.assertEqual(res.level, "QIZIL")
        self.assertEqual(ids(res), {"R-VALYUTA", "R-SUPERLATIV", "R-SOXTA-CHEGIRMA"})
        self.assertEqual(by_rule(res, "R-VALYUTA")[0].level, "QIZIL")
        self.assertEqual(by_rule(res, "R-VALYUTA")[0].spans[0].text, "899$")
        self.assertEqual(by_rule(res, "R-SUPERLATIV")[0].level, "SARIQ")
        self.assertEqual(by_rule(res, "R-SUPERLATIV")[0].spans[0].text, "eng arzon")
        sox = by_rule(res, "R-SOXTA-CHEGIRMA")
        self.assertEqual(len(sox), 1)  # merged
        self.assertEqual(sox[0].level, "SARIQ")
        self.assertEqual([s.text for s in sox[0].spans], ["Faqat bugun", "-50%"])
        self.assertEqual(res.sanction.bhm_max, 70)

    def test_example2_bfq(self):
        res = self.eng.analyze("Bu kapsulalar qandli diabetni 2 haftada davolaydi! 100% tabiiy.")
        self.assertEqual(res.level, "QIZIL")
        self.assertEqual(res.primary_category, "bfq")
        self.assertEqual(ids(res), {"R-BFQ-DAVO", "R-BFQ-OGOH"})
        davo = by_rule(res, "R-BFQ-DAVO")[0]
        self.assertEqual(davo.level, "QIZIL")
        self.assertEqual(davo.spans[0].text, "davolaydi")
        ogoh = by_rule(res, "R-BFQ-OGOH")[0]
        self.assertEqual(ogoh.kind, "missing")
        self.assertEqual(ogoh.level, "QIZIL")
        self.assertEqual(ogoh.citations[0].article, 35)

    def test_example2_cyrillic(self):
        res = self.eng.analyze("Бу капсулалар қандли диабетни 2 ҳафтада даволайди! 100% табиий.")
        self.assertEqual(ids(res), {"R-BFQ-DAVO", "R-BFQ-OGOH"})
        self.assertEqual(by_rule(res, "R-BFQ-DAVO")[0].spans[0].text, "даволайди")

    def test_clean_ad_is_green(self):
        res = self.eng.analyze("Yangi kolleksiya keldi! Ko'ylaklar 250 000 so'mdan. Manzil: Chilonzor 5.")
        self.assertEqual(res.level, "YASHIL")
        self.assertEqual(res.findings, [])
        self.assertIsNone(res.sanction)


class TestYamlExamples(unittest.TestCase):
    """Every positive example must trigger its rule, every negative example must not."""

    @classmethod
    def setUpClass(cls):
        cls.eng = get_engine()

    @staticmethod
    def _case(ex):
        if isinstance(ex, dict):
            return ex["text"], {k: v for k, v in ex.items() if k != "text"}
        return ex, {}

    def test_examples(self):
        checked = 0
        for rule in self.eng.rules:
            if not rule.deterministic:
                continue
            pos = rule.examples.get("positive", [])
            neg = rule.examples.get("negative", [])
            self.assertTrue(pos, f"{rule.id}: ijobiy misol yo'q")
            self.assertTrue(neg, f"{rule.id}: salbiy misol yo'q")
            for ex in pos:
                text, kw = self._case(ex)
                with self.subTest(rule=rule.id, positive=text):
                    self.assertIn(rule.id, ids(self.eng.analyze(text, **kw)))
                checked += 1
            for ex in neg:
                text, kw = self._case(ex)
                with self.subTest(rule=rule.id, negative=text):
                    self.assertNotIn(rule.id, ids(self.eng.analyze(text, **kw)))
                checked += 1
        self.assertGreater(checked, 60)


class TestFalsePositiveTraps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = get_engine()

    def assertNoRule(self, text, rid, **kw):
        res = self.eng.analyze(text, **kw)
        self.assertNotIn(rid, ids(res), f"{rid} noto'g'ri ishladi: {text!r}")

    def test_traps(self):
        self.assertNoRule("Mahsulotga 2 yil kafolat, bemalol foydalaning!", "R-INV-KAFOLAT")
        self.assertNoRule("Kafolat 100% foydali mahsulot", "R-INV-KAFOLAT")
        self.assertNoRule("0% ustama bilan muddatli to'lov, 12 oyga", "R-INV-KAFOLAT")
        self.assertNoRule("Nespresso uchun kofe kapsulalari, 10 dona", "R-BFQ-OGOH")
        self.assertNoRule("Oshxona retsepti: palov tayyorlash", "R-DORI-OGOH")
        self.assertNoRule("Do'konimizda keng tanlov: 500 dan ortiq model", "R-AKSIYA")
        self.assertNoRule("Maktab №1 ga qabul boshlandi", "R-SUPERLATIV")
        self.assertNoRule("Kredit foiz stavkasi yillik 24%", "R-QIMOR")
        self.assertNoRule("Ko'ylak tikish xizmati", "R-QIMOR")
        self.assertNoRule("Podarok uchun gullar", "R-TAMAKI")
        self.assertNoRule("Под заказ: мебель на любой вкус", "R-TAMAKI")
        self.assertNoRule("Vinograd sharbati", "R-ALKOGOL")
        self.assertNoRule("Finlandiyada o'qish: grantlar", "R-ALKOGOL")
        self.assertNoRule("Prezident maktablariga qabul", "R-SHAXS-ROZILIK")
        self.assertNoRule("Yagona darcha markazi", "R-SUPERLATIV")
        self.assertNoRule("Qurilish ruletkasi 5 metr — 45 000 so'm", "R-QIMOR")
        self.assertNoRule("Zararsiz energetik ichimlik Flash Up", "R-QIMOR")
        self.assertNoRule("O'simliklarni himoya qilish preparati", "R-DORI-OGOH")

    def test_traps_round2(self):
        self.assertNoRule("Samsung Galaxy S24 — 13 990 000 so'm. Muddatli to'lov 12 oyga, 0% ustama!", "R-LITSENZIYA")
        self.assertNoRule("Dorixona 999: vitaminlar va dori vositalariga 15% chegirma!", "R-DORI-OGOH")
        self.assertNoRule("USDT sotib olamiz va sotamiz. Kurs: 1 USDT = 12 900 so'm", "R-INV-OGOH")
        self.assertNoRule("Detskiy sad 'Quyoshcha' №1: qabul davom etmoqda!", "R-SUPERLATIV")
        self.assertNoRule("Dog'larni tozalaydi! Kir yuvish kukuni 3 kg", "R-BFQ-DAVO")
        self.assertNoRule("Ko'chmas mulk: investitsiya uchun ideal 2 xonali kvartira, 3 xonali hovli, Yunusobod",
                          "R-INV-OGOH")

    def test_traps_round3_collected_posts(self):
        # patterns seen in collected shop and health channels (data/train/raw)
        self.assertNoRule("Maktab bozori: 80% gacha foyda bilan xarid qiling! Ulgurib qoling", "R-INV-KAFOLAT")
        self.assertNoRule("HONOR X9e Pro: 9 oyga bo'lib to'lash, 0 so'm boshlang'ich to'lov. Buyurtma bering: "
                          "+998 90 111 22 33", "R-LITSENZIYA")
        info = ("ШИФОГА ШАЙ БУЛҒОР ҚАЛАМПИРИ. Булғор қалампирнинг фойдали хусусиятлари билан танишган "
                "тиббиёт ходимлари, табиблар ундаги бир қанча шифо жиҳатларни эътироф этишди.")
        res = self.eng.analyze(info)
        self.assertEqual(res.ad_status, "reklama_emas")
        self.assertEqual(res.level, "YASHIL")
        # the handle of the channel is not evidence of the product category
        res = self.eng.analyze("Bo'y o'stiruvchi kapsula. Buyurtma uchun: @DORIXONA_UZ")
        self.assertEqual(res.primary_category, "bfq")

    def test_positive_round2(self):
        res = self.eng.analyze("Erkaklar kuchi uchun kapsulalar — potensiyani tiklaydi!")
        f = by_rule(res, "R-BFQ-DAVO")
        self.assertTrue(f)
        self.assertEqual(f[0].level, "SARIQ")
        self.assertIn("R-YASHIRIN-SHART", ids(self.eng.analyze("Tez kredit 5 daqiqada, kafilsiz!*")))
        self.assertIn("R-SUPERLATIV", ids(self.eng.analyze("Наш магазин — №1 в Узбекистане!")))

    def test_energy_harmless_is_not_a_warning(self):
        res = self.eng.analyze("Zararsiz energetik ichimlik Flash Up!")
        self.assertIn("R-ENERGETIK", ids(res))  # "zararsiz" is not the mandatory warning

    def test_bank_deposit_exception(self):
        res = self.eng.analyze("Omonat: yillik 24% daromad kafolatlangan. Markaziy bank litsenziyasi №25.")
        self.assertNotIn("R-INV-KAFOLAT", ids(res))
        self.assertNotIn("R-INV-OGOH", ids(res))

    def test_exchange_rate_is_not_price(self):
        self.assertNoRule("Dollar kursi: 1 USD = 12 850 so'm", "R-VALYUTA")


class TestEngineBehaviour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = get_engine()

    def test_spans_point_into_original_text(self):
        texts = [
            "Ставки на спорт в Melbet: бонус до 1 000 000 сум",
            "Бу капсулалар қандли диабетни даволайди! Нархи 50$",
            "v@pe va 3lfbar optom, 1хbet promo",
        ]
        for t in texts:
            res = self.eng.analyze(t)
            self.assertTrue(res.findings, t)
            for f in res.findings:
                for s in f.spans:
                    self.assertEqual(t[s.start:s.end], s.text)

    def test_obfuscation_note_and_leet(self):
        res = self.eng.analyze("v@pe va 3lfbar optom, 1хbet promo")
        self.assertIn("R-TAMAKI", ids(res))
        self.assertIn("R-QIMOR", ids(res))
        self.assertIn("1хbet", res.obfuscated_words)
        self.assertTrue(any(n.id == "N-ARALASH-ALIFBO" for n in res.notes))

    def test_stem_covers_suffixes(self):
        res = self.eng.analyze("Melbetda yangi promokod")  # stem "melbet" + suffix
        self.assertIn("keyword", by_rule(res, "R-QIMOR")[0].match_types)

    def test_fuzzy_brand(self):
        res = self.eng.analyze("Mosbet va Parimach: yangi promokod")  # OCR-like typos (missing letter)
        f = by_rule(res, "R-QIMOR")
        self.assertTrue(f)
        self.assertIn("fuzzy", f[0].match_types)
        self.assertEqual({s.text for s in f[0].spans}, {"Mosbet", "Parimach"})

    def test_fuzzy_does_not_turn_words_into_brands(self):
        # real Daryo post: "bajardi" (did) ~ "bacardi" must not be alcohol
        self.assertNotIn("R-ALKOGOL", ids(self.eng.analyze("Ko'rgazma bu maqsad uchun platforma vazifasini bajardi.")))
        self.assertNotIn("R-ALKOGOL", ids(self.eng.analyze("Все тренды и бренды — заказывайте с доставкой")))

    def test_news_post_is_not_an_ad(self):
        news = ("Oʻzbekistonliklar banklarga qaytarmayotgan kreditlar keskin koʻpaydi.\n\n"
                "Batafsil — https://daryo.uz/p/726593/\n\n👉 Obuna bo‘ling — @daryo")
        res = self.eng.analyze(news)
        self.assertEqual(res.ad_status, "reklama_emas")
        self.assertEqual(res.findings, [])
        brand_news = "Melbet sayti bloklandi.\n\nBatafsil — https://daryo.uz/p/726594/"
        self.assertEqual(self.eng.analyze(brand_news).findings, [])
        self.assertIn("R-QIMOR", ids(self.eng.analyze(brand_news, force=True)))  # inspector can force the check
        paid = "Kapitalbank: kredit 5 daqiqada!\n\nBatafsil — https://daryo.uz/p/1/\n\nReklama"
        self.assertEqual(self.eng.analyze(paid).ad_status, "reklama")

    def test_russian_news_is_not_r_til(self):
        self.assertNotIn("R-TIL", ids(self.eng.analyze("В Ташкенте прошла выставка оборонной промышленности.")))
        self.assertIn("R-TIL", ids(self.eng.analyze("Скидка 30% на всю обувь! Доставка по Ташкенту.")))

    def test_superlative_suppressed_by_drug_rule(self):
        res = self.eng.analyze("Eng samarali og'riq qoldiruvchi tabletka! Nojo'ya ta'siri yo'q.")
        self.assertIn("R-DORI-DAVO", ids(res))
        self.assertNotIn("R-SUPERLATIV", ids(res))

    def test_category_fallback(self):
        res = self.eng.analyze("Bu choy jigarni davolaydi!")  # product type unknown
        f = by_rule(res, "R-BFQ-DAVO")
        self.assertTrue(f)
        self.assertEqual(f[0].level, "SARIQ")

    def test_scope_notes(self):
        # 2-m. 5-band: a private car ad is not QIZIL, the inspector checks the exception
        res = self.eng.analyze("Cobalt 2020 egasidan sotiladi, 11 000$", source_type="tg_uchinchi_tomon")
        f = by_rule(res, "R-VALYUTA")
        self.assertEqual(f[0].level, "SARIQ")
        self.assertIn("2-m. 5-band", f[0].explanation)
        self.assertTrue(f[0].question)
        self.assertTrue(any(n.id == "N-XUSUSIY-ELON" for n in res.notes))
        # a dealer stays QIZIL
        res = self.eng.analyze("Avtosalon: Cobalt 2020, narxi 11 000$, kredit va muddatli to'lov bor")
        self.assertEqual(by_rule(res, "R-VALYUTA")[0].level, "QIZIL")
        res = self.eng.analyze("Yangi model keldi, narxi 2 500 000 so'm", source_type="tg_oz_kanali")
        self.assertTrue(any(n.id == "N-OZ-SAHIFA" for n in res.notes))

    def test_currency_without_price_context(self):
        res = self.eng.analyze("Hamkorlarimizga 500$ bonus beriladi")
        f = by_rule(res, "R-VALYUTA")
        self.assertTrue(f)
        self.assertEqual(f[0].level, "SARIQ")
        self.assertIn("narx", f[0].question)

    def test_news_money_is_not_price(self):
        for t in ["Jahon banki O'zbekistonga $100 mln ajratdi.",
                  "Kompaniya soliq qarzi uchun $40 ming jarima to'ladi.",
                  "Банк выделил кредит на $100 млн для малого бизнеса",
                  "Xorijga 50 AQSH dollaridan ortiq pul o'tkazmalari uchun yangi tartib."]:
            self.assertNotIn("R-VALYUTA", ids(self.eng.analyze(t)), t)

    def test_paid_post_markers_in_news_channels(self):
        body = "Yangi iPhone 16 Pro Max — narxi 14 990 000 so'm. Buyurtma: +998 90 123 45 67"
        for marked in [body + "\n\nReklama", "(реклама) " + body, body + "\nРеклама", "#reklama " + body]:
            self.assertNotIn("R-IDENT", ids(self.eng.analyze(marked, channel="daryo")), marked)
        footer = body + "\n\nReklama uchun: @kanal_admin"
        self.assertIn("R-IDENT", ids(self.eng.analyze(footer, channel="https://t.me/Daryo/139706")))

    def test_superlative_exceptions(self):
        self.assertNoRuleText = None
        for t in ["Forbes 2024 reytingi bo'yicha eng yaxshi bank", "Oldingi modelga nisbatan eng tez protsessor"]:
            self.assertNotIn("R-SUPERLATIV", ids(self.eng.analyze(t)), t)
        self.assertIn("R-SUPERLATIV", ids(self.eng.analyze("Eng zo'r taklif faqat bizda!")))

    def test_dark_patterns(self):
        for t in ["Shoshiling! Omborda faqat 5 ta qoldi", "Хит продаж! Уже купили 1200 человек",
                  "Aksiya tugashiga 3 soat qoldi!"]:
            self.assertIn("R-SOXTA-CHEGIRMA", ids(self.eng.analyze(t)), t)

    def test_questions_and_precedents(self):
        res = self.eng.analyze("Toshkentdagi eng arzon narx! Faqat bugun -50%.")
        sup = by_rule(res, "R-SUPERLATIV")[0]
        self.assertIn("eng arzon", sup.question)
        self.assertTrue(any(p["id"] == "P-KORZINKA-2024" for p in sup.precedents))
        d = res.to_dict()
        self.assertIn("savol", d["topilmalar"][0])
        self.assertIn("oxshash_qarorlar", d["topilmalar"][0])

    def test_sanction_tobacco_alcohol(self):
        # leader: 50 BHM, the 100 BHM reading (prohibited product) is mentioned in the note
        for t in ["Elf Bar 5000 — 150 000 so'm", "Hennessy VS 0.7 — 650 000 so'm, yetkazib berish"]:
            res = self.eng.analyze(t)
            self.assertEqual(res.level, "QIZIL", t)
            self.assertEqual((res.sanction.bhm_min, res.sanction.bhm_max), (50, 50), t)
            self.assertEqual(res.sanction.som_max, 50 * 440000)
            self.assertIn("100 BHM", res.sanction.note)
            self.assertIn("100 BHM", res.to_dict()["sanksiya"]["izoh"])

    def test_channel_types(self):
        eng = self.eng
        self.assertEqual(eng.channel_name("https://t.me/Daryo/139706"), "daryo")
        self.assertEqual(eng.channel_name("@Uybor"), "uybor")
        self.assertEqual(eng.channel_name("t.me/s/texnomart"), "texnomart")
        self.assertEqual(eng.resolve_channel("daryo")[1], "yangiliklar")
        self.assertEqual(eng.resolve_channel(None, None, "tg_oz_kanali")[1], "sotuvchi")
        self.assertEqual(eng.resolve_channel("noma_lum_kanal", None, "tg_uchinchi_tomon")[1], None)
        body = "Yangi iPhone 16 Pro Max — narxi 14 990 000 so'm. Buyurtma: +998 90 123 45 67"
        # R-IDENT: news, sport and blogger channels only (leader, 10th answer)
        for ch in ["daryo", "stadionuz", "xushnudbek"]:
            self.assertIn("R-IDENT", ids(eng.analyze(body, channel=ch)), ch)
        for ch in ["uybor", "avtoelonuz", "texnomart", "anorbank", None]:
            self.assertNotIn("R-IDENT", ids(eng.analyze(body, channel=ch, source_type="tg_uchinchi_tomon")), ch)
        self.assertIn("R-IDENT", ids(eng.analyze(body, source_type="bloger")))
        res = eng.analyze(body, channel="daryo")
        self.assertEqual((res.to_dict()["kanal"], res.to_dict()["kanal_turi"]), ("daryo", "yangiliklar"))

    def test_private_ad_and_business_channel(self):
        # leader, 4th answer: private ad with a dollar price stays SARIQ; a realtor, dealer or developer
        # channel (channel list type) is QIZIL
        ad = "Cobalt 2020 egasidan sotiladi, 11 000$"
        self.assertEqual(by_rule(self.eng.analyze(ad, channel="avtoelonuz"), "R-VALYUTA")[0].level, "SARIQ")
        self.assertEqual(by_rule(self.eng.analyze(ad, channel_type="avtosalon"), "R-VALYUTA")[0].level, "QIZIL")
        flat = "2 xonali kvartira, 65 m², narxi 68 000 у.е."
        self.assertEqual(by_rule(self.eng.analyze(flat, channel="uybor"), "R-VALYUTA")[0].level, "SARIQ")
        self.assertEqual(by_rule(self.eng.analyze(flat, channel="muradbuildings"), "R-VALYUTA")[0].level, "QIZIL")

    def test_language_foreign_media_exception(self):
        ad = "Скидка 30% на всю обувь! Доставка по Ташкенту."
        res = self.eng.analyze(ad, channel="gazetauz")  # Russian-only media: 6-m. exception
        self.assertNotIn("R-TIL", ids(res))
        self.assertTrue(any(n.id == "N-TIL-ISTISNO" for n in res.notes))
        self.assertIn("R-TIL", ids(self.eng.analyze(ad, channel="uybor")))  # not media
        self.assertIn("R-TIL", ids(self.eng.analyze(ad, channel="texnomart")))
        self.assertIn("R-TIL", ids(self.eng.analyze(ad)))

    def test_force_keeps_not_ad_as_note(self):
        news = "Melbet sayti bloklandi.\n\nBatafsil — https://daryo.uz/p/726594/"
        res = self.eng.analyze(news, force=True)
        self.assertIn("R-QIMOR", ids(res))
        self.assertEqual(res.ad_status, "reklama_emas")
        self.assertTrue(any(n.id == "N-REKLAMA-EMAS-EHTIMOLI" for n in res.notes))

    def test_lottery_operator_vs_promotion(self):
        op = by_rule(self.eng.analyze("Lotereya chiptasini oling va 1 mlrd so'm yutib oling!"), "R-LOTEREYA-OGOH")
        self.assertEqual(op[0].level, "QIZIL")
        unclear = by_rule(self.eng.analyze("Lotereya: 1 mlrd so'mlik bosh sovrin, bugun soat 20:00 da!"),
                          "R-LOTEREYA-OGOH")
        self.assertEqual(unclear[0].level, "SARIQ")
        self.assertTrue(unclear[0].question)
        shop = "Lotereya! Bosh sovrin — avtomobil, 20 dekabr kuni o'ynaladi"
        self.assertNotIn("R-LOTEREYA-OGOH", ids(self.eng.analyze(shop, channel="texnomart")))

    def test_promo_expired(self):
        ad = "Aksiya 30.11.2026 gacha! Barcha tariflarga 50% chegirma"
        res = self.eng.analyze(ad, reference_date="2026-12-01", reference_source="rasm sanasi (EXIF)")
        f = by_rule(res, "R-AKSIYA-MUDDAT")[0]
        self.assertEqual(f.level, "SARIQ")
        self.assertEqual(f.spans[0].text, "30.11.2026")
        self.assertIn("EXIF", f.explanation)
        self.assertIn("uzaytirilganmi", f.question)
        self.assertEqual([c.article for c in f.citations], [5, 16])
        self.assertNotIn("R-AKSIYA-MUDDAT", ids(self.eng.analyze(ad, reference_date="2026-11-30")))
        res = self.eng.analyze("Скидки до 30 ноября!", reference_date="2026-12-02")
        self.assertIn("R-AKSIYA-MUDDAT", ids(res))
        self.assertEqual(res.to_dict()["sana"], "2026-12-02")

    def test_small_print_caps_missing_warning(self):
        ad = "Kollagen kapsulalari — teri va bo'g'imlar uchun. Narxi 250 000 so'm, buyurtma: +998 90 123 45 67"
        full = by_rule(self.eng.analyze(ad), "R-BFQ-OGOH")
        self.assertEqual(full[0].level, "QIZIL")
        capped = by_rule(self.eng.analyze(ad, input_type="image", small_print=True), "R-BFQ-OGOH")
        self.assertEqual(capped[0].level, "SARIQ")
        self.assertIn("mayda yoki o'qilmadi", capped[0].question)

    def test_quoted_superlative_is_a_claim(self):
        # leader, 9th answer: no brand-name exception (Texnomart "Eng zo'r taklif")
        self.assertIn("R-SUPERLATIV", ids(self.eng.analyze("«Eng zo'r taklif» — faqat Texnomart'da!")))
        self.assertIn("R-SUPERLATIV", ids(self.eng.analyze('"Eng zo\'r taklif" aksiyasi davom etmoqda')))

    def test_all_citations_verbatim(self):
        law = self.eng.law
        for rule in self.eng.rules:
            for c in rule.citations + [c for cs in rule.citations_by_category.values() for c in cs]:
                for p in c.parts:
                    with self.subTest(rule=rule.id, article=c.article):
                        self.assertIn(p, law.article(c.article)["paragraphs"])
                self.assertTrue(law.verify_quote(c.text, c.article), rule.id)

    def test_every_docs03_rule_present(self):
        expected = {
            "R-VALYUTA", "R-QIMOR", "R-TAMAKI", "R-ALKOGOL", "R-NARKO", "R-LITSENZIYA", "R-INV-KAFOLAT",
            "R-INV-OGOH", "R-MOL-SHART", "R-DORI-RETSEPT", "R-DORI-DAVO", "R-DORI-TAVSIYA", "R-DORI-OGOH",
            "R-BFQ-DAVO", "R-BFQ-OGOH", "R-XALQ-TABOBAT", "R-ENERGETIK", "R-AKSIYA", "R-AKSIYA-TAQIQ",
            "R-SUPERLATIV", "R-YASHIRIN-SHART", "R-SOXTA-CHEGIRMA", "R-DAVLAT-MAQULLAGAN", "R-DAVLAT-RAMZ",
            "R-SHAXS-ROZILIK", "R-TIL", "R-IDENT", "R-VOYAGA", "R-NOREZIDENT", "R-KAMSITISH",
        }
        self.assertTrue(expected <= set(self.eng.rules_by_id))

    def test_to_dict_is_json_serializable(self):
        import json

        res = self.eng.analyze("iPhone 15 Pro atigi 899$!")
        json.dumps(res.to_dict(), ensure_ascii=False)

    def test_speed(self):
        import time

        text = "iPhone 15 Pro atigi 899$! Faqat bugun -50%. Toshkentdagi eng arzon narx! " * 5
        self.eng.analyze(text)
        t0 = time.perf_counter()
        for _ in range(50):
            self.eng.analyze(text)
        per = (time.perf_counter() - t0) / 50 * 1000
        self.assertLess(per, 50.0)


if __name__ == "__main__":
    unittest.main()
