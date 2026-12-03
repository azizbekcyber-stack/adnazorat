"""Bildirishnoma postini joriy qoidalar va pipeline bilan qayta tahlil qilish (hisobot versiyalanadi).

    python -I scripts/qayta_tahlil.py 7b379bb5b5e0 [--sabab "..."]

Yangi hisobot keyingi versiya (v2, v3, ...) bo'ladi; eski hisobotlar o'chirilmaydi va bildirishnoma sahifasidagi
"Hisobot tarixi"dan ochiladi. Audit logga "qayta_tahlil" yoziladi. Ishlab turgan server uchun xuddi shu amal:
POST /api/monitoring/alerts/{id}/qayta-tahlil.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("bildirishnoma", nargs="*", help="bildirishnoma id(lar)i")
    ap.add_argument("--post", action="append", default=[], metavar="PLATFORMA/KANAL/POST_ID",
                    help="Noaniq ro'yxatidagi post (bildirishnomasiz), masalan instagram/asalshodieva/1797...")
    ap.add_argument("--sabab", default=None, help="audit uchun sabab")
    ap.add_argument("--data", default=None, help="ma'lumot papkasi (standart: serverniki)")
    args = ap.parse_args()
    from app.api import create_app

    svc = create_app(data_dir=args.data).state.svc
    mon = svc.get_monitor()
    for ref in args.post:
        pl, kanal, pid = ref.split("/", 2)
        r = mon.reanalyze_post(pl, kanal, pid, who="skript", sabab=args.sabab)
        n = r["yangi"]
        print(f"{r['post']}: {r['oldingi']['hisobot_id']} -> v{n['versiya']} {n['hisobot_id']} ({n['daraja']}), "
              f"tur: {n['turi']}, belgilar: {n['belgilar']}" + (f", bildirishnoma {n['bildirishnoma']}" if n["bildirishnoma"] else ""))
    for aid in args.bildirishnoma:
        r = mon.reanalyze_alert(aid, who="skript", sabab=args.sabab)
        o, n = r["oldingi"], r["yangi"]
        print(f"{aid}: v{o['versiya']} {o['hisobot_id']} ({o['daraja']}) -> v{n['versiya']} {n['hisobot_id']} "
              f"({n['daraja']}, qoida {n['qoidalar']}), holat: {n['holat']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
