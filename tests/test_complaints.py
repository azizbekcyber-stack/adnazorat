"""Consumer complaint gate (app/complaints.py) and its API (/api/complaints*). No network and no OCR models: texts go
through the real rules, images, videos and Telegram posts are replaced by fakes. ADMIN_TOKEN and FUQARO_LLM_KUNLIK
are set by the tests (the developer's .env must not change the results)."""
import datetime as dt
import hashlib
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app.api import create_app
from app.complaints import (ComplaintDesk, ComplaintError, Conflict, Forbidden, NotFound, TooMany, canonical_link,
                            material_keys, norm_text)

QIZIL = "iPhone 15 Pro atigi 899$! Faqat bugun -50%. Toshkentdagi eng arzon narx!"
SARIQ = "Toshkentdagi eng arzon narxlar! Buyurtma: +998 90 000 00 00"
YASHIL = "Yangi kafe ochildi. Manzil: Chilonzor 5-mavze. Tel: +998 90 000 00 00"
NEWS = "Melbet sayti bloklandi.\n\nBatafsil — https://daryo.uz/p/1/"
WHERE = "Chorsu bozori oldidagi katta bannerda ko'rdim"


def report(daraja="QIZIL", matn=QIZIL, reklama="reklama", sha=None, havola=None, kirish="matn", llm=None):
    """A fake analysis report: only the fields the gate reads."""
    r = {"id": uuid.uuid4().hex[:12], "kirish_turi": kirish, "daraja": daraja, "kategoriya": "boshqa",
         "reklama_ehtimoli": reklama, "matn": matn,
         "dalil": {"sha256": sha or hashlib.sha256(matn.encode("utf-8")).hexdigest(), "havola": havola}}
    if llm:
        r["llm"] = llm
    return r


class Clock:
    """A clock that stands still until the test moves it: today 06:00 UTC (midday in Tashkent, far from a day
    change); no dates in the test code."""

    def __init__(self):
        self.t = dt.datetime.now(dt.timezone.utc).replace(hour=6, minute=0, second=0, microsecond=0)

    def __call__(self):
        return self.t


class TestGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.clock = Clock()
        self.desk = ComplaintDesk(self.folder, clock=self.clock, llm_daily=2)

    def tearDown(self):
        self.tmp.cleanup()

    def submit(self, rep, tid=1, evidence=None):
        return self.desk.submit(rep, {"telegram_id": tid, "username": f"u{tid}"}, evidence)

    def test_steps_in_order(self):
        self.assertEqual(self.submit(report(matn="ok"))["sabab"], "oqilmadi")
        self.assertEqual(self.submit(None)["sabab"], "oqilmadi")  # the file could not be opened at all
        self.assertEqual(self.submit(report("YASHIL", NEWS, reklama="reklama_emas"))["sabab"], "reklama_emas")
        self.assertEqual(self.submit(report("YASHIL", YASHIL))["sabab"], "yashil")
        self.assertEqual(self.submit(report("SARIQ", SARIQ))["sabab"], "sariq_dalilsiz")
        d = self.submit(report())
        self.assertEqual((d["holat"], d["sabab"], d["otish_sababi"]), ("rozilik_kutilmoqda", None, "qizil"))
        self.assertEqual(self.desk.complaints, {})  # nothing reaches the staff before the citizen agrees
        self.assertEqual(self.desk.pending(), [])
        view = self.desk.citizen_view(d, {"boshqa": "Boshqa"})
        self.assertIn("yuboraymi", view["xabar"])
        self.assertNotIn("hisobot", view)  # the citizen never gets the report itself

    def test_sariq_needs_evidence(self):
        d = self.submit(report("SARIQ", SARIQ), evidence={"matn": WHERE})
        self.assertEqual((d["holat"], d["otish_sababi"]), ("rozilik_kutilmoqda", "sariq_dalil"))
        short = self.submit(report("SARIQ", SARIQ + " 2"), tid=2, evidence={"matn": "bor"})
        self.assertEqual(short["sabab"], "sariq_dalilsiz")  # a too short answer is no evidence
        self.assertTrue(self.desk.citizen_view(short)["dalil_kerak"])

    def test_sariq_three_different_citizens(self):
        for tid in (1, 1, 2):  # the same citizen twice is still one citizen
            self.assertEqual(self.submit(report("SARIQ", SARIQ), tid=tid)["sabab"], "sariq_dalilsiz")
        d = self.submit(report("SARIQ", SARIQ), tid=3)
        self.assertEqual((d["holat"], d["otish_sababi"]), ("rozilik_kutilmoqda", "sariq_fuqarolar"))
        _, c = self.desk.consent(d["id"], 3, True)
        self.assertEqual(c["fuqarolar_soni"], 3)  # all three counted, only the one who agreed is named
        self.assertEqual([f["telegram_id"] for f in c["fuqarolar"]], [3])

    def test_same_material_adds_to_the_counter(self):
        d = self.submit(report(), tid=1)
        _, c = self.desk.consent(d["id"], 1, True)
        # another file with the same text, written in another case and spacing
        again = self.submit(report(matn=QIZIL.upper() + "  ", sha="f" * 64), tid=2)
        self.assertEqual((again["sabab"], again["shikoyat"]), ("takror", c["id"]))
        self.assertEqual(self.desk.get(c["id"])["fuqarolar_soni"], 2)
        self.assertIn("2 ta fuqaro", self.desk.citizen_view(again)["xabar"])
        mine = self.submit(report(), tid=1)
        self.assertTrue(mine["takror_ozi"])
        self.assertIn("allaqachon shikoyat qilgansiz", self.desk.citizen_view(mine)["xabar"])
        self.assertEqual(self.desk.get(c["id"])["fuqarolar_soni"], 2)
        self.assertEqual(len(self.desk.complaints), 1)
        self.assertEqual(len(self.desk.pending()), 1)  # the inspectors heard about it once

    def test_same_post_link(self):
        a = self.submit(report(matn="Kredit 0% foizsiz, 5 daqiqada kartangizga", havola="https://t.me/s/Dokon_uz/77"))
        self.desk.consent(a["id"], 1, True)
        b = self.submit(report(matn="Boshqa OCR matni butunlay farq qiladi 12345", havola="t.me/dokon_uz/77"), tid=2)
        self.assertEqual(b["sabab"], "takror")

    def test_daily_limit(self):
        for i in range(5):
            self.assertEqual(self.submit(report(matn=f"{QIZIL} {i}"), tid=7)["holat"], "rozilik_kutilmoqda")
        stopped = self.submit(report(matn=QIZIL + " 5"), tid=7)
        self.assertEqual(stopped["sabab"], "cheklov")
        self.assertIn("5 ta", self.desk.citizen_view(stopped)["xabar"])
        self.assertEqual(self.submit(report(matn=QIZIL + " 6"), tid=8)["holat"], "rozilik_kutilmoqda")  # per citizen
        self.clock.t += dt.timedelta(days=1)
        self.assertEqual(self.submit(report(matn=QIZIL + " 7"), tid=7)["holat"], "rozilik_kutilmoqda")

    def test_consent(self):
        d = self.submit(report(), tid=1)
        with self.assertRaises(Forbidden):
            self.desk.consent(d["id"], 2, True)
        with self.assertRaises(NotFound):
            self.desk.consent("0" * 12, 1, True)
        no = self.submit(report(matn=QIZIL + " boshqa"), tid=1)
        self.assertEqual(self.desk.consent(no["id"], 1, False)[0]["holat"], "rozilik_berilmadi")
        self.assertEqual(self.desk.complaints, {})
        d2, c = self.desk.consent(d["id"], 1, True)
        self.assertEqual((d2["holat"], c["holat"], c["manba"]), ("yuborildi", "yangi", "fuqaro"))
        self.assertEqual(c["fuqarolar"][0]["username"], "u1")
        self.assertIn(f"#{c['id']}", self.desk.citizen_view(d2)["xabar"])
        with self.assertRaises(Conflict):
            self.desk.consent(d["id"], 1, True)
        msgs = self.desk.pending()
        self.assertEqual([(m["kimga"], m["turi"], m["shikoyat"]) for m in msgs],
                         [("inspektor", "yangi_shikoyat", c["id"])])
        self.assertIn("🔴 QIZIL", msgs[0]["matn"])

    def test_evidence_later(self):
        d = self.submit(report("SARIQ", SARIQ), tid=4)
        with self.assertRaises(Forbidden):
            self.desk.add_evidence(d["id"], 5, {"matn": WHERE})
        with self.assertRaises(ComplaintError):
            self.desk.add_evidence(d["id"], 4, {"matn": "ha"})
        d = self.desk.add_evidence(d["id"], 4, {"matn": WHERE})
        self.assertEqual((d["holat"], d["otish_sababi"]), ("rozilik_kutilmoqda", "sariq_dalil"))
        with self.assertRaises(Conflict):
            self.desk.add_evidence(d["id"], 4, {"matn": WHERE})
        _, c = self.desk.consent(d["id"], 4, True)
        self.assertEqual(c["dalillar"][0]["matn"], WHERE)
        self.assertIn(WHERE, self.desk.pending()[0]["matn"])  # the inspectors see the citizen's evidence

    def test_decision_goes_back_to_the_citizen(self):
        d = self.submit(report(), tid=1)
        _, c = self.desk.consent(d["id"], 1, True)
        for m in self.desk.pending():
            self.assertTrue(self.desk.ack(m["id"]))
        self.assertEqual(self.desk.pending(), [])
        with self.assertRaises(ComplaintError):
            self.desk.decide(c["id"], "balki")
        with self.assertRaises(NotFound):
            self.desk.decide("0" * 12, "tasdiqlash")
        out = self.desk.decide(c["id"], "tasdiqlash", "Narx dollarda", "inspektor_1")
        self.assertEqual((out["holat"], out["qaror"]["kim"]), ("tasdiqlangan", "inspektor_1"))
        msgs = self.desk.pending()
        self.assertEqual([(m["kimga"], m["telegram_id"]) for m in msgs], [("fuqaro", 1)])
        self.assertIn("tasdiqladi", msgs[0]["matn"])
        self.assertNotIn("Narx dollarda", msgs[0]["matn"])  # the staff's note stays inside
        self.assertFalse(self.desk.ack("0" * 12))

    def test_queue_and_stats(self):
        a = self.submit(report("SARIQ", SARIQ), tid=1, evidence={"matn": WHERE})
        self.desk.consent(a["id"], 1, True)
        b = self.submit(report(), tid=2)
        self.desk.consent(b["id"], 2, True)
        self.submit(report(matn="ok"), tid=3)
        self.submit(report("YASHIL", YASHIL), tid=3)
        self.submit(report(), tid=4)  # the same material again
        q = self.desk.queue()
        self.assertEqual([r["daraja"] for r in q["shikoyatlar"]], ["QIZIL", "SARIQ"])
        self.assertEqual(q["shikoyatlar"][0]["fuqarolar_soni"], 2)
        self.assertTrue(q["shikoyatlar"][1]["dalil_bor"])
        self.desk.decide(q["shikoyatlar"][0]["id"], "rad_etish")
        s = self.desk.stats()
        self.assertEqual(s["kelgan"], 5)
        self.assertEqual((s["darvozada_toxtagan"]["jami"], s["darvozada_toxtagan"]["ulushi"]), (3, 0.6))
        self.assertEqual(s["darvozada_toxtagan"]["sabablar"], {"oqilmadi": 1, "reklama_emas": 0, "yashil": 1,
                                                               "sariq_dalilsiz": 0, "takror": 1, "cheklov": 0})
        self.assertEqual((s["darvozadan_otgan"], s["xodimga_yetgan"]), (2, 2))
        self.assertEqual((s["tasdiqlangan"], s["rad_etilgan"], s["xodim_rad_etgan_ulushi"]), (0, 1, 1.0))
        self.assertEqual(self.desk.queue(holat="yangi")["jami"], 1)

    def test_material_limits_per_citizen(self):
        for _ in range(3):
            self.desk.admit(9)
        with self.assertRaises(TooMany) as e:
            self.desk.admit(9)
        self.assertEqual(e.exception.status, 429)
        self.desk.admit(10)  # another citizen is not affected
        for _ in range(17):  # one material every minute: 20 a day, then the day is over
            self.clock.t += dt.timedelta(seconds=61)
            self.desk.admit(9)
        self.clock.t += dt.timedelta(seconds=61)
        with self.assertRaisesRegex(TooMany, "kunlik"):
            self.desk.admit(9)

    def test_citizen_llm_limit(self):
        self.assertTrue(self.desk.llm_allowed())
        self.desk.count_llm(1)
        self.desk.count_llm(1)
        self.assertFalse(self.desk.llm_allowed())  # llm_daily=2 for all citizens together
        self.assertEqual(self.desk.stats()["fuqaro_llm"], {"bugun": 2, "kunlik_chegara": 2})
        self.clock.t += dt.timedelta(days=1)
        self.assertTrue(self.desk.llm_allowed())

    def test_saved_and_broken_file(self):
        d = self.submit(report(), tid=1)
        self.desk.consent(d["id"], 1, True)
        again = ComplaintDesk(self.folder, clock=self.clock)
        self.assertEqual(len(again.complaints), 1)
        self.assertEqual(len(again.drafts), 1)
        (self.folder / "shikoyatlar.json").write_text("{buzilgan", encoding="utf-8")
        fresh = ComplaintDesk(self.folder, clock=self.clock)
        self.assertEqual(fresh.complaints, {})
        self.assertEqual(len(list(self.folder.glob("shikoyatlar.buzilgan-*.json"))), 1)  # kept aside, not lost

    def test_keys(self):
        self.assertEqual(norm_text("Kredit  0%  O‘ZBEK tilida!"), "kredit 0 o'zbek tilida")
        self.assertEqual(canonical_link("https://t.me/s/Dokon/5?x=1"), "t.me/dokon/5")
        self.assertIsNone(canonical_link("https://example.com/5"))
        self.assertEqual([k.split(":")[0] for k in material_keys(report(matn="qisqa matn"))], ["sha256"])


class TestComplaintApi(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"ADMIN_TOKEN": "", "FUQARO_LLM_KUNLIK": ""})
        self.env.start()
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(data_dir=Path(self.tmp.name) / "api", model_path="", llm_mode="none")
        self.svc = self.app.state.svc
        # the tests send many materials a minute: generous limits, except in the limits test
        self.svc._complaints = ComplaintDesk(Path(self.tmp.name) / "api" / "complaints", per_minute=100)
        self.c = TestClient(self.app)

    def tearDown(self):
        self.svc.executor.shutdown(wait=True)
        self.tmp.cleanup()
        self.env.stop()

    def send(self, matn, tid=10, **kw):
        r = self.c.post("/api/complaints/submit/text",
                        json={"telegram_id": tid, "username": "@ali", "matn": matn, **kw})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_gate_answers_are_short(self):
        self.assertEqual(self.send("ok")["sabab"], "oqilmadi")
        self.assertEqual(self.send(NEWS)["sabab"], "reklama_emas")
        self.assertEqual(self.send(YASHIL)["sabab"], "yashil")
        sariq = self.send(SARIQ)
        self.assertEqual((sariq["sabab"], sariq["dalil_kerak"]), ("sariq_dalilsiz", True))
        a = self.send(QIZIL)
        self.assertEqual(a["holat"], "rozilik_kutilmoqda")
        for key in ("topilmalar", "sanksiya", "hisobot", "iqtiboslar", "moddalar"):
            self.assertNotIn(key, a)
        self.assertNotIn("BHM", a["xabar"])
        self.assertNotIn("-m.", a["xabar"])
        self.assertEqual(self.c.post("/api/complaints/submit/text", json={"telegram_id": 1}).status_code, 422)

    def test_full_flow(self):
        a = self.send(QIZIL)
        url = f"/api/complaints/drafts/{a['qoralama']}/consent"
        self.assertEqual(self.c.post(url, json={"telegram_id": 99, "rozi": True}).status_code, 403)
        done = self.c.post(url, json={"telegram_id": 10, "rozi": True}).json()
        self.assertEqual(done["holat"], "yuborildi")
        cid = done["shikoyat"]
        self.assertEqual(self.c.post(url, json={"telegram_id": 10, "rozi": True}).status_code, 409)
        self.assertEqual([r["id"] for r in self.c.get("/api/complaints").json()["shikoyatlar"]], [cid])
        one = self.c.get(f"/api/complaints/{cid}").json()
        self.assertEqual(one["fuqarolar"][0]["username"], "ali")
        self.assertIn("R-VALYUTA", [f["qoida_id"] for f in one["topilmalar"]])
        # the citizen's material is kept out of the inspector's history, but the report is there
        self.assertEqual(self.c.get("/api/reports").json()["jami"], 0)
        self.assertEqual(self.c.get("/api/reports", params={"manba": "fuqaro"}).json()["jami"], 1)
        self.assertEqual(self.c.get("/api/reports", params={"manba": "hammasi"}).json()["jami"], 1)
        self.assertEqual(self.c.get(f"/api/reports/{one['hisobot']}").json()["dalil"]["manba"], "fuqaro")
        # the inspector bot hears about it; then the decision goes back to the citizen
        box = self.c.get("/api/complaints/outbox").json()["xabarlar"]
        self.assertEqual([m["kimga"] for m in box], ["inspektor"])
        self.assertEqual(self.c.post(f"/api/complaints/outbox/{box[0]['id']}/ack").status_code, 200)
        self.assertEqual(self.c.post("/api/complaints/outbox/" + "0" * 12 + "/ack").status_code, 404)
        dec = self.c.post(f"/api/complaints/{cid}", json={"qaror": "tasdiqlash", "izoh": "ok"},
                          headers={"X-Admin-Ism": "Inspektor%20Ali"}).json()
        self.assertEqual((dec["holat"], dec["qaror"]["kim"]), ("tasdiqlangan", "Inspektor Ali"))
        box = self.c.get("/api/complaints/outbox").json()["xabarlar"]
        self.assertEqual([(m["kimga"], m["telegram_id"]) for m in box], [("fuqaro", 10)])
        self.assertEqual(self.c.post(f"/api/complaints/{cid}", json={"qaror": "balki"}).status_code, 422)
        self.assertEqual(self.c.get("/api/complaints/" + "0" * 12).status_code, 404)
        s = self.c.get("/api/complaints/stats").json()
        self.assertEqual((s["kelgan"], s["xodimga_yetgan"], s["tasdiqlangan"]), (1, 1, 1))

    def test_evidence_endpoints(self):
        d = self.send(SARIQ)
        url = f"/api/complaints/drafts/{d['qoralama']}/evidence"
        self.assertEqual(self.c.post(url, json={"telegram_id": 10, "matn": "ha"}).status_code, 422)
        stranger = self.c.post(url + "/image", params={"telegram_id": 11}, content=b"x",
                               headers={"Content-Type": "image/png"})
        self.assertEqual(stranger.status_code, 403)
        r = self.c.post(url + "/image", params={"telegram_id": 10}, content=b"\x89PNG\r\n\x1a\n chek",
                        headers={"Content-Type": "image/png"})
        self.assertEqual(r.json()["holat"], "rozilik_kutilmoqda")
        self.assertEqual(self.c.post(url, json={"telegram_id": 10, "matn": WHERE}).status_code, 409)

    def test_image_video_and_link(self):
        empty = {"id": "a" * 12, "kirish_turi": "rasm", "daraja": "YASHIL", "kategoriya": "boshqa",
                 "reklama_ehtimoli": "noaniq", "matn": "", "ocr": {"matn": ""}, "dalil": {"sha256": "b" * 64}}
        with mock.patch.object(self.svc, "analyze_image", return_value=empty) as m:
            r = self.c.post("/api/complaints/submit/image", params={"telegram_id": 5, "dalil_matn": WHERE},
                            content=b"\xff\xd8 jpeg", headers={"Content-Type": "image/jpeg"})
        self.assertEqual(r.json()["sabab"], "oqilmadi")
        self.assertEqual((m.call_args.kwargs["majburiy"], m.call_args.kwargs["dalil_extra"], m.call_args.kwargs["llm"]),
                         (True, {"manba": "fuqaro"}, "noaniq"))
        with mock.patch.object(self.svc, "analyze_image", side_effect=OSError("cannot identify image file")):
            r = self.c.post("/api/complaints/submit/image", params={"telegram_id": 5}, content=b"not an image",
                            headers={"Content-Type": "image/png"})
        self.assertEqual(r.json()["sabab"], "oqilmadi")
        wrong = self.c.post("/api/complaints/submit/image", params={"telegram_id": 5}, content=b"x",
                            headers={"Content-Type": "text/plain"})
        self.assertEqual(wrong.status_code, 415)
        post = {"kanal": "sinov_dokon", "havola": "https://t.me/sinov_dokon/7", "sana": None, "matn": QIZIL,
                "rasm_urllar": []}
        with mock.patch("app.telegram.fetch_post", return_value=post):
            r = self.c.post("/api/complaints/submit/text",
                            json={"telegram_id": 6, "havola": "https://t.me/sinov_dokon/7"})
        self.assertEqual(r.json()["holat"], "rozilik_kutilmoqda")

    def test_citizen_video_limits(self):
        video = {"content": b"\x00\x00\x00\x18ftypmp42 fake", "headers": {"Content-Type": "video/mp4"},
                 "params": {"telegram_id": 5}}
        with mock.patch("app.video_ads.probe", return_value={"davomiylik_s": 95.0}):
            r = self.c.post("/api/complaints/submit/video", **video)
        self.assertEqual(r.status_code, 422)
        self.assertIn("60 soniyagacha", r.json()["detail"])
        self.svc.citizen_video_lock.acquire()  # another citizen's video is being checked
        try:
            busy = self.c.post("/api/complaints/submit/video", **video)
        finally:
            self.svc.citizen_video_lock.release()
        self.assertEqual(busy.status_code, 429)
        fake = {"id": "c" * 12, "kirish_turi": "video", "daraja": "QIZIL", "kategoriya": "boshqa",
                "reklama_ehtimoli": "reklama", "matn": QIZIL, "dalil": {"sha256": "d" * 64}}
        with mock.patch("app.video_ads.probe", return_value={"davomiylik_s": 30.0}), \
                mock.patch.object(self.svc, "analyze_video", return_value=fake) as m:
            r = self.c.post("/api/complaints/submit/video", **video)
        self.assertEqual(r.json()["holat"], "rozilik_kutilmoqda")
        self.assertEqual(m.call_args.kwargs["llm"], "noaniq")  # no LLM search for ad segments in citizens' videos

    def test_limits_before_anything_is_read_or_stored(self):
        """X5 (docs/17): a citizen over the limit gets 429 before the upload is read or saved."""
        self.svc._complaints = ComplaintDesk(Path(self.tmp.name) / "api" / "c3", per_minute=0)
        uploads = Path(self.tmp.name) / "api" / "uploads"
        before = set(uploads.iterdir())
        video = self.c.post("/api/complaints/submit/video", params={"telegram_id": 5}, content=b"\x00" * 1000,
                            headers={"Content-Type": "video/mp4"})
        image = self.c.post("/api/complaints/submit/image", params={"telegram_id": 5}, content=b"\xff\xd8 jpeg",
                            headers={"Content-Type": "image/jpeg"})
        self.assertEqual((video.status_code, image.status_code), (429, 429))
        self.assertEqual(set(uploads.iterdir()), before)  # nothing stored
        self.assertFalse(self.svc.citizen_video_lock.locked())  # and the video slot is free again

    def test_material_limit_and_llm_limit(self):
        self.svc._complaints = ComplaintDesk(Path(self.tmp.name) / "api" / "c2", llm_daily=1)
        for _ in range(3):
            self.send("ok", tid=20)
        r = self.c.post("/api/complaints/submit/text", json={"telegram_id": 20, "matn": "ok"})
        self.assertEqual(r.status_code, 429)
        self.assertIn("daqiqasiga 3 ta", r.json()["detail"])
        self.assertEqual(self.c.post("/api/complaints/submit/text", json={"telegram_id": 21, "matn": "ok"}).status_code,
                         200)
        with mock.patch.object(self.svc, "analyze_text", return_value=report(llm={"chaqiruvlar": 1})) as m:
            self.send(QIZIL, tid=22)
            self.send(QIZIL + " 2", tid=23)
        self.assertEqual([c.kwargs["llm"] for c in m.call_args_list], ["noaniq", "none"])  # the day's LLM limit

    def test_admin_token(self):
        a = self.send(QIZIL)
        done = self.c.post(f"/api/complaints/drafts/{a['qoralama']}/consent", json={"telegram_id": 10, "rozi": True})
        cid = done.json()["shikoyat"]
        key = {"X-Admin-Token": "maxfiy"}
        with mock.patch.dict(os.environ, {"ADMIN_TOKEN": "maxfiy"}):
            self.assertEqual(self.c.get("/api/complaints/outbox").status_code, 401)
            self.assertEqual(self.c.post(f"/api/complaints/{cid}", json={"qaror": "rad_etish"}).status_code, 401)
            # nobody but the bot may speak for a citizen or see who complained
            body = {"telegram_id": 10, "matn": QIZIL + " yana"}
            self.assertEqual(self.c.post("/api/complaints/submit/text", json=body).status_code, 401)
            self.assertEqual(self.c.get(f"/api/complaints/{cid}").status_code, 401)
            self.assertEqual(self.c.get("/api/complaints").status_code, 200)  # the queue has no names
            self.assertEqual(self.c.post("/api/complaints/submit/text", json=body, headers=key).status_code, 200)
            self.assertEqual(self.c.get(f"/api/complaints/{cid}", headers=key).json()["fuqarolar"][0]["telegram_id"], 10)
            ok = self.c.post(f"/api/complaints/{cid}", json={"qaror": "rad_etish"}, headers=key)
            self.assertEqual(ok.json()["holat"], "rad_etilgan")


if __name__ == "__main__":
    unittest.main()


class TestCitizenNotAdAndInfo(unittest.TestCase):
    """Forced analysis for citizens: weak "not an ad" cues do not hide findings; the citizen learns what was found,
    the risk and their rights."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.desk = ComplaintDesk(Path(self.tmp.name), clock=Clock())

    def tearDown(self):
        self.tmp.cleanup()

    def submit(self, rep, evidence=None):
        return self.desk.submit(rep, {"telegram_id": 5}, evidence)

    def test_spoken_giveaway_with_weak_cues_needs_evidence_not_dismissed(self):
        rep = dict(report("SARIQ", "to'rtta balonni tekinga beraman, layk bosing va kommentariya yozing"),
                   reklama_ehtimoli="reklama_emas", reklama_ehtimoli_sabab=["uzun matn (1168 belgi), tijoriy belgisiz"])
        self.assertEqual(self.submit(rep)["sabab"], "sariq_dalilsiz")

    def test_qizil_that_does_not_look_like_an_ad_needs_evidence(self):
        rep = dict(report("QIZIL"), reklama_ehtimoli="reklama_emas", reklama_ehtimoli_sabab=["model: reklama emas"])
        self.assertEqual(self.submit(rep)["sabab"], "sariq_dalilsiz")
        self.assertEqual(self.submit(dict(rep, id="b" * 12), {"matn": WHERE})["holat"], "rozilik_kutilmoqda")

    def test_news_stays_not_an_ad_even_with_findings(self):
        rep = dict(report("QIZIL", "Melbet sayti bloklandi. Batafsil — https://daryo.uz/p/1/"),
                   reklama_ehtimoli="reklama_emas", reklama_ehtimoli_sabab=["yangilik: batafsil — https://"])
        self.assertEqual(self.submit(rep)["sabab"], "reklama_emas")

    def test_citizen_view_explains_findings_risk_and_rights(self):
        rep = dict(report("QIZIL"), kategoriya="qimor", topilmalar=[
            {"nomi": "Qimor, bukmeker va onlayn kazino reklamasi", "daraja": "QIZIL", "moddalar": [46],
             "iqtiboslar": [{"modda": 46, "modda_nomi": "Lotereyalar, qimor oʻyinlari ... reklamasi",
                             "iqtibos": "uzun iqtibos matni"}]}])
        view = self.desk.citizen_view(self.submit(rep))
        info = view["malumot"]
        self.assertIn("Qimor, bukmeker va onlayn kazino reklamasi (46-modda «Lotereyalar", info)
        self.assertIn("kazino", info.split("Ehtiyot bo'ling:")[1])
        self.assertIn("Huquqlaringiz", info)
        self.assertNotIn("uzun iqtibos", info)  # no quotes, no sanctions for citizens
        self.assertNotIn("BHM", info)
        stopped = self.desk.citizen_view(self.submit(report("YASHIL", YASHIL)))
        self.assertEqual(stopped["malumot"], "")
