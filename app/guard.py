"""Citation guard for LLM findings (docs/13, 6-bo'lim, 1-band; idea from Datamin-D, MIT).

An LLM may invent a rule id, an article or a quote. Every LLM finding is checked before it is shown:
  * the rule id must exist in knowledge/rules.yaml;
  * the article must be one of the rule's articles;
  * the quote (if any) must appear verbatim in data/law/orq776_uz_latn.json (app/law.py).
A finding that fails any check is NOT shown as the LLM wrote it: it becomes SARIQ with a note
"tasdiqlanmadi, inspektor tekshirsin". The citation shown to the inspector always comes from the JSON,
never from the LLM text. An LLM finding can never be more severe than the rule's own level.
"""
from __future__ import annotations

from dataclasses import dataclass

from .rules import LEVEL_RANK, Finding, RuleEngine, Span


@dataclass
class GuardResult:
    finding: Finding | None
    ok: bool
    problems: list[str]


def check_llm_finding(engine: RuleEngine, item: dict, text: str = "") -> GuardResult:
    """item: {"qoida_id", "modda", "iqtibos", "daraja", "parcha", "izoh"} as returned by the LLM."""
    problems: list[str] = []
    rid = str(item.get("qoida_id") or "").strip()
    rule = engine.rules_by_id.get(rid)
    if rule is None:
        return GuardResult(None, False, [f"noma'lum qoida ID: {rid!r} (tashlandi)"])
    article = item.get("modda")
    try:
        article = int(article) if article is not None and str(article).strip() else None
    except ValueError:
        problems.append(f"modda raqam emas: {article!r}")
        article = None
    if article is not None and article not in rule.articles:
        problems.append(f"{rid} uchun {article}-modda emas (qoida moddalari: {rule.articles})")
    quote = str(item.get("iqtibos") or "").strip()
    if quote and not engine.law.verify_quote(quote, article if article in rule.articles else None):
        problems.append("iqtibos qonun matnida so'zma-so'z topilmadi")

    level = str(item.get("daraja") or rule.level).upper()
    if level not in LEVEL_RANK:
        level = rule.level
    if LEVEL_RANK[level] > LEVEL_RANK[rule.level]:
        level = rule.level  # the LLM cannot raise severity above the rule
    if problems:
        level = "SARIQ"

    spans: list[Span] = []
    frag = str(item.get("parcha") or "").strip()
    if frag and text:
        i = text.find(frag)
        if i >= 0:
            spans.append(Span(i, i + len(frag), frag))
        else:
            problems.append("parcha reklama matnida topilmadi")

    expl = str(item.get("izoh") or rule.explanation).strip()
    if problems:
        expl = f"LLM topilmasi tasdiqlanmadi ({'; '.join(problems)}): inspektor tekshirsin. {expl}"
    f = Finding(
        rule.id, rule.title, rule.articles, level, list(rule.citations), spans, "llm", "match", ["llm"],
        0.5 if problems else 0.75, expl, rule.recommendation, engine._sanction(rule.sanction, rule.sanction_note),
        question=rule.question, precedents=engine.precedents.get(rule.id, []),
    )
    return GuardResult(f, not problems, problems)
