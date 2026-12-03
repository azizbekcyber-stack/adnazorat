"""The bot's Telegram profile, set through the Bot API instead of by hand in @BotFather.

  * Every start (Bot.run): name, short description ("About" on the profile), description (shown in an empty chat
    before /start), the command menu and "cannot be added to groups". Texts are compared with getMy* first and only
    changed ones are sent (Telegram rate-limits setMyName).
  * Two command menus: citizens (every private chat) and inspectors (a chat scope for each TELEGRAM_RUXSAT id, so
    /kanal is shown to inspectors only). An inspector who never opened the bot has no chat yet: skipped, set later.
  * The profile photo (app/assets/bot_avatar.jpg, drawn from app/assets/logo.svg) is uploaded only on request
    (scripts/bot_profil.py --rasm): Telegram keeps every uploaded photo, so it is not repeated on each start.
  * A failure here never stops the bot: the profile is decoration, the checks are the product.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .bot import Bot

AVATAR = Path(__file__).resolve().parent / "assets" / "bot_avatar.jpg"

NAME = "AdNazorat"
SHORT_DESCRIPTION = ("Reklamani \"Reklama to'g'risida\"gi Qonun bo'yicha tekshiraman: matn, rasm, video, "
                     "Telegram post.")
DESCRIPTION = (
    "🛡 AdNazorat reklamani \"Reklama to'g'risida\"gi Qonun bo'yicha tekshiradi.\n\n"
    "Yuboring:\n"
    "• reklama matni yoki Telegram post havolasi;\n"
    "• rasm yoki skrinshot;\n"
    "• video (20 MB gacha).\n\n"
    "Natija: 🟢 YASHIL · 🟡 SARIQ · 🔴 QIZIL.\n"
    "Qoidabuzarlik belgisi bo'lsa, roziligingiz bilan shikoyat qo'mita xodimiga yuboriladi. "
    "Telefon raqamingiz so'ralmaydi.\n\n"
    "Bu yuridik xulosa emas: yakuniy qarorni inspektor qabul qiladi.")
CITIZEN_COMMANDS = [
    {"command": "start", "description": "Boshlash"},
    {"command": "yordam", "description": "Qanday foydalaniladi"},
    {"command": "bekor", "description": "Dalil so'rovini bekor qilish"},
]
INSPECTOR_COMMANDS = [
    {"command": "start", "description": "Boshlash va ID"},
    {"command": "yordam", "description": "Nimalarni tekshira olaman"},
    {"command": "kanal", "description": "Kanalning oxirgi postlarini tekshirish: /kanal nom"},
]

log = logging.getLogger("ai17.bot")


def _set_text(bot: "Bot", get: str, set_: str, field: str, value: str) -> bool:
    """getMy<X> -> setMy<X> only if it differs. True if it was changed."""
    from .bot import BotError

    try:
        current = bot.tg(get)
        if isinstance(current, dict) and current.get(field) == value:
            return False
    except BotError:
        pass  # cannot read: try to set anyway
    bot.tg(set_, **{field: value})
    return True


def apply_profile(bot: "Bot") -> list[str]:
    """Texts, menus and settings. Returns what was changed (for the log); errors are logged, never raised."""
    from .bot import BotError

    done: list[str] = []
    steps = [
        ("nom", lambda: _set_text(bot, "getMyName", "setMyName", "name", NAME)),
        ("qisqa tavsif", lambda: _set_text(bot, "getMyShortDescription", "setMyShortDescription",
                                           "short_description", SHORT_DESCRIPTION)),
        ("tavsif", lambda: _set_text(bot, "getMyDescription", "setMyDescription", "description", DESCRIPTION)),
        ("fuqaro menyusi", lambda: bot.tg("setMyCommands", commands=CITIZEN_COMMANDS,
                                          scope={"type": "all_private_chats"}) or True),
        ("guruhga qo'shilmaydi", lambda: bot.tg("setMySettings", can_join_groups=False) or True),
    ]
    for label, step in steps:
        try:
            if step():
                done.append(label)
        except BotError as e:
            log.warning("profil (%s): %s", label, bot._hide(str(e)))
    inspectors = 0
    for user in sorted(bot.allowed):
        try:
            bot.tg("setMyCommands", commands=INSPECTOR_COMMANDS, scope={"type": "chat", "chat_id": user})
            inspectors += 1
        except BotError as e:  # usually "chat not found": the inspector has not opened the bot yet
            log.info("profil: inspektor menyusi %s uchun qo'yilmadi (%s)", user, bot._hide(str(e)))
    if inspectors:
        done.append(f"inspektor menyusi ({inspectors})")
    return done


def upload_photo(bot: "Bot", path: Path = AVATAR) -> None:
    """setMyProfilePhoto with a static JPG (Telegram keeps the old one in the profile's photo history)."""
    bot.tg("setMyProfilePhoto", photo='{"type": "static", "photo": "attach://rasm"}',
           files={"rasm": (path.name, path.read_bytes(), "image/jpeg")})
