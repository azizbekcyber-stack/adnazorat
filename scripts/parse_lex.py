"""lex.uz hujjat sahifasini (saqlangan HTML) moddalarga ajratadi.

Ishlatish (loyiha ildizidan):
    py -I scripts/parse_lex.py data/raw/lex/orq776_uz_latn.html data/law/orq776_uz_latn
    py -I scripts/parse_lex.py data/raw/lex/orq776_ru.html      data/law/orq776_ru

Natija: <out>.json (moddalar ro'yxati) va <out>.md (o'qish uchun).
Faqat standart kutubxona ishlatiladi.
"""
import json
import re
import sys
from html.parser import HTMLParser

KEEP = {"TEXT_HEADER_DEFAULT": "header", "CLAUSE_DEFAULT": "clause",
        "ACT_TEXT": "text", "BY_DEFAULT": "text", "CHANGES_ORIGINS": "change"}
VOID = {"br", "img", "hr", "input", "meta", "link"}


class LexParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.cur = None          # (kind, start_depth, parts, elem_id)
        self.skip_depth = None   # lx_elem2 (menyu) ichidagi matnni tashlab ketamiz
        self.items = []

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        self.depth += 1
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if self.cur is None and tag == "div":
            for c in cls:
                if c in KEEP:
                    self.cur = (KEEP[c], self.depth, [], None)
                    break
        elif self.cur is not None:
            if "lx_elem2" in cls and self.skip_depth is None:
                self.skip_depth = self.depth
            elif a.get("id") and self.cur[3] is None and re.fullmatch(r"-?\d+", a["id"]):
                self.cur = (self.cur[0], self.cur[1], self.cur[2], a["id"])

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.skip_depth is not None and self.depth == self.skip_depth:
            self.skip_depth = None
        if self.cur is not None and self.depth == self.cur[1]:
            kind, _, parts, eid = self.cur
            text = re.sub(r"\s+", " ", "".join(parts)).strip()
            if text:
                self.items.append({"kind": kind, "id": eid, "text": text})
            self.cur = None
        self.depth -= 1

    def handle_data(self, data):
        if self.cur is not None and self.skip_depth is None:
            self.cur[2].append(data)


ART_RE = re.compile(r"^(\d+)-(?:modda|моdda|модда)\.\s*(.*)$")
ART_RE_RU = re.compile(r"^Статья\s+(\d+)\.\s*(.*)$")
CH_RE = re.compile(r"^(\d+)-(?:bob|боб)\.\s*(.*)$")
CH_RE_RU = re.compile(r"^Глава\s+(\d+)\.\s*(.*)$")


def build(items):
    articles, chapter, cur, preamble = [], None, None, []
    for it in items:
        t = it["text"]
        if it["kind"] == "header":
            m = CH_RE.match(t) or CH_RE_RU.match(t)
            if m:
                chapter = {"no": int(m.group(1)), "title": m.group(2)}
                continue
        if it["kind"] in ("clause", "header"):
            m = ART_RE.match(t) or ART_RE_RU.match(t)
            if m:
                cur = {"article": int(m.group(1)), "title": m.group(2),
                       "chapter": chapter, "lex_id": it["id"],
                       "paragraphs": [], "changes": []}
                articles.append(cur)
                continue
        if cur is None:
            preamble.append(t)
        elif it["kind"] == "change":
            cur["changes"].append(t)
        else:
            cur["paragraphs"].append(t)
    return preamble, articles


def main(src, out):
    p = LexParser()
    p.feed(open(src, encoding="utf-8").read())
    preamble, arts = build(p.items)
    doc = {"source_file": src, "preamble": preamble, "articles": arts}
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    with open(out + ".md", "w", encoding="utf-8") as f:
        last_ch = None
        for a in arts:
            if a["chapter"] and a["chapter"] != last_ch:
                f.write(f"\n# {a['chapter']['no']}-bob. {a['chapter']['title']}\n")
                last_ch = a["chapter"]
            f.write(f"\n## {a['article']}-modda. {a['title']}\n\n")
            for para in a["paragraphs"]:
                f.write(para + "\n\n")
            for ch in a["changes"]:
                f.write(f"> {ch}\n\n")
    print(f"{len(arts)} modda, {sum(len(a['paragraphs']) for a in arts)} xatboshi -> {out}.json/.md")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1], sys.argv[2])
