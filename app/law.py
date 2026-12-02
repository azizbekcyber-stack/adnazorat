"""Access to the law text. Every citation shown to the inspector comes verbatim from
data/law/orq776_uz_latn.json - never from memory and never from an LLM.

A rule in knowledge/rules.yaml refers to a paragraph by article number + a short *anchor* (a
substring copied from that paragraph). The anchor must match exactly one paragraph of the
article; otherwise loading fails. The citation text is the full paragraph(s) from the JSON.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .normalize import unify_apostrophes

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LAW_PATH = ROOT / "data" / "law" / "orq776_uz_latn.json"
JOINER = " […] "


class CitationError(ValueError):
    pass


@dataclass(frozen=True)
class Citation:
    article: int
    article_title: str
    paragraphs: tuple[int, ...]  # 0-based indices in the JSON paragraph list of the article
    parts: tuple[str, ...]  # verbatim paragraph texts

    @property
    def text(self) -> str:
        return JOINER.join(self.parts)

    @property
    def label(self) -> str:
        return f"{self.article}-modda"

    def to_dict(self) -> dict:
        return {
            "modda": self.article,
            "modda_nomi": self.article_title,
            "paragraflar": list(self.paragraphs),
            "iqtibos": self.text,
        }


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", unify_apostrophes(s)).strip()


class Law:
    def __init__(self, path: str | Path = DEFAULT_LAW_PATH):
        self.path = Path(path)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.articles: dict[int, dict] = {a["article"]: a for a in data["articles"]}
        self._norm_paras = {
            n: [_norm(p) for p in a["paragraphs"]] for n, a in self.articles.items()
        }

    def article(self, n: int) -> dict:
        try:
            return self.articles[n]
        except KeyError:
            raise CitationError(f"{n}-modda qonunda yo'q ({self.path.name})") from None

    def find_paragraph(self, article: int, anchor: str) -> int:
        """Index of the single paragraph of `article` that contains `anchor`."""
        self.article(article)
        a = _norm(anchor)
        hits = [i for i, p in enumerate(self._norm_paras[article]) if a in p]
        if len(hits) != 1:
            raise CitationError(
                f"{article}-modda: langar {anchor!r} {len(hits)} ta paragrafda topildi (1 ta bo'lishi kerak)"
            )
        return hits[0]

    def cite(self, article: int, anchors: list[str] | tuple[str, ...]) -> Citation:
        art = self.article(article)
        idx = tuple(self.find_paragraph(article, a) for a in anchors)
        if list(idx) != sorted(idx):
            raise CitationError(f"{article}-modda: langarlar matndagi tartibda emas: {anchors}")
        return Citation(article, art["title"], idx, tuple(art["paragraphs"][i] for i in idx))

    def verify_quote(self, quote: str, article: int | None = None, min_part: int = 12) -> bool:
        """True if `quote` appears verbatim in the law (whitespace and apostrophes normalized).

        Quotes may skip text with "…", "[…]" or "..."; every part must then appear, in order,
        inside the same article. Used to drop LLM findings that cite text not in the law.
        """
        parts = [_norm(p) for p in re.split(r"\s*(?:\[…\]|\[\.\.\.\]|…|\.\.\.)\s*", quote)]
        parts = [p for p in parts if p]
        if not parts or any(len(p) < min_part for p in parts):
            return False
        arts = [article] if article is not None else list(self.articles)
        for n in arts:
            if n not in self._norm_paras:
                continue
            body = " ".join(self._norm_paras[n])
            pos = 0
            for p in parts:
                k = body.find(p, pos)
                if k < 0:
                    break
                pos = k + len(p)
            else:
                return True
        return False


@lru_cache(maxsize=4)
def load_law(path: str | None = None) -> Law:
    return Law(path or DEFAULT_LAW_PATH)
