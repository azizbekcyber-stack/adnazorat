"""Native integration (an ad without the words "reklama" / "homiy"): a blogger shows and praises one brand's product.

Six signals, each counted only with verified evidence (a quote found in the caption / transcript / screen text, or
the frame times where the brand was read):
  a  the same brand is read on screen in >= 2 frames (OCR, also mirrored text; no product recognition in images);
  b  the brand or product name is said in the speech or written in the caption (ASR errors: a phonetic match with
     the brand read on screen, e.g. "modelli" ~ MODAILY);
  c  a claim about the product's effect or benefit;
  d  the product is something you buy (goods or a paid service), not a free platform feature;
  e  the caption tags the brand (@brand or #brand);
  f  the brand comes back in the account's last 30 posts (stored reports of the source).
a, b, e, f are computed here; c and d come from the LLM (structured answer, temperature 0, every quote checked) or,
without an LLM, from word lists. >= THRESHOLD verified signals -> "yashirin_reklama_ehtimoli": a hidden ad is likely,
the payment fact has to be established (contract) before Article 18 applies; no level, no fine by itself.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

THRESHOLD = 3
CATEGORY = "yashirin_reklama_ehtimoli"
SIGNALS = {
    "a": "Bitta brend kadrlarda kamida 2 marta ko'rinadi",
    "b": "Brend yoki mahsulot nomi nutqda yoki izohda (caption) aytilgan",
    "c": "Mahsulot samarasi yoki foydasi haqida da'vo",
    "d": "Sotib olinadigan tovar yoki xizmat (bepul platforma funksiyasi emas)",
    "e": "Izohda brend @tegi yoki #brend",
    "f": "Akkauntning oxirgi 30 postida shu brend takrorlanadi",
}
TODO = ("Brend yoki blogerdan reklama shartnomasini (to'lov yoki bepul mahsulot evaziga kelishuv) so'rang. "
        "Tasdiqlansa — 18-modda (reklama boshqa axborotdan ajratilmagan).")
# free platforms / their features: talking about them is not advertising a product you buy
PLATFORMS = ("telegram", "instagram", "youtube", "tiktok", "whatsapp", "facebook", "threads", "twitter", "google",
             "gmail", "chatgpt", "android", "ios")
STOP_WORDS = ("reklama", "obuna", "like", "subscribe", "salom", "assalomu", "alaykum", "video", "reels", "story",
              "bugun", "hammaga", "uchun", "bilan", "london", "yangilik", "yangiliklar", "xabar", "xabarlar", "news",
              "novosti", "новости", "efir", "live", "jonli", "sport", "ob-havo", "сегодня", "today", "toshkent")
EFFECT_RE = re.compile(
    r"yordam ber|tiniq|ajin|namlantir|namla|yaxshila|natija|samara|effekt|foyda|tozala|yoshart|mustahkam|"
    r"quruq|qurish|silliq|porloq|tez ta'sir|ozdir|helps|result|effect|помога|эффект|результат|увлажн|морщин|"
    r"сияни|чист|омолож", re.I)
PRODUCT_RE = re.compile(
    r"\b(krem|serum|syvorotka|sivorotka|toner|tonik|penka|loson|shampun|parfyum|atir|pomada|tush|kosmetika|"
    r"krossovka|kiyim|ko'ylak|sumka|soat|telefon|naushnik|kurs|xizmat|klinika|restoran|kafe|do'kon|magazin|"
    r"ichimlik|vitamin|tabletka|choy|kofe|крем|сыворот|тонер|пенка|шампун|парфюм|помад|кроссов|курс|клиник)\w*",
    re.I)


# ---------------------------------------------------------------------------------------------------------------
# text helpers
# ---------------------------------------------------------------------------------------------------------------

def _fold(text: str) -> str:
    from .normalize import fold_key

    return fold_key(text or "")


def phon(word: str) -> str:
    """A rough sound key of a word: Latin letters, similar letters merged, doubled letters collapsed."""
    w = _fold(word)
    for a, b in (("ph", "f"), ("sh", "s"), ("ch", "c"), ("y", "i"), ("w", "v"), ("x", "h"), ("q", "k"), ("c", "k"),
                 ("'", ""), ("j", "j")):
        w = w.replace(a, b)
    w = re.sub(r"[^a-z]", "", w)
    return re.sub(r"(.)\1+", r"\1", w)


def skeleton(word: str) -> str:
    return re.sub(r"[aeiou]", "", phon(word))


def sounds_like(word: str, brand: str) -> bool:
    """ASR-tolerant match of a spoken word (or two joined words) with a brand read on screen."""
    from rapidfuzz import fuzz

    a, b = phon(word), phon(brand)
    if len(a) < 4 or len(b) < 4:
        return False
    if fuzz.ratio(a, b) >= 80:
        return True
    return skeleton(word) == skeleton(brand) and len(skeleton(brand)) >= 3 and fuzz.ratio(a, b) >= 60


def _stop(name: str) -> bool:
    return phon(name) in {phon(w) for w in STOP_WORDS}


def _words(text: str) -> list[str]:
    return re.findall(r"[\w'’]+", text or "")


def find_spoken(brand: str, text: str) -> str | None:
    """The word (or two joined words) of `text` that sounds like `brand`, or None."""
    ws = _words(text)
    for i, w in enumerate(ws):
        if sounds_like(w, brand):
            return w
        if i + 1 < len(ws) and sounds_like(w + ws[i + 1], brand):
            return f"{w} {ws[i + 1]}"
    return None


def quote_found(quote: str, source: str) -> bool:
    """A quote is evidence only if it is really in the source (folded text, small ASR/OCR differences allowed)."""
    from rapidfuzz import fuzz

    q, s = _fold(quote).strip(), _fold(source)
    if len(q) < 4:
        return False
    return q in s or fuzz.partial_ratio(q, s) >= 90


def _is_platform(name: str | None) -> bool:
    n = phon(name or "")
    return any(n == phon(p) or n.startswith(phon(p)) for p in PLATFORMS)


def _owned(name: str, owner: list[str]) -> bool:
    from rapidfuzz import fuzz

    n = phon(name)
    return any(o and (fuzz.ratio(n, phon(re.split(r"[_.]", o)[0])) >= 85 or n == phon(o)) for o in owner)


# ---------------------------------------------------------------------------------------------------------------
# inputs from a report
# ---------------------------------------------------------------------------------------------------------------

def inputs(report: dict) -> dict:
    """caption, speech segments [(t, text)], screen lines [{matn, vaqtlar, teskari}] of a video report."""
    v = report.get("video") or {}
    speech = [(float(s.get("boshlanish") or 0.0), s.get("matn") or "")
              for s in ((v.get("nutq") or {}).get("segmentlar") or [])]
    lines = []
    for ln in v.get("satrlar") or []:
        times = ln.get("vaqtlar")
        if times is None:  # an older report: frame indices only -> their times
            idx = {f["indeks"]: f["vaqt_s"] for f in v.get("kadrlar") or []}
            times = sorted({idx[k] for k in ln.get("kadrlar") or [] if k in idx}) or [ln.get("birinchi_vaqt_s")]
        lines.append({"matn": ln.get("matn") or "", "vaqtlar": [t for t in times if t is not None],
                      "teskari": bool(ln.get("teskari"))})
    return {"caption": (report.get("dalil") or {}).get("izoh_matn") or "", "speech": speech, "lines": lines}


def brand_candidates(inp: dict, owner: list[str], hint: str | None = None) -> list[dict]:
    """Brands read on screen (most frames first), then caption handles / tags, then the classifier's advertiser."""
    out: list[dict] = []
    for ln in inp["lines"]:
        name = ln["matn"].strip()
        letters = re.sub(r"[^A-Za-zА-Яа-яЁё]", "", name)
        # a brand is a name (1-2 words), not a sentence or an app's interface text
        if len(letters) < 4 or len(name.split()) > 2 or _stop(name) or _owned(name, owner):
            continue
        if len(set(ln["vaqtlar"])) < 2:  # a word read once on screen is not evidence of a brand ("Toza")
            continue
        out.append({"nomi": name, "kadrlar": len(ln["vaqtlar"]), "vaqtlar": ln["vaqtlar"], "manba": "kadr",
                    "teskari": ln["teskari"]})
    out.sort(key=lambda c: -c["kadrlar"])
    for m in re.finditer(r"[@#]?([A-Za-z][A-Za-z0-9_.]{3,})", inp["caption"]):
        raw = m.group(0).rstrip(".")  # a sentence's full stop is not part of a handle (domain-like names keep theirs)
        base = re.split(r"[_.]", raw.lstrip("@#"))[0]
        if (raw[0] in "@#" or "_" in raw or "." in raw) and len(base) >= 4 and not _owned(base, owner) \
                and not _stop(base):
            out.append({"nomi": base, "kadrlar": 0, "vaqtlar": [], "manba": "izoh", "teg": raw})
    if hint and not _owned(hint, owner):
        out.append({"nomi": hint, "kadrlar": 0, "vaqtlar": [], "manba": "tasnif"})
    return out


def pick_brand(cands: list[dict], inp: dict) -> dict | None:
    """The brand: a screen brand also found in the caption or speech wins; then the most frames; then the rest."""
    speech = " ".join(t for _, t in inp["speech"])
    for c in cands:
        if c["manba"] == "kadr" and (find_spoken(c["nomi"], inp["caption"]) or find_spoken(c["nomi"], speech)):
            return c
    return cands[0] if cands else None


# ---------------------------------------------------------------------------------------------------------------
# history (signal f)
# ---------------------------------------------------------------------------------------------------------------

def history_texts(data_dir: Path, channel: str | None, exclude: set[str], limit: int = 30) -> list[dict]:
    """The account's last `limit` other posts from the stored reports (monitor and link checks): {havola, matn}."""
    if not channel:
        return []
    rows = []
    for p in (Path(data_dir) / "reports").glob("*.json"):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        d = r.get("dalil") or {}
        if r.get("kanal") != channel or d.get("manba") == "fuqaro" or r.get("id") in exclude \
                or (d.get("havola") and d.get("havola") in exclude):
            continue
        rows.append({"havola": d.get("havola") or r.get("id"), "sana": d.get("post_sanasi") or r.get("yaratilgan") or "",
                     "matn": f"{d.get('izoh_matn') or ''}\n{(r.get('matn') or '')[:3000]}"})
    by_post: dict[str, dict] = {}
    for r in sorted(rows, key=lambda x: x["sana"], reverse=True):  # one row per post (re-analyses share a link)
        by_post.setdefault(r["havola"], r)
    return list(by_post.values())[:limit]


# ---------------------------------------------------------------------------------------------------------------
# LLM part (c, d)
# ---------------------------------------------------------------------------------------------------------------

SYSTEM = """You check a social media video for native advertising (an ad without the word "reklama").
You get the caption, the speech transcript (automatic, may contain recognition errors) and the text read on screen,
plus the brand seen on screen. Answer only from these inputs.

Report:
- "brend": the brand the video presents (null if none);
- "mahsulot": the product (null if none);
- "samara_davolari": claims about what the product does or how it benefits the user ("yuzim tiniq bo'ldi",
  "ajinlarni yo'qotadi"). Each item quotes the input EXACTLY (copy the words), with where it is from
  ("nutq" speech, "izoh" caption, "kadr" screen text). Empty list if there are none;
- "sotiladigan_tovar": is the product something people buy (goods or a paid service)? A free feature of an app or
  platform (a new Telegram or Instagram function) is NOT. Give a short reason and, if possible, an exact quote
  naming the product.
Do not invent quotes; a quote that is not in the input is discarded."""

NULL_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}  # the style app/llm.schema_check understands
SOURCE_KIND = {"type": "string", "enum": ["nutq", "izoh", "kadr"]}
SCHEMA = {
    "type": "object",
    "properties": {
        "brend": NULL_STR,
        "mahsulot": NULL_STR,
        "samara_davolari": {"type": "array", "items": {
            "type": "object", "properties": {"iqtibos": {"type": "string"}, "manba": SOURCE_KIND},
            "required": ["iqtibos", "manba"], "additionalProperties": False}},
        "sotiladigan_tovar": {"type": "object", "properties": {
            "bor": {"type": "boolean"}, "sabab": {"type": "string"}, "iqtibos": NULL_STR,
            "manba": {"anyOf": [SOURCE_KIND, {"type": "null"}]}},
            "required": ["bor", "sabab", "iqtibos", "manba"], "additionalProperties": False},
    },
    "required": ["brend", "mahsulot", "samara_davolari", "sotiladigan_tovar"],
    "additionalProperties": False,
}


def _llm(backend, inp: dict, brand: str | None) -> tuple[dict | None, dict]:
    user = (f"<brend_kadrda>{brand or ''}</brend_kadrda>\n<izoh>{inp['caption']}</izoh>\n<nutq>\n"
            + "\n".join(f"[{t:.0f}s] {s}" for t, s in inp["speech"])
            + "\n</nutq>\n<kadr_matni>\n" + "\n".join(f"[{', '.join(f'{t:.0f}s' for t in ln['vaqtlar'])}] {ln['matn']}"
                                                     for ln in inp["lines"]) + "\n</kadr_matni>")
    stats: dict[str, Any] = {"provayder": getattr(backend, "label", getattr(backend, "name", "llm"))}
    try:
        reply = backend.complete(SYSTEM, user, SCHEMA)
    except Exception as e:  # noqa: BLE001 - the rules decide c and d
        stats["xato"] = str(e)[:200]
        return None, stats
    u = reply.usage or {}
    stats.update({"model": reply.model, "narx_usd": round(reply.cost_usd, 5), "kirish_tokenlar": u.get("input_tokens", 0),
                  "chiqish_tokenlar": u.get("output_tokens", 0), "ms": round(reply.ms, 1)})
    return reply.data if isinstance(reply.data, dict) else None, stats


# ---------------------------------------------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------------------------------------------

def _source_of(quote: str, kind: str | None, inp: dict) -> tuple[str, float | None] | None:
    """Where a quote really is: (manba, time) or None. The stated kind is tried first, then the others."""
    kinds = [kind] if kind in ("nutq", "izoh", "kadr") else []
    for k in kinds + [x for x in ("nutq", "izoh", "kadr") if x not in kinds]:
        if k == "izoh" and quote_found(quote, inp["caption"]):
            return "izoh", None
        if k == "nutq":
            for t, s in inp["speech"]:
                if quote_found(quote, s):
                    return "nutq", t
            joined = " ".join(s for _, s in inp["speech"])
            if quote_found(quote, joined):
                return "nutq", next((t for t, s in inp["speech"] if quote_found(quote[:30], s)), None)
        if k == "kadr":
            for ln in inp["lines"]:
                if quote_found(quote, ln["matn"]):
                    return "kadr", (ln["vaqtlar"] or [None])[0]
    return None


def _signal(code: str, ok: bool, evidence: list[dict], note: str = "") -> dict:
    return {"kod": code, "nomi": SIGNALS[code], "bor": bool(ok and evidence), "dalil": evidence, "izoh": note}


def native_check(report: dict, *, owner: list[str] | None = None, hint: str | None = None,
                 history: list[dict] | None = None, backend=None) -> dict:
    """-> {"belgilar": [a..f], "soni": verified count, "brend", "mahsulot", "xulosa": CATEGORY | None, "manba",
    "llm"?, "nima_qilish": ...}. Pure apart from the optional LLM call."""
    owner = [o for o in (owner or []) if o]
    inp = inputs(report)
    cands = brand_candidates(inp, owner, hint)
    brand = pick_brand(cands, inp)
    name = brand["nomi"] if brand else None
    speech = " ".join(t for _, t in inp["speech"])
    data, stats = (_llm(backend, inp, name) if backend is not None and (name or speech) else (None, {}))
    said = (data or {}).get("brend")
    if said and not _owned(said, owner):  # the brand the LLM names wins when it is on screen too, or nothing else is
        on_screen = next((c for c in cands if c["manba"] == "kadr" and sounds_like(c["nomi"], said)), None)
        if on_screen:
            name, brand = on_screen["nomi"], on_screen
        elif brand is None or brand["manba"] != "kadr" or not (find_spoken(name, inp["caption"])
                                                                or find_spoken(name, speech)):
            name, brand = said, {"nomi": said, "manba": "llm"}
    # a brand read on screen counts only if something else says it is the brand: the caption, the speech, a tag or
    # the LLM (a chat name in a screen recording repeats on frames too, it is not a brand)
    confirmed = bool(name) and bool(find_spoken(name, inp["caption"]) or find_spoken(name, speech)
                                    or (said and sounds_like(said, name)) or re.search(r"[@#]\w", inp["caption"]) and
                                    any(sounds_like(re.split(r"[_.]", m)[0], name)
                                        for m in re.findall(r"[@#]([\w.]+)", inp["caption"])))
    signals: list[dict] = []

    # a: the same brand on screen in >= 2 frames
    screen = next((c for c in cands if c["manba"] == "kadr" and name and phon(c["nomi"]) == phon(name)), None) \
        or next((c for c in cands if c["manba"] == "kadr" and name and sounds_like(c["nomi"], name)), None)
    times = sorted(set(screen["vaqtlar"])) if screen else []
    signals.append(_signal("a", len(times) >= 2 and confirmed and not _is_platform(name),
                           [{"iqtibos": screen["nomi"], "manba": "kadr", "vaqt_s": t} for t in times] if screen else [],
                           ("matn teskari yozilgan (oyna yoki selfi) — teskari OCR bilan o'qildi; "
                            if screen and screen.get("teskari") else "")
                           + "mahsulot tasviri emas, kadrdagi yozuv bo'yicha (OCR)"
                           + ("" if confirmed or not times else "; yozuv brend ekani boshqa manbada tasdiqlanmadi")))

    # b: the brand / product name in the speech or the caption (ASR-tolerant)
    ev_b = []
    if name:
        w = find_spoken(name, inp["caption"])
        if w:
            ev_b.append({"iqtibos": w, "manba": "izoh", "vaqt_s": None})
        for t, s in inp["speech"]:
            w = find_spoken(name, s)
            if w:
                ev_b.append({"iqtibos": w, "manba": "nutq", "vaqt_s": t})
                break
    signals.append(_signal("b", not _is_platform(name), ev_b,
                           f"«{name}» bilan fonetik moslik (nutqni avtomatik tanishda xato bo'lishi mumkin)" if name else
                           "brend topilmadi"))

    source = "llm" if data else "qoidalar"
    # c: effect / benefit claims (verified quotes only)
    ev_c: list[dict] = []
    rejected: list[str] = []
    if data:
        for q in data.get("samara_davolari") or []:
            where = _source_of(str(q.get("iqtibos") or ""), q.get("manba"), inp)
            if where:
                ev_c.append({"iqtibos": q["iqtibos"], "manba": where[0], "vaqt_s": where[1]})
            else:
                rejected.append(str(q.get("iqtibos") or "")[:80])
    else:
        for t, s in inp["speech"]:
            if EFFECT_RE.search(s):
                ev_c.append({"iqtibos": s.strip()[:160], "manba": "nutq", "vaqt_s": t})
        if EFFECT_RE.search(inp["caption"]):
            ev_c.append({"iqtibos": inp["caption"].strip()[:160], "manba": "izoh", "vaqt_s": None})
    signals.append(_signal("c", confirmed, ev_c[:4],
                           (f"tasdiqlanmagan iqtiboslar tashlandi: {'; '.join(rejected)}" if rejected else "")
                           + ("" if confirmed else "brend tasdiqlanmadi: da'vo mahsulotga bog'lanmadi")))

    # d: something you buy, not a free platform feature
    ev_d: list[dict] = []
    note_d = ""
    if _is_platform(name) or _is_platform((data or {}).get("brend")):
        note_d = "bepul platforma yoki uning funksiyasi"
    elif data:
        st = data.get("sotiladigan_tovar") or {}
        note_d = str(st.get("sabab") or "")
        if st.get("bor"):
            q = st.get("iqtibos")
            where = _source_of(str(q), st.get("manba"), inp) if q else None
            if where:
                ev_d.append({"iqtibos": q, "manba": where[0], "vaqt_s": where[1]})
            elif times:  # the product is the brand seen on screen
                ev_d.append({"iqtibos": name, "manba": "kadr", "vaqt_s": times[0]})
    else:  # without the LLM: a product word in the same caption / speech segment as the brand
        for src, text, t in [("izoh", inp["caption"], None)] + [("nutq", s, t) for t, s in inp["speech"]]:
            m = PRODUCT_RE.search(text)
            if m and name and find_spoken(name, text):
                ev_d.append({"iqtibos": m.group(0), "manba": src, "vaqt_s": t})
                note_d = "tovar nomi (so'zlar ro'yxati bo'yicha)"
                break
    signals.append(_signal("d", confirmed and not note_d.startswith("bepul"), ev_d,
                           note_d if confirmed or note_d.startswith("bepul") else "brend tasdiqlanmadi"))

    # e: @brand / #brand in the caption
    ev_e = []
    if name:
        for m in re.finditer(r"[@#]([\w.]+)", inp["caption"]):
            base = re.split(r"[_.]", m.group(1))[0]
            if sounds_like(base, name) or phon(base) == phon(name):
                ev_e.append({"iqtibos": m.group(0), "manba": "izoh", "vaqt_s": None})
    signals.append(_signal("e", True, ev_e, "" if ev_e else "izohda brend @tegi yoki #heshtegi yo'q"))

    # f: the brand in the account's other recent posts
    ev_f = []
    if name and history:
        for h in history:
            if find_spoken(name, h["matn"]):
                ev_f.append({"iqtibos": h["havola"], "manba": "post", "vaqt_s": None})
    signals.append(_signal("f", not _is_platform(name), ev_f,
                           f"oxirgi {len(history or [])} ta saqlangan postdan {len(ev_f)} tasida" if history is not None
                           else "akkauntning boshqa postlari yo'q (qo'lda yuklangan material)"))

    n = sum(s["bor"] for s in signals)
    shown = name if confirmed else (said if said and not _owned(said, owner) else None)  # never an unconfirmed word
    out = {"belgilar": signals, "soni": n, "chegara": THRESHOLD, "brend": shown,
           "mahsulot": (data or {}).get("mahsulot"), "xulosa": CATEGORY if n >= THRESHOLD else None,
           "manba": source, "nima_qilish": TODO if n >= THRESHOLD else None}
    if stats:
        out["llm"] = stats
    return out


def apply_to_report(report: dict, native: dict) -> dict:
    """The report keeps the check; a likely hidden ad no longer says "does not look like an ad"."""
    report["yashirin_reklama"] = native
    if native.get("xulosa"):
        report["reklama_ehtimoli"] = CATEGORY
        report["reklama_ehtimoli_sabab"] = [f"{s['kod']}) {s['nomi']}" for s in native["belgilar"] if s["bor"]]
        report["eslatmalar"] = [e for e in report.get("eslatmalar") or []
                                if not (isinstance(e, dict) and "reklama" in (e.get("matn") or "").lower()
                                        and ("belgilari bor, tijoriy belgi yo'q" in (e.get("matn") or "")
                                             or e.get("id") == "N-REKLAMA-EMAS-EHTIMOLI"))]
    return report
