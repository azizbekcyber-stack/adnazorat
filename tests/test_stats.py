"""Dashboard "Tekshirilgan postlar" (app/stats.py, GET /api/statistika/postlar): counted from the stored records."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

NOW = dt.datetime(2026, 12, 3, 10, 0, tzinfo=dt.timezone.utc)  # 15:00 in Tashkent


def iso(days=0, hours=0):
    return (NOW - dt.timedelta(days=days, hours=hours)).isoformat()


def write(d: Path):
    mon, checks, reps = d / "monitoring", d / "tekshiruvlar", d / "reports"
    for x in (mon, checks, reps):
        x.mkdir(parents=True)
    rows = [
        {"vaqt": iso(hours=1), "platforma": "instagram", "kanal": "a", "id": "1", "tasnif": {"turi": "reklama"}, "ommaviy": None},
        {"vaqt": iso(hours=2), "platforma": "instagram", "kanal": "b", "id": "2", "tasnif": {"turi": "oddiy"}, "ommaviy": "c1"},
        {"vaqt": iso(hours=3), "platforma": "instagram", "kanal": "b", "id": "3", "tasnif": {"turi": "noaniq"}},  # old row, in c0
        {"vaqt": iso(days=3), "platforma": "telegram", "kanal": "t", "id": "4", "saralash": {"otdi": False}},  # before tasnif
        {"vaqt": iso(days=30), "platforma": "telegram", "kanal": "t", "id": "5", "tasnif": {"turi": "oddiy"}},
        {"vaqt": iso(hours=1), "platforma": "telegram", "kanal": "t", "id": "6", "xato": "boom"},  # not checked
        {"vaqt": iso(hours=1), "platforma": "telegram", "kanal": "t", "id": "7", "tasnif": {"turi": "oddiy"}},  # -> reklama
    ]
    (mon / "postlar.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (mon / "tasnif_postlar.jsonl").write_text(json.dumps(
        {"platforma": "telegram", "kanal": "t", "post_id": "7", "inspektor_turi": "reklama"}) + "\n")
    (checks / "c0.json").write_text(json.dumps({"id": "c0", "tur": "ommaviy_tekshiruv", "boshlangan": iso(hours=4),
                                                "tugagan": iso(hours=2), "manbalar": [{"platforma": "instagram", "manba": "b"}]}))
    (checks / "h1.json").write_text(json.dumps({"id": "h1", "tur": "tekshiruv", "tugagan": iso(days=2), "postlar": [
        {"holat": "tayyor", "tur": "reklama"}, {"holat": "tayyor", "tur": "oddiy", "keshdan": True},
        {"holat": "xato"}]}))
    (checks / "postlar_kesh.json").write_text("{}")
    (reps / "r1.json").write_text(json.dumps({"id": "r1", "yaratilgan": iso(hours=5), "dalil": {}}))
    (reps / "r2.json").write_text(json.dumps({"id": "r2", "yaratilgan": iso(hours=5), "dalil": {"manba": "kuzatuv"}}))
    (reps / "r3.json").write_text(json.dumps({"id": "r3", "yaratilgan": iso(hours=5), "dalil": {"manba": "fuqaro"}}))


class TestStats(unittest.TestCase):
    def test_counts_by_period_source_and_type(self):
        from app.stats import summary

        with tempfile.TemporaryDirectory() as d:
            write(Path(d))
            s = summary(Path(d), NOW)
        self.assertEqual(s["bugun"]["jami"], 5)
        self.assertEqual(s["bugun"]["manba"], {"kuzatuv": 2, "ommaviy": 2, "havola": 0, "qolda": 1})
        self.assertEqual(s["bugun"]["turi"], {"reklama": 2, "yashirin_reklama_ehtimoli": 0, "noaniq": 1, "oddiy": 1,
                                              "tasnifsiz": 1})
        self.assertEqual(s["hafta"]["jami"], 7)
        self.assertEqual(s["hafta"]["manba"]["havola"], 1)  # the cached post and the error are not counted
        self.assertEqual(s["jami"]["jami"], 8)
        self.assertEqual(s["jami"]["turi"]["tasnifsiz"], 2)  # manual check + the row from before the classification
        for p in ("bugun", "hafta", "jami"):
            self.assertEqual(sum(s[p]["manba"].values()), s[p]["jami"])
            self.assertEqual(sum(s[p]["turi"].values()), s[p]["jami"])

    def test_endpoint(self):
        from fastapi.testclient import TestClient

        from app.api import create_app

        with tempfile.TemporaryDirectory() as d:
            c = TestClient(create_app(data_dir=Path(d) / "api", model_path="", llm_mode="none"))
            r = c.get("/api/statistika/postlar")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["jami"]["jami"], 0)


if __name__ == "__main__":
    unittest.main()
