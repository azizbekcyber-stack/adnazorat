"""Dalil arxivi: video bildirishnomalar uchun dalil paketlari (app/evidence.py) va asl postlar tekshiruvi.

    python -I scripts/dalil_arxivi.py                 # paketi yo'q video bildirishnomalarga paket yaratadi
    python -I scripts/dalil_arxivi.py --qayta         # hammasini joriy hisobotdan qayta yaratadi
    python -I scripts/dalil_arxivi.py --tekshir       # paketlar xeshini manifest bilan solishtiradi
    python -I scripts/dalil_arxivi.py --asl-postlar   # oxirgi 7 kun postlari hali bormi

Har yaratish va o'chirilgan post audit logga yoziladi.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--qayta", action="store_true")
    ap.add_argument("--tekshir", action="store_true")
    ap.add_argument("--asl-postlar", action="store_true")
    ap.add_argument("--data", default=None)
    args = ap.parse_args()
    from app import evidence
    from app.api import create_app

    svc = create_app(data_dir=args.data).state.svc
    mon = svc.get_monitor()
    if args.asl_postlar:
        for r in mon.check_originals(who="skript"):
            print(f"{r['id']} {r['kanal']}/{r['post_id']}: {r['holat']}")
        return 0
    bad = 0
    for p in sorted((mon.dir / "alerts").glob("*.json")):
        a = json.loads(p.read_text(encoding="utf-8"))
        try:
            rep = svc.load(a["hisobot_id"])
        except Exception:  # noqa: BLE001
            continue
        if rep.get("kirish_turi") != "video":
            continue
        has = evidence.manifest_of(mon.evidence_dir, a["id"]) is not None
        if args.tekshir:
            problems = evidence.verify(mon.evidence_dir, a["id"]) if has else ["paket yo'q"]
            bad += bool(problems)
            print(f"{a['id']} {a['kanal']}: {'butun' if not problems else '; '.join(problems)}")
            continue
        if has and not args.qayta:
            continue
        note = mon.ensure_evidence(a, rep, who="skript")
        print(f"{a['id']} {a['kanal']}: " + (f"xato: {note['xato']}" if note and note.get("xato") else
                                            f"paket: oraliq {note['oraliq_s']}, klip {note['klip_oraliq_s']}, "
                                            f"{note['fayllar']} fayl"))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
