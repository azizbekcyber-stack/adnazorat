"""Post type for the channel monitor: reklama / oddiy / noaniq (Instagram and Telegram posts).

1. Signals (rules, free): price/currency, promo code, discount, "order / contact / link in profile", phone, a mention
   of another account (@), ad hashtags (#reklama #ad #hamkorlik #реклама ...). Every signal is stored with its quote.
   Commercial evidence (COMMERCIAL): promo code, link / "link in profile", price, sponsor words, a call to buy or
   order. A blogger's "reklama" without it becomes "noaniq" (analysed, no alert); a brand's own account is exempt.
2. LLM classification (the configured provider, temperature 0 where the provider supports it, JSON schema).
   Input: source type (brend | bloger | ommaviy_kanal), caption, cover OCR text, the transcript of the whole video (up to TRANSCRIPT_S), the
   signals. Every evidence quote must be found in the input text (normalised); otherwise the post is "noaniq".
   A broken answer (not JSON, wrong fields) is also "noaniq". No LLM (rules mode or error): rules decide.
3. Decision: reklama -> full analysis and an alert if QIZIL/SARIQ; noaniq -> analysed, no alert, listed as
   "Noaniq"; oddiy -> not analysed, listed as "Oddiy" (with the reason).
4. Hidden ad rule (R-IDENT, 18-m.) applies only when: source bloger or ommaviy_kanal, reklama_shakli
   homiylik_integratsiya or hamkorlik_havola, belgi_bor false. Never to a brand account's own product
   (oz_mahsuloti). See ident_applies().
"""
from __future__ import annotations

import json
import re
from typing import Any

from .normalize import unify_apostrophes

SOURCE_TYPES = ("brend", "bloger", "ommaviy_kanal")
TYPES = ("reklama", "oddiy", "noaniq")
FORMS = ("oz_mahsuloti", "homiylik_integratsiya", "hamkorlik_havola")
HIDDEN_AD_FORMS = ("homiylik_integratsiya", "hamkorlik_havola")
# the whole video's speech (up to 3 min, the video analysis limit): an integration in the middle of a reel
# (e.g. a Coca-Cola ad at 0:45-1:00 of a 74 s sketch) is not in the first 30 s, which made such posts "oddiy"
TRANSCRIPT_S = 180.0

# ------------------------------------------------------------------------------------------ signals

AD_HASHTAG_RE = re.compile(r"#(?:reklama|rekl\w*|ad|ads|sponsored|sponsor|hamkorlik|homiy\w*|реклама|партнерство|"
                           r"спонсор\w*)\b", re.I)
SIGNALS: dict[str, re.Pattern] = {
    "narx": re.compile(r"\b\d[\d\s.,]*\s?(?:so['ʻ’`]?m|сўм|сум|sum|uzs|руб|\$|usd|y\.?e\.?)(?!\w)|\$\s?\d|"
                       r"\bnarx\w*|\bцен\w*|\bстоимост\w*|"
                       # a price in words (speech): "qirq to'qqiz ming so'm", "1 mln so'mdan", "тысяч сум"
                       r"\bming\s+so['ʻ’`]?m\w*|\bmln\s+so['ʻ’`]?m\w*|\bmillion\s+so['ʻ’`]?m\w*|\bso['ʻ’`]?mdan\b|"
                       r"\bтысяч\w*\s+сум\w*", re.I),
    "promokod": re.compile(r"\bpromo\s?-?kod\w*|\bпромо\s?-?код\w*|\bpromo\s?code\b|\bkupon\w*|\bкупон\w*", re.I),
    "chegirma": re.compile(r"\bchegirma\w*|\bскидк\w*|\bskidk\w*|\baksiya\w*|\bакци\w*|\bраспродаж\w*|"
                           r"-\s?\d{1,2}\s?%|\d{1,2}\s?%\s?(?:gacha|chegirma|скидк|off)", re.I),
    "buyurtma": re.compile(r"\bbuyurtma\w*|\bzakaz\w*|\bзаказ\w*|\bзакаж\w*|\bmurojaat\w*|\bобращ\w*|"
                           r"\bxarid\s+qil\w*|\bsotib\s+ol\w*|\bkup\w*\s|\bкупи\w*|\bdostavka\w*|\bдоставк\w*|"
                           r"\byetkazib\s+ber\w*|\b(?:buy|shop|order)\s+now\b|\bsotamiz\b|\bsotuvda\b|"
                           r"\bпрода[её]м\b|\bв\s+продаже\b", re.I),
    "havola": re.compile(r"(?:havola|link|ссылк\w*)\s+(?:(?:в|во|in|da)\s+)?(?:profil\w*|bio|шапк\w*|профил\w*)|"
                         r"\blink\s+in\s+bio\b|https?://\S+|\bwww\.\S+|\bt\.me/\S+|"
                         r"(?<![@\w.])[a-z0-9-]{2,}\.(?:uz|com|ru|shop|store)\b(?:/\S*)?", re.I),  # not @account.uz
    "homiylik": re.compile(r"\bhomiy\w*|\bhamkorlik\w*|\bsponsor\w*|\bспонсор\w*|\bреклам\w*|\bпартн[её]р\w*|"
                           r"\breklama\b|\bpartner\w*", re.I),
    "telefon": re.compile(r"(?:\+?998[\s\-()]*\d{2}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2})|"
                          r"(?:\b\d{2}[\s\-]\d{3}[\s\-]\d{2}[\s\-]\d{2}\b)"),
    "belgilash": re.compile(r"(?<![\w.@])@([A-Za-z0-9_][A-Za-z0-9_.]{1,29})"),
    "reklama_heshteg": AD_HASHTAG_RE,
}
# Commercial evidence: only these make a blogger's post an ad (and can support R-IDENT). A brand name alone,
# "obuna bo'ling", "like bosing", a phone or a mention is not evidence.
COMMERCIAL = ("narx", "promokod", "chegirma", "buyurtma", "havola", "homiylik", "reklama_heshteg")
STRONG = COMMERCIAL  # rules fallback: reklama
WEAK = ("telefon", "belgilash")  # rules fallback: noaniq
NO_EVIDENCE = ("Tijoriy manfaat dalili yo'q (promokod, havola, narx, homiylik belgisi, xarid chaqirig'i): "
               "faqat brend tilga olingan yoki obuna/like chaqirig'i. Bildirishnoma yaratilmaydi.")


def signals(text: str, own: list[str] | None = None) -> list[dict]:
    """-> [{"belgi", "iqtibos"}] in text order. own: the source's own names (a mention of itself is not a signal)."""
    own_keys = {o.lower().lstrip("@") for o in (own or []) if o}
    out, seen = [], set()
    for name, rx in SIGNALS.items():
        for m in rx.finditer(text or ""):
            quote = m.group(0).strip()
            if name == "belgilash" and m.group(1).lower().rstrip(".") in own_keys:
                continue
            key = (name, quote.lower())
            if quote and key not in seen:
                seen.add(key)
                out.append({"belgi": name, "iqtibos": quote, "_pos": m.start()})
    out.sort(key=lambda s: s["_pos"])
    for s in out:
        s.pop("_pos")
    return out


# ------------------------------------------------------------------------------------------ LLM

PROMPT = (
    "Classify this social media post for an advertising regulator. reklama = promotes a product/service/brand for "
    "commercial benefit (own products on a brand account; any brand mention with price, promo code, link, call to "
    "buy, or sponsorship on a blogger account). oddiy = no commercial promotion (personal content, news, "
    "entertainment, greetings without products). noaniq = brand appears but commercial intent is unclear. "
    "Also noaniq, not oddiy: a single brand's product that people pay for (cosmetics, food, clothes, gadgets, a "
    "financial, betting or paid service) is shown and its benefits are described, even without a price, link or "
    "the word 'reklama' (a possible native integration). Explaining a free feature of an app or platform "
    "(Telegram, Instagram, YouTube) is oddiy. Quote "
    "evidence verbatim from the input. Do not judge legality.\n\n"
    "Fields: turi (reklama | oddiy | noaniq); reklama_shakli: oz_mahsuloti (the account's own product or service), "
    "homiylik_integratsiya (a paid/sponsored integration of another brand), hamkorlik_havola (a partner or affiliate "
    "link or code), or null; reklama_beruvchi: the advertised brand or null; belgi_bor: true if the post is marked "
    "as advertising (#reklama, #ad, 'reklama', 'homiy', 'hamkorlik', 'реклама', 'партнер'); dalil: short verbatim "
    "quotes copied exactly from the input (empty for oddiy); sabab: one sentence in Uzbek (Latin); ishonch: 0-1. "
    "Answer with JSON only."
)

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "turi": {"type": "string", "enum": list(TYPES)},
        "reklama_shakli": {"anyOf": [{"type": "string", "enum": list(FORMS)}, {"type": "null"}]},
        "reklama_beruvchi": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "belgi_bor": {"type": "boolean"},
        "dalil": {"type": "array", "items": {"type": "string"}},
        "sabab": {"type": "string"},
        "ishonch": {"type": "number"},
    },
    "required": ["turi", "reklama_shakli", "reklama_beruvchi", "belgi_bor", "dalil", "sabab", "ishonch"],
    "additionalProperties": False,
}


def _norm(text: str) -> str:
    t = unify_apostrophes(text or "").lower()
    t = re.sub(r"[«»“”„\"]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def build_input(source_type: str, caption: str, ocr_text: str, transcript: str, sigs: list[dict]) -> str:
    sig_lines = "\n".join(f"- {s['belgi']}: {s['iqtibos']}" for s in sigs) or "- (yo'q)"
    return (f"<manba_turi>{source_type}</manba_turi>\n<caption>\n{caption or ''}\n</caption>\n"
            f"<muqova_ocr>\n{ocr_text or ''}\n</muqova_ocr>\n<transkript_30s>\n{transcript or ''}\n</transkript_30s>\n"
            f"<belgilar>\n{sig_lines}\n</belgilar>")


def validate(data: Any, input_text: str) -> tuple[dict, list[str]]:
    """LLM answer -> (tasnif, problems). Wrong shape -> ValueError. A quote not in the input -> turi noaniq."""
    if not isinstance(data, dict):
        raise ValueError("javob obyekt emas")
    turi = data.get("turi")
    if turi not in TYPES:
        raise ValueError(f"turi noto'g'ri: {turi!r}")
    shakl = data.get("reklama_shakli")
    if shakl in ("", "null", "none"):
        shakl = None
    if shakl is not None and shakl not in FORMS:
        raise ValueError(f"reklama_shakli noto'g'ri: {shakl!r}")
    dalil = data.get("dalil") or []
    if not isinstance(dalil, list) or not all(isinstance(x, str) for x in dalil):
        raise ValueError("dalil ro'yxat emas")
    if not isinstance(data.get("belgi_bor"), bool):
        raise ValueError("belgi_bor bool emas")
    try:
        ishonch = max(0.0, min(1.0, float(data.get("ishonch"))))
    except (TypeError, ValueError):
        raise ValueError("ishonch son emas") from None
    who = data.get("reklama_beruvchi")
    out = {"turi": turi, "reklama_shakli": shakl if turi != "oddiy" else None,
           "reklama_beruvchi": who if isinstance(who, str) and who.strip() else None,
           "belgi_bor": data["belgi_bor"], "dalil": [d.strip() for d in dalil if d.strip()],
           "sabab": str(data.get("sabab") or "").strip(), "ishonch": round(ishonch, 2)}
    problems = []
    hay = _norm(input_text)
    missing = [d for d in out["dalil"] if _norm(d) not in hay]
    if missing:
        problems.append("kirish matnida yo'q iqtibos: " + "; ".join(f"«{d[:80]}»" for d in missing))
    if turi == "reklama" and not out["dalil"]:
        problems.append("reklama deyilgan, lekin dalil iqtibosi yo'q")
    if problems:
        out.update({"turi": "noaniq", "llm_turi": turi, "ishonch": min(out["ishonch"], 0.5),
                    "sabab": "LLM dalili tekshiruvdan o'tmadi: " + problems[0]})
    return out, problems


def rules_type(source_type: str, sigs: list[dict]) -> dict:
    """No LLM: strong signal -> reklama, only phone/mention -> noaniq, nothing -> oddiy. The form is set only for a
    brand account (own product); a blogger's form stays unknown, so R-IDENT is not applied without the LLM."""
    names = {s["belgi"] for s in sigs}
    strong = [s for s in sigs if s["belgi"] in STRONG]
    if strong:
        turi, sabab = "reklama", "Tijoriy belgilar bor: " + ", ".join(sorted({s["belgi"] for s in strong}))
    elif names & set(WEAK):
        turi, sabab = "noaniq", "Faqat telefon yoki boshqa akkaunt belgilangan: tijoriy maqsad aniq emas"
    else:
        turi, sabab = "oddiy", "Tijoriy belgi topilmadi (narx, chegirma, promokod, buyurtma, reklama belgisi)"
    return {"turi": turi, "reklama_shakli": "oz_mahsuloti" if turi != "oddiy" and source_type == "brend" else None,
            "reklama_beruvchi": None, "belgi_bor": "reklama_heshteg" in names,
            "dalil": [s["iqtibos"] for s in strong][:5], "sabab": sabab, "ishonch": 0.6 if strong else 0.4}


def classify(backend, source_type: str, caption: str, ocr_text: str = "", transcript: str = "",
             own: list[str] | None = None) -> dict:
    """-> tasnif: {turi, reklama_shakli, reklama_beruvchi, belgi_bor, dalil, sabab, ishonch, belgilar, manba,
    muammolar?, llm?}. backend None -> rules. Never raises: an LLM error falls back to noaniq (full analysis)."""
    source_type = source_type if source_type in SOURCE_TYPES else "bloger"
    text = "\n".join(x for x in (caption, ocr_text, transcript) if x)
    sigs = signals(text, own)
    if backend is None:
        out = rules_type(source_type, sigs)
        out.update({"belgilar": sigs, "manba": "qoidalar"})
        return brand_rule(require_evidence(own_product(out, own), source_type, sigs), source_type)
    from .llm import LLMError

    user = build_input(source_type, caption, ocr_text, transcript, sigs)
    stats: dict[str, Any] = {"provayder": getattr(backend, "label", getattr(backend, "name", "llm"))}
    try:
        reply = backend.complete(PROMPT, user, SCHEMA)
        u = reply.usage or {}
        stats.update({"model": reply.model, "kirish_tokenlar": u.get("input_tokens", 0),
                      "chiqish_tokenlar": u.get("output_tokens", 0), "narx_usd": round(reply.cost_usd, 5),
                      "llm_ms": round(reply.ms, 1)})
        out, problems = validate(reply.data, user)
    except (LLMError, ValueError, TypeError, json.JSONDecodeError) as e:
        out = {"turi": "noaniq", "reklama_shakli": None, "reklama_beruvchi": None,
               "belgi_bor": any(s["belgi"] == "reklama_heshteg" for s in sigs), "dalil": [],
               "sabab": f"LLM javobi ishlatilmadi ({str(e)[:120]}): to'liq tahlil qilinadi", "ishonch": 0.0}
        problems = [str(e)[:200]]
        stats["xato"] = str(e)[:200]
    if any(s["belgi"] == "reklama_heshteg" for s in sigs):
        out["belgi_bor"] = True  # a hashtag in the text is a fact, the LLM cannot overrule it
    out.update({"belgilar": sigs, "manba": "llm", "llm": stats})
    if problems:
        out["muammolar"] = problems
    return brand_rule(require_evidence(own_product(out, own), source_type, sigs), source_type)


def commercial(sigs: list[dict]) -> list[dict]:
    return [s for s in sigs if s["belgi"] in COMMERCIAL]


def require_evidence(out: dict, source_type: str, sigs: list[dict]) -> dict:
    """A blogger's or public channel's "reklama" without commercial evidence -> noaniq (no alert). A brand's own
    account is commercial by itself (its posts are its ads) and is not downgraded."""
    ev = commercial(sigs)
    out["tijoriy_dalil"] = [s["iqtibos"] for s in ev][:8]
    if out["turi"] == "reklama" and not ev and source_type != "brend":
        out.update({"turi": "noaniq", "llm_turi": out.get("llm_turi") or "reklama", "sabab": NO_EVIDENCE,
                    "ishonch": min(out.get("ishonch") or 0.0, 0.5)})
    return out


BRAND_REASON = ("Brendning o'z akkaunti: undagi post shu brendning reklamasi (o'z mahsuloti). "
                "Model javobi «noaniq» edi — asl javob saqlangan.")


def brand_rule(out: dict, source_type: str | None) -> dict:
    """A brand's own account (source type "brend", from the registry or the form): a "noaniq" post is its own ad
    -> reklama / oz_mahsuloti. The model's original answer is kept in "llm_asl" (shown in the report). Idempotent."""
    if source_type != "brend" or out.get("turi") != "noaniq":
        return out
    out["llm_asl"] = {k: out.get(k) for k in ("turi", "reklama_shakli", "reklama_beruvchi", "sabab", "ishonch")}
    out.update({"turi": "reklama", "reklama_shakli": "oz_mahsuloti", "sabab": BRAND_REASON, "brend_qoidasi": True})
    return out


def own_product(out: dict, own: list[str] | None) -> dict:
    """The advertiser is the account owner (Alif Shop on alifshop.uz) -> its own product, whatever the source type
    and whatever the LLM called it: never a sponsorship, so never a hidden ad (R-IDENT)."""
    from .video_ads import advertiser_is_owner

    if out.get("reklama_shakli") in HIDDEN_AD_FORMS and advertiser_is_owner(out.get("reklama_beruvchi"), own or []):
        out["llm_reklama_shakli"] = out["reklama_shakli"]
        out["reklama_shakli"] = "oz_mahsuloti"
    return out


def ident_applies(source_type: str | None, tasnif: dict | None) -> bool | None:
    """R-IDENT (hidden ad) for a classified post: True only for bloger / ommaviy_kanal + reklama with commercial
    evidence + sponsorship or partner link + no ad marker. None: no classification (manual upload)."""
    if not tasnif:
        return None
    return bool(source_type in ("bloger", "ommaviy_kanal") and tasnif.get("turi") == "reklama"
                and tasnif.get("tijoriy_dalil") and tasnif.get("reklama_shakli") in HIDDEN_AD_FORMS
                and tasnif.get("belgi_bor") is False)


def apply_ident(engine, res, ident: bool | None, who: str | None = None) -> str | None:
    """Text/image analysis result + the classification decision. False: R-IDENT is removed (also an LLM-proposed
    one); True: R-IDENT is added if missing. -> a note for the report, or None."""
    from .video_ads import HIDDEN_AD_RULE, drop_rule, hidden_ad_finding

    if ident is None:
        return None
    if ident is False:
        return "Yashirin reklama (R-IDENT) qo'llanmadi: post tasnifi bo'yicha shartlar yo'q" \
            if drop_rule(engine, res, HIDDEN_AD_RULE) else None
    if any(f.rule_id == HIDDEN_AD_RULE for f in res.findings):
        return None
    f = hidden_ad_finding(engine, {"boshlanish_s": 0.0, "tugash_s": 0.0, "reklama_beruvchi": who})
    if f is None:
        return None
    f.explanation = (f"Yashirin reklama ehtimoli: blogerning postida boshqa brend ({who or 'nomaʼlum'}) "
                     "reklamasi \"reklama\" yoki \"hamkorlik\" deb belgilanmagan (post tasnifi).")
    engine.add_finding(res, f)
    return None
