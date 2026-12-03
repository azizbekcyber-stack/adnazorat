"""Run the HTTP API (app/api.py) with uvicorn.

Uploaded images and downloaded Telegram pages are untrusted data, so run in isolated mode; this launcher adds
the project root to sys.path itself:

    .venv\\Scripts\\python -I scripts\\serve.py                       ->  http://127.0.0.1:8000/docs
    If web/dist exists (Lochinbek: cd web && npm run build), the UI is at http://127.0.0.1:8000/ too.
    .venv\\Scripts\\python -I scripts\\serve.py --host 0.0.0.0 --port 8000   (frontend on another machine)

Environment: AI17_CORS_ORIGINS, LLM_MODE (none|local|claude), LLM_MODEL, AI17_MODEL, AI17_DATA, AI17_KESH
(see app/api.py). LLM_MODE may also be set in .env.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
LOOPBACK = ("127.0.0.1", "localhost", "::1")


def local_names() -> list[str]:
    """For --host 0.0.0.0: this computer's name and its IPv4 addresses (how another machine on the network calls it)."""
    import socket

    names = {socket.gethostname()}
    try:
        names |= set(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return sorted(names)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Reklama nazorati API serveri")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-warmup", action="store_true",
                    help="OCR modellari va PDF brauzerini ishga tushishda oldindan isitmaslik")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    import os

    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env", override=False)
    except ImportError:  # pragma: no cover
        pass
    if args.host not in LOOPBACK and not os.environ.get("ADMIN_TOKEN"):
        # open to the network: without a key anybody there could change decisions and sources (docs/17, X1)
        print(f"Server {args.host} manzilida (tarmoqqa ochiq) ADMIN_TOKEN siz ishga tushmaydi: .env ga ADMIN_TOKEN "
              f"yozing yoki --host 127.0.0.1 bilan ishga tushiring.", file=sys.stderr)
        return 2
    if args.host not in LOOPBACK:  # the Host names this server answers to (TrustedHostMiddleware, docs/17 X7)
        extra = local_names() if args.host in ("0.0.0.0", "::") else [args.host]
        os.environ["AI17_ALLOWED_HOSTS"] = ",".join(x for x in [os.environ.get("AI17_ALLOWED_HOSTS", ""), *extra] if x)
    import uvicorn

    from app.api import app, warm_up

    if not args.no_warmup:
        warm_up(app)  # background thread: the first image and the first PDF of the demo are fast
    from app.monitoring import start_from_env

    mon = start_from_env(app.state.svc)  # the monitor with its saved mode (manual by default: no background work)
    if mon is not None:
        app.state.svc.monitor = mon
        auto = mon.mode["rejim"] == "avtomatik"
        print(f"[kuzatuv] rejim: {'avtomatik, har ' + format(mon.interval_min, 'g') + ' daqiqada' if auto else "qo'lda (fon tekshiruvi yo'q)"}",
              flush=True)
        for f in mon.feeds:
            print(f"[kuzatuv] {f.platform} ({f.source.name}): {', '.join(f.channels)}"
                  + (f" ({f.note})" if f.note else ""), flush=True)
    from app.tv import attach as attach_tv

    tv = attach_tv(app)  # live TV channels (docs/18): /api/tv/*, active channels resume
    for c in tv.channels_list():
        if c.get("faol"):
            print(f"[tv] {c['nom']}: {c['manba']}", flush=True)
    if not os.environ.get("ADMIN_TOKEN"):
        print("[kuzatuv] ADMIN_TOKEN yo'q: qarorlar va manbalarni kalitsiz o'zgartirish mumkin (faqat shu kompyuter, "
              "audit log yoziladi)", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
