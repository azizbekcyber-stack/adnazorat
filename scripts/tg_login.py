"""One-time Telethon login for the channel monitor (app/monitoring.py). Interactive: phone number and the code
Telegram sends. The session file is a login key: it stays on this machine (*.session is in .gitignore).

    .venv/bin/python -I scripts/tg_login.py

Needs TG_API_ID and TG_API_HASH in .env (my.telegram.org -> API development tools). Session path: TG_SESSION or
data/train/raw/api/monitoring/kuzatuv (the server's default data folder).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    from dotenv import load_dotenv
    from telethon.sync import TelegramClient

    load_dotenv(ROOT / ".env")
    api_id, api_hash = os.environ.get("TG_API_ID"), os.environ.get("TG_API_HASH")
    if not api_id or not api_hash:
        print(".env da TG_API_ID va TG_API_HASH yo'q (my.telegram.org -> API development tools)")
        return 1
    from app.api import DEFAULT_DATA

    session = os.environ.get("TG_SESSION") or str(DEFAULT_DATA / "monitoring" / "kuzatuv")
    Path(session).parent.mkdir(parents=True, exist_ok=True)
    with TelegramClient(session, int(api_id), api_hash) as c:  # asks for the phone and the code
        me = c.get_me()
        print(f"Kirildi: {me.first_name} (id {me.id}). Sessiya: {session}.session")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
