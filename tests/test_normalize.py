import unittest

from app.normalize import (
    detect_language,
    fold,
    fold_key,
    mixed_script_words,
    to_latin,
    unify_apostrophes,
)


class TestApostrophes(unittest.TestCase):
    def test_all_variants_become_one(self):
        variants = ["oʻzbek", "o'zbek", "o`zbek", "o‘zbek", "o’zbek", "oʼzbek"]
        self.assertEqual({unify_apostrophes(v) for v in variants}, {"o'zbek"})

    def test_fold_drops_apostrophes(self):
        self.assertEqual(fold_key("nojo‘ya ta’siri yo`q"), "nojoya tasiri yoq")
        self.assertEqual(fold_key("nojoya tasiri yoq"), "nojoya tasiri yoq")


class TestFold(unittest.TestCase):
    def test_uzbek_cyrillic_matches_latin(self):
        self.assertEqual(fold_key("Бу капсулалар қандли диабетни даволайди"),
                         fold_key("Bu kapsulalar qandli diabetni davolaydi"))
        self.assertEqual(fold_key("Ўзбекистон, ғалаба, ҳафта"), "ozbekiston, galaba, hafta")
        self.assertEqual(fold_key("эълон, маъно"), "elon, mano")

    def test_context_rules(self):
        self.assertEqual(fold_key("етказиб бериш"), "yetkazib berish")  # е at word start
        self.assertEqual(fold_key("мева"), "meva")
        self.assertEqual(fold_key("цирк концерт лицензия"), "sirk konsert litsenziya")

    def test_russian(self):
        self.assertEqual(fold_key("Гарантированный доход 30% в месяц"), "garantirovanniy doxod 30% v mesyats")
        self.assertEqual(fold_key("Цена 12 500 у.е."), "sena 12 500 u.ye.")

    def test_homoglyph_words(self):
        self.assertEqual(fold_key("1хbet"), "1xbet")  # Cyrillic х inside a Latin word
        self.assertEqual(fold_key("mеlbet"), "melbet")  # Cyrillic е
        self.assertEqual(fold_key("1хбет"), "1xbet")  # fully Cyrillic spelling
        self.assertEqual(mixed_script_words("Promo 1хbet va mеlbet"), ["1хbet", "mеlbet"])

    def test_invisible_chars_removed(self):
        self.assertEqual(fold_key("ка​зино"), "kazino")

    def test_nfkc_and_case(self):
        self.assertEqual(fold_key("№1 ЛУЧШИЙ"), "no1 luchshiy")

    def test_offsets_map_back(self):
        text = "Бу капсулалар даволайди!  Narxi: 899$"
        f = fold(text)
        for needle in ["davolaydi", "899$", "narxi"]:
            i = f.key.find(needle)
            self.assertGreaterEqual(i, 0, needle)
            a, b = f.to_original(i, i + len(needle))
            self.assertEqual(fold_key(text[a:b]), needle)
        self.assertEqual(len(f.key), len(f.offsets))


class TestNewLatin(unittest.TestCase):
    """2026 alphabet reform: ş ç ö ğ (Anorbank, Kun.uz, PDP posts)."""

    def test_fold_matches_old_latin(self):
        self.assertEqual(fold_key("Maşina, taşrif, uçun, böyiça, ğolib"), fold_key("Mashina, tashrif, uchun, bo'yicha, g'olib"))
        self.assertEqual(fold_key("ŞAHAR"), "shahar")

    def test_to_latin(self):
        from app.normalize import new_to_old_latin

        self.assertEqual(new_to_old_latin("Özbekiston, ğolib, uçun, ŞAHAR"), "O'zbekiston, g'olib, uchun, SHAHAR")
        self.assertEqual(to_latin("Maşina böyiça"), "Mashina bo'yicha")

    def test_language(self):
        self.assertEqual(detect_language("ANORBANK mutaxassislari maktablarga taşrif buyurişdi, öquvçilarni taniştirdilar"),
                         "uz_latn_2026")


class TestLanguage(unittest.TestCase):
    def test_languages(self):
        self.assertEqual(detect_language("iPhone 15 Pro atigi 899$! Faqat bugun -50%. Toshkentdagi eng arzon narx!"),
                         "uz_latn")
        self.assertEqual(detect_language("Бу капсулалар қандли диабетни 2 ҳафтада даволайди!"), "uz_cyrl")
        self.assertEqual(detect_language("Скидки на всю коллекцию до 50%! Доставка по Ташкенту бесплатно."), "ru")
        self.assertEqual(detect_language("Best prices for smartphones. Order now with free delivery!"), "en")
        self.assertEqual(detect_language("Скидка 20% на всё / Barcha mahsulotlarga 20% chegirma, bepul yetkazib berish"),
                         "aralash")
        self.assertEqual(detect_language("12345 !!!"), "nomalum")

    def test_uzbek_hard_sign(self):
        self.assertEqual(detect_language("Янги эълон: маъно"), "uz_cyrl")


class TestToLatin(unittest.TestCase):
    def test_uzbek_cyrillic(self):
        self.assertEqual(to_latin("Бу капсулалар қандли диабетни даволайди"), "Bu kapsulalar qandli diabetni davolaydi")
        self.assertEqual(to_latin("ҚИЗИЛ ЧЕГИРМА"), "QIZIL CHEGIRMA")
        self.assertEqual(to_latin("Ўзбекистон"), "O'zbekiston")

    def test_russian_unchanged(self):
        s = "Гарантированный доход в месяц"
        self.assertEqual(to_latin(s), s)


if __name__ == "__main__":
    unittest.main()
