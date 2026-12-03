r"""The bot's Telegram profile (app/bot_profile.py) without starting the bot.

    .venv\Scripts\python -I scripts/bot_profil.py          # name, descriptions, menus, no groups
    .venv\Scripts\python -I scripts/bot_profil.py --rasm   # the same and the profile photo (once)

The bot sets the texts itself on every start; the photo only here (Telegram keeps every uploaded photo).
Reads TELEGRAM_BOT_TOKEN and TELEGRAM_RUXSAT from .env.
"""
import argparse
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
except ImportError:  # pragma: no cover
    pass

from app.bot import Bot, BotError, parse_allowed  # noqa: E402
from app.bot_profile import AVATAR, apply_profile, upload_photo  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rasm", action="store_true", help=f"profil rasmini ham yuklash ({AVATAR.name})")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs hold the token
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("TELEGRAM_BOT_TOKEN berilmagan (.env).")
        return 1
    bot = Bot(token, parse_allowed(os.environ.get("TELEGRAM_RUXSAT")))
    changed = apply_profile(bot)
    print("O'zgardi:", ", ".join(changed) if changed else "hech narsa (hammasi joyida)")
    if args.rasm:
        try:
            upload_photo(bot)
            print("Profil rasmi yuklandi.")
        except BotError as e:
            print("Rasm yuklanmadi:", e)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
