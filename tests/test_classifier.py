"""Classifier training/prediction on a tiny synthetic set (the real data is data/train/raw)."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_train():
    if "train_classifier" in sys.modules:
        return sys.modules["train_classifier"]
    spec = importlib.util.spec_from_file_location("train_classifier", ROOT / "scripts" / "train_classifier.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["train_classifier"] = mod
    spec.loader.exec_module(mod)
    return mod


CREDIT = ["Kredit {n} daqiqada, foiz stavkasi yillik 2{n}%", "Mikroqarz onlayn: {n} mln so'mgacha kartangizga",
          "Ipoteka va avtokredit, boshlang'ich to'lov {n}0%", "Кредит наличными до {n}0 млн сум"]
REALTY = ["{n} xonali kvartira sotiladi, Yunusobod, {n}5 kv.m", "Gentra 201{n}, probeg {n}0 000 km, kraska toza",
          "Hovli sotiladi, {n} sotix, gaz va suv bor", "Продается {n}-комнатная квартира, ремонт"]
NEWS = ["Prezident {n}-sonli qarorni imzoladi, batafsil saytda", "Futbol: «Paxtakor» {n}:1 hisobida g'alaba qozondi",
        "Ob-havo: ertaga {n} daraja iliq bo'ladi", "Сенат одобрил {n} поправок в законодательство"]


class TestClassifier(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tr = _load_train()
        texts, labels = [], []
        for n in range(1, 8):
            for lbl, tmpl in (("moliya_kredit", CREDIT), ("kochmas_mulk_avto", REALTY), ("reklama_emas", NEWS)):
                for t in tmpl:
                    texts.append(t.format(n=n))
                    labels.append(lbl)
        cls.bundle, cls.metrics = tr.train("tfidf", texts, labels, "", 0.25)
        from app.classifier import CategoryModel

        cls.model = CategoryModel(cls.bundle)

    def test_learns_simple_classes(self):
        self.assertGreater(self.metrics["accuracy"], 0.8)
        self.assertEqual(self.model.predict("Tez kredit 15 daqiqada, foizsiz"), "moliya_kredit")
        self.assertEqual(self.model.predict("3 xonali kvartira sotiladi, Chilonzor"), "kochmas_mulk_avto")
        p = self.model.predict_proba_dict("Prezident yangi qarorni imzoladi")
        self.assertAlmostEqual(sum(p.values()), 1.0, places=5)
        self.assertEqual(max(p, key=p.get), "reklama_emas")

    def test_explain_returns_ngrams(self):
        exp = self.model.explain("Kredit 5 daqiqada kartangizga")
        self.assertTrue(exp)
        self.assertTrue(any("kredit" in term for term, _ in exp))

    def test_save_and_load(self):
        import joblib

        from app.classifier import load_model

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.joblib"
            joblib.dump(self.bundle, p)
            m = load_model(str(p))
            self.assertEqual(m.predict("Kredit 5 daqiqada"), "moliya_kredit")

    def test_hybrid_category_from_model(self):
        from app.rules import get_engine

        eng = get_engine()
        text = "Tez pul: 15 daqiqada kartangizga, hujjatsiz"  # no lexicon word for the category
        self.assertNotEqual(eng.analyze(text).primary_category, "moliya_kredit")
        res = eng.analyze(text, extra_categories=self.model.predict_proba_dict(text))
        self.assertEqual(res.primary_category, "moliya_kredit")


if __name__ == "__main__":
    unittest.main()
