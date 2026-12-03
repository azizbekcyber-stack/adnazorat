"""Qoida o'zgarganda saqlangan natijalar va ochiq bildirishnomalarni joriy qoidalar bilan qayta baholash (LLM'siz).

    python -I scripts/qayta_baholash.py            # o'zgartiradi
    python -I scripts/qayta_baholash.py --dry-run  # faqat ko'rsatadi

1) Brend akkaunti qoidasi: brendning o'z akkauntidagi «noaniq» natijalar -> reklama / oz_mahsuloti (asl LLM javobi
hisobotda saqlanadi; kuzatuvdagi manbaning QIZIL/SARIQ natijasiga bildirishnoma yaratiladi).
2) Post ro'yxati saqlanmagan eski ommaviy tekshiruvlar: ro'yxat saqlangan natijalardan tiklanadi.
3) "yangi" va "korilmoqda" holatidagi bildirishnomalar saqlangan tasnif va hisobot bilan tekshiriladi (app/reevaluate.py).
Endi asossiz bo'lganlari o'chirilmaydi: "bekor_qilindi" holatiga o'tadi, sababi ("Tizim tomonidan bekor qilindi
(qoida vX)") bildirishnomada va audit logda. Ishlab turgan server shu papkani o'qiydi: o'zgarish darhol ko'rinadi.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="hech narsa o'zgartirmasdan natijani ko'rsatish")
    ap.add_argument("--data", default=None, help="ma'lumot papkasi (standart: serverniki)")
    args = ap.parse_args()
    from app.api import create_app
    from app.reevaluate import CANCELLED, RULES_VERSION, reevaluate

    svc = create_app(data_dir=args.data).state.svc
    mon, checker = svc.get_monitor(), svc.link_checker
    from app.reevaluate import apply_brand_rule

    brand = apply_brand_rule(checker, mon, svc, dry_run=args.dry_run)
    print(f"Brend akkaunti qoidasi: {len(brand)} ta «noaniq» natija -> reklama / oz_mahsuloti")
    for r in brand:
        print(f"- {r['platforma']}/{r['kanal']}/{r['post_id']} ({r['joy']}): {r['daraja']}"
              + (f", bildirishnoma {r['bildirishnoma']}" if r["bildirishnoma"] else ""))
    if not args.dry_run:
        import json

        from app.bulk_results import rebuild_bulk_record
        from app.atomic import write_text

        for p in sorted(checker.dir.glob("*.json")):
            if p.name == "postlar_kesh.json":
                continue
            rec = json.loads(p.read_text(encoding="utf-8"))
            if rebuild_bulk_record(checker, mon, rec):
                write_text(p, json.dumps(rec, ensure_ascii=False, indent=1))
                print(f"Ommaviy tekshiruv #{rec['id']}: postlar ro'yxati tiklandi, sanoqlar {rec['sanoqlar']}")
    rows = reevaluate(mon, svc, dry_run=args.dry_run)
    print(f"Qoida {RULES_VERSION}: {len(rows)} ta ochiq bildirishnoma{' (dry-run)' if args.dry_run else ''}")
    for r in rows:
        mark = "BEKOR" if r["keyin"] == CANCELLED else ("qisman" if r["olib_tashlanadi"] else "turadi")
        print(f"- {r['id']} {r['kanal']}: {r['oldin']} -> {r['keyin']} [{mark}]"
              + (f" | olib tashlandi: {', '.join(r['olib_tashlanadi'])}" if r["olib_tashlanadi"] else "")
              + (f" | {r['sabab']}" if r["sabab"] else ""))
    print(f"Bekor qilindi: {sum(r['keyin'] == CANCELLED for r in rows)}, qoldi: {sum(r['keyin'] != CANCELLED for r in rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
