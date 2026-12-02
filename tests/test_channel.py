import unittest

from app.channel import channel_report


def post(i, day, text):
    return {"id": i, "sana": f"2026-11-{day:02d}T10:00:00+00:00", "havola": f"https://t.me/shop/{i}", "matn": text}


class TestChannelReport(unittest.TestCase):
    def test_repeated_urgency_is_detected(self):
        posts = [post(i, day, f"Faqat bugun! Smartfon {day} model, narxi 2 500 000 so'm") for i, day in
                 enumerate([3, 7, 12, 18], start=1)]
        posts.append(post(10, 20, "Yangi kolleksiya: ko'ylaklar 250 000 so'mdan"))
        posts.append(post(11, 21, "Oʻzbekistonliklar banklarga qaytarmayotgan kreditlar koʻpaydi.\n\n"
                                  "Batafsil — https://daryo.uz/p/1/"))  # news: skipped
        r = channel_report(posts)
        self.assertEqual(r["reklama_postlar"], 5)
        rep = r["takroriy_shoshirish"]
        self.assertEqual(len(rep), 1)
        self.assertEqual(rep[0]["kunlar_soni"], 4)
        self.assertEqual(rep[0]["ibora"], "Faqat bugun")
        self.assertGreater(r["qoidabuzarlik_ulushi"], 0.5)

    def test_single_use_is_not_repeated(self):
        r = channel_report([post(1, 3, "Faqat bugun -20%!"), post(2, 4, "Yangi model keldi")])
        self.assertEqual(r["takroriy_shoshirish"], [])


if __name__ == "__main__":
    unittest.main()
