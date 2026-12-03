"""One place for every count (app/stats.case_counts): the Sources list, the Panel and the queue give the same
numbers; only confirmed alerts are "qoidabuzarlik"; rejected ("Asossiz") and cancelled alerts count nowhere; a source's
"material" is its analyses in the history (Tarix), a noaniq SARIQ without an alert is shown, not hidden."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

NOW = dt.datetime.now(dt.timezone.utc)


def iso(days=0):
    return (NOW - dt.timedelta(days=days)).isoformat(timespec="seconds")


def finding(rule, level, arts):
    return {"qoida_id": rule, "nomi": rule, "daraja": level, "moddalar": arts, "parchalar": []}


class TestCaseCounts(unittest.TestCase):
    def setUp(self):
        from app.api import create_app
        from app.monitoring import Monitor

        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name) / "api"
        self.svc = create_app(data_dir=d, model_path="", llm_mode="none").state.svc
        self.m = Monitor(self.svc, d / "monitoring", platform_sources={"telegram": None, "instagram": None})
        for ch in ("aka", "noaniq", "toza"):
            self.m.registry.add("instagram", ch, None, "test")
        reports = {  # id: (kanal, level, findings, days ago)
            "c00000000001": ("aka", "QIZIL", [finding("R-A", "QIZIL", [16])], 1),
            "c00000000002": ("aka", "SARIQ", [finding("R-B", "SARIQ", [16, 18])], 2),
            "c00000000003": ("aka", "SARIQ", [finding("R-C", "SARIQ", [18])], 3),
            "c00000000004": ("aka", "QIZIL", [finding("R-D", "QIZIL", [5])], 1),  # rejected: "Asossiz"
            "c00000000005": ("aka", "SARIQ", [finding("R-IDENT", "SARIQ", [18])], 1),  # cancelled by the system
            "c00000000006": ("aka", "SARIQ", [finding("R-IDENT", "SARIQ", [18]), finding("R-E", "SARIQ", [21])], 1),
            "c00000000007": ("noaniq", "SARIQ", [finding("R-F", "SARIQ", [21])], 1),  # noaniq post: no alert
            "c00000000008": ("noaniq", "YASHIL", [], 1),
            "c00000000009": ("aka", "YASHIL", [], 40),  # older than 30 days: not in "material"
        }
        for rid, (ch, level, fs, days) in reports.items():
            rep = {"id": rid, "daraja": level, "matn": "x", "topilmalar": fs, "kanal": ch, "yaratilgan": iso(days),
                   "kirish_turi": "havola", "dalil": {"manba": "kuzatuv", "platforma": "instagram"}}
            (d / "reports" / f"{rid}.json").write_text(json.dumps(rep), encoding="utf-8")
        alerts = {"a00000000001": ("c00000000001", "yangi", None),
                  "a00000000002": ("c00000000002", "korilmoqda", None),
                  "a00000000003": ("c00000000003", "tasdiqlangan", None),
                  "a00000000004": ("c00000000004", "rad_etilgan", None),
                  "a00000000005": ("c00000000005", "bekor_qilindi", None),
                  "a00000000006": ("c00000000006", "yangi", {"olib_tashlandi": ["R-IDENT"]})}
        for aid, (rid, st, re) in alerts.items():
            self.m._save(f"alerts/{aid}.json", {
                "id": aid, "holat": st, "oqilgan": False, "kanal": "aka", "platforma": "instagram", "post_id": aid,
                "hisobot_id": rid, "yaratilgan": json.loads((d / "reports" / f"{rid}.json").read_text())["yaratilgan"],
                "material": {}, "izoh": None, **({"qayta_baholash": re} if re else {})})

    def tearDown(self):
        self.tmp.cleanup()

    def test_sources_panel_and_queue_agree(self):
        q = self.m.alerts()
        nav = q["sanoqlar"]["navbat"]
        self.assertEqual(nav, {"ochiq": 3, "ochiq_qizil": 1, "ochiq_sariq": 2, "tasdiqlangan": 1, "ehtimol": 0})
        faol = self.m.alerts(holat="faol")["bildirishnomalar"]
        self.assertEqual(len(faol), nav["ochiq"])  # the queue shows exactly the open count
        self.assertEqual(sum(r["daraja"] == "QIZIL" for r in faol), nav["ochiq_qizil"])
        src = {r["id"]: r for r in self.m.sources()}
        self.assertEqual(sum(r["ochiq"] for r in src.values()), nav["ochiq"])
        self.assertEqual(sum(r["ochiq_qizil"] for r in src.values()), nav["ochiq_qizil"])
        self.assertEqual(sum(r["qoidabuzarlik"] for r in src.values()), nav["tasdiqlangan"])
        aka = src["ig-aka"]
        self.assertEqual(aka["bildirishnomalar"], 4)  # the rejected and the cancelled one are not counted
        self.assertEqual((aka["ochiq"], aka["ochiq_qizil"], aka["ochiq_sariq"], aka["qoidabuzarlik"]), (3, 1, 2, 1))
        for r in q["bildirishnomalar"]:  # the source block on every alert: the same numbers
            self.assertEqual((r["manba"]["ochiq"], r["manba"]["qoidabuzarlik"]), (3, 1))

    def test_rejected_and_cancelled_count_nowhere(self):
        arts = {x["modda"]: x for x in self.m.alerts()["sanoqlar"]["moddalar_7kun"]}
        self.assertNotIn(5, arts)  # only in the rejected alert
        self.assertEqual(arts[16], {"modda": 16, "shubha": 2, "tasdiqlangan": 0})
        self.assertEqual(arts[18], {"modda": 18, "shubha": 1, "tasdiqlangan": 1})  # re-evaluated R-IDENT not counted
        self.assertEqual(arts[21], {"modda": 21, "shubha": 1, "tasdiqlangan": 0})
        rows = {r["id"]: r for r in self.m.alerts()["bildirishnomalar"]}
        self.assertEqual(rows["a00000000006"]["takroriy"], 2)  # 001, 002 earlier; not the rejected/cancelled ones

    def test_material_is_the_history(self):
        src = {r["id"]: r for r in self.m.sources()}
        self.assertEqual(src["ig-aka"]["tekshirilgan"], 6)  # the 40-day-old report is outside 30 days
        n = src["ig-noaniq"]
        self.assertEqual((n["tekshirilgan"], n["ochiq"], n["qoidabuzarlik"], n["bildirishnomasiz"]), (2, 0, 0, 1))
        self.assertEqual(src["ig-toza"]["tekshirilgan"], 0)
        rows = self.svc.history(limit=100)["hisobotlar"]  # the Tarix page
        self.assertEqual(sum(r.get("kanal") == "noaniq" for r in rows), n["tekshirilgan"])


if __name__ == "__main__":
    unittest.main()
