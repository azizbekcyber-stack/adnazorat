"""JS bundle ichidan o'qiladigan matnlarni (UI matnlari) ajratib oladi.

Ishlatish: py -I scripts/js_strings.py data/raw/hakaton/sayt/bundle.js data/raw/hakaton/sayt/matnlar.txt
"""
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
code = open(src, encoding="utf-8", errors="replace").read()

# "..." , '...' va `...` ichidagi literal'lar
pat = re.compile(r'"((?:[^"\\\n]|\\.){12,})"|\'((?:[^\'\\\n]|\\.){12,})\'|`((?:[^`\\]|\\.){12,})`')
seen, out = set(), []
for m in pat.finditer(code):
    s = next(g for g in m.groups() if g is not None)
    # kod emas, tabiiy til bo'lsin: kamida 2 ta bo'sh joy va harflar ko'p
    letters = sum(ch.isalpha() for ch in s)
    if s.count(" ") < 2 or letters < 0.6 * len(s.replace(" ", "")):
        continue
    if re.search(r"[{};=<>]|function|return|\bvar\b|\bconst\b|=>|\\u00", s):
        continue
    s = s.replace("\\n", " ").strip()
    if s not in seen:
        seen.add(s)
        out.append(s)

with open(dst, "w", encoding="utf-8") as f:
    f.write("\n".join(out))
print(f"{len(out)} ta matn -> {dst}")
