"""Telegram bot (app/bot.py): a client of the local API, so start the API first.

    .venv\\Scripts\\python -I scripts/serve.py
    .venv\\Scripts\\python -I scripts/bot.py

Settings in .env: TELEGRAM_BOT_TOKEN (from @BotFather), TELEGRAM_RUXSAT (inspectors' user ids, comma separated),
TELEGRAM_FUQARO (default on: everybody else is a citizen with the complaint gate; 0 = inspectors only), ADMIN_TOKEN
(if the API has one), AI17_API (default http://127.0.0.1:8000). Run with -I: the bot handles material sent by users.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
except ImportError:  # pragma: no cover
    pass

from app.bot import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
