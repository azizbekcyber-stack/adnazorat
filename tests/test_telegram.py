"""app/telegram.py: a link to one photo of an album finds the album post (t.me/s shows it under its first id)."""
import unittest
from unittest import mock

PAGE = """<html><body>
<div class="tgme_widget_message" data-post="kanal/10"><div class="tgme_widget_message_text">Oddiy post</div></div>
<div class="tgme_widget_message" data-post="kanal/20">
  <a class="tgme_widget_message_photo_wrap" href="https://t.me/kanal/20?single" style="background-image:url('https://cdn/a.jpg')"></a>
  <a class="tgme_widget_message_photo_wrap" href="https://t.me/kanal/21?single" style="background-image:url('https://cdn/b.jpg')"></a>
  <a class="tgme_widget_message_photo_wrap" href="https://t.me/kanal/22?single" style="background-image:url('https://cdn/c.jpg')"></a>
  <div class="tgme_widget_message_text">Albom matni</div>
</div>
</body></html>"""


class TestAlbum(unittest.TestCase):
    def test_parse_page_keeps_album_ids(self):
        from app.telegram import parse_page

        posts = {p["id"]: p for p in parse_page(PAGE, "kanal")}
        self.assertEqual([i for i, _ in posts[20]["albom"]], [20, 21, 22])
        self.assertEqual(posts[10]["albom"], [])

    def test_link_to_album_photo_finds_the_post_and_that_photo(self):
        from app import telegram

        with mock.patch.object(telegram, "fetch", return_value=PAGE):
            p = telegram.fetch_post("https://t.me/kanal/22")
            self.assertEqual((p["id"], p["matn"]), (20, "Albom matni"))
            self.assertEqual(p["rasm_urllar"], ["https://cdn/c.jpg", "https://cdn/a.jpg", "https://cdn/b.jpg"])
            self.assertEqual(telegram.fetch_post("https://t.me/kanal/10")["id"], 10)
            self.assertIsNone(telegram.fetch_post("https://t.me/kanal/30"))
