"""DOCX → oddiy Markdown (paragraflar + jadvallar). Faqat stdlib, tashqi paket kerak emas.

Ishlatish (yuklab olingan fayllar uchun doim `-I`):
    py -I scripts/docx_to_md.py data/raw/hakaton/dastur/Xakaton_dasturi_kirill.docx docs/hakaton_rasmiy/dastur_kirill.md
"""
import sys
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def para_text(p):
    parts = []
    for node in p.iter():
        if node.tag == W + "t" and node.text:
            parts.append(node.text)
        elif node.tag == W + "tab":
            parts.append("\t")
        elif node.tag in (W + "br", W + "cr"):
            parts.append("\n")
    return "".join(parts).strip()


def cell_text(tc):
    return " ".join(t for t in (para_text(p) for p in tc.iter(W + "p")) if t).replace("|", "\\|")


def table_md(tbl):
    rows = []
    for tr in tbl.findall(W + "tr"):
        rows.append([cell_text(tc) for tc in tr.findall(W + "tc")])
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(out)


def main(src, dst):
    with zipfile.ZipFile(src) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    blocks = []
    for el in body:
        if el.tag == W + "p":
            t = para_text(el)
            if t:
                blocks.append(t)
        elif el.tag == W + "tbl":
            blocks.append(table_md(el))
    with open(dst, "w", encoding="utf-8") as f:
        f.write("\n\n".join(blocks) + "\n")
    print(f"{dst}: {len(blocks)} blok")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
