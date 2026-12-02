"""Ad category classifier ("Model A", docs/10) - runtime part.

Two kinds of saved models (scripts/train_classifier.py):
  * "tfidf": TF-IDF (char + word n-grams on the folded text) + logistic regression. Fast, explainable.
  * "embedding": multilingual sentence embeddings (sentence-transformers) + logistic regression.

Labels = product categories of data/golden/README.md + "reklama_emas" (not an ad).
The rule engine can take the probabilities as extra category evidence (hybrid mode):
    engine.analyze(text, extra_categories=model.predict_proba_dict(text))
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .normalize import fold

_URL = re.compile(r"https?://\S+|\bt\.me/\S+|\bwww\.\S+")
_PHONE = re.compile(r"\+?998[\s\-()]*\d{2}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}|\b\d{2}[\s\-]\d{3}[\s\-]\d{2}[\s\-]\d{2}\b")
_HANDLE = re.compile(r"@\w+")
_DIGITS = re.compile(r"\d")


@lru_cache(maxsize=8)
def _mask_re(mask: tuple[str, ...]):
    if not mask:
        return None
    alts = sorted({m for m in mask if m}, key=len, reverse=True)
    return re.compile(r"\b(?:" + "|".join(re.escape(m) for m in alts) + r")\w*")


def preprocess(text: str, mask: tuple[str, ...] = ()) -> str:
    """Text fed to the model: folded (Latin, lower case, no apostrophes), URLs/phones/handles replaced
    by placeholders and digits by 0, so the model learns words and patterns, not concrete numbers.

    `mask` (folded words) are removed: channel and shop names, social-network footers and the paid-post
    marker, so the model cannot learn "which channel is this" instead of "what is advertised".
    """
    t = _URL.sub(" xurlx ", text or "")
    t = _PHONE.sub(" xtelx ", t)
    t = _HANDLE.sub(" xhandlex ", t)
    key = fold(t).key
    rx = _mask_re(tuple(mask))
    if rx is not None:
        key = rx.sub(" ", key)
    return _DIGITS.sub("0", key)


def mask_raw(text: str, mask: tuple[str, ...] = ()) -> str:
    """For the embedding model (it reads raw text): drop URLs, handles and masked names."""
    t = _URL.sub(" ", text or "")
    t = _HANDLE.sub(" ", t)
    if not mask:
        return t
    folded = fold(t)
    rx = _mask_re(tuple(mask))
    spans = [folded.to_original(*m.span()) for m in rx.finditer(folded.key)]
    for a, b in sorted(spans, reverse=True):
        t = t[:a] + " " + t[b:]
    return t


class CategoryModel:
    def __init__(self, bundle: dict):
        self.bundle = bundle
        self.kind = bundle["meta"]["type"]
        self.labels: list[str] = list(bundle["meta"]["labels"])
        self.clf = bundle["clf"]
        self.vectorizer = bundle.get("vectorizer")
        self.encoder_name = bundle["meta"].get("encoder")
        self.mask = tuple(bundle["meta"].get("mask") or ())
        self._encoder = None

    @property
    def meta(self) -> dict:
        return self.bundle["meta"]

    def _encoder_model(self):
        if self._encoder is None:
            from sentence_transformers import SentenceTransformer

            self._encoder = SentenceTransformer(self.encoder_name, device="cpu")
        return self._encoder

    def features(self, texts: list[str]):
        if self.kind == "tfidf":
            return self.vectorizer.transform([preprocess(t, self.mask) for t in texts])
        prefix = self.meta.get("encoder_prefix", "")
        return self._encoder_model().encode([prefix + mask_raw(t or "", self.mask) for t in texts],
                                            normalize_embeddings=True, batch_size=32, show_progress_bar=False)

    def predict_proba(self, texts: list[str]):
        return self.clf.predict_proba(self.features(texts))

    def predict_proba_dict(self, text: str) -> dict[str, float]:
        p = self.predict_proba([text])[0]
        return {lbl: float(v) for lbl, v in zip(self.clf.classes_, p)}

    def predict(self, text: str) -> str:
        p = self.predict_proba_dict(text)
        return max(p, key=p.get)

    def explain(self, text: str, k: int = 8) -> list[tuple[str, float]]:
        """XAI for the TF-IDF model: the n-grams that pushed the predicted class up the most."""
        if self.kind != "tfidf":
            return []
        import numpy as np

        x = self.vectorizer.transform([preprocess(text, self.mask)])
        probs = self.clf.predict_proba(x)[0]
        ci = int(np.argmax(probs))
        coef = self.clf.coef_[ci] if self.clf.coef_.shape[0] > 1 else self.clf.coef_[0]
        row = x.tocoo()
        contrib = [(int(j), float(v * coef[j])) for j, v in zip(row.col, row.data)]
        contrib.sort(key=lambda t: t[1], reverse=True)
        names = self.vectorizer.get_feature_names_out()
        return [(str(names[j]), round(w, 4)) for j, w in contrib[:k] if w > 0]


@lru_cache(maxsize=4)
def load_model(path: str) -> CategoryModel:
    import joblib

    return CategoryModel(joblib.load(Path(path)))
