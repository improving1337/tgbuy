"""Private chat navigation. SerializeChat guards the whole interaction, including I/O."""

from aiogram.exceptions import TelegramBadRequest

from .db import write_session
from .icons import render
from .keyboards import inline_keyboard, reply_keyboard
from .models import User


async def remember(uid, chat_id, message_id, *, content=False):
    # A notification can finish concurrently with navigation. Never move the
    # pointer behind a newer message. Negative IDs mark non-menu content.
    async with write_session() as session:
        owner = await session.get(User, uid)
        key = str(chat_id)
        if owner and message_id >= abs(owner.panels.get(key, 0)):
            owner.panels = {**owner.panels, key: -message_id if content else message_id}


async def notice(bot, uid, text, markup=None, plain=False):
    for premium in (True, False):
        try:
            sent = await bot.send_message(
                uid,
                text if plain else render(text, premium),
                parse_mode="HTML",
                reply_markup=markup(premium) if markup else None,
            )
        except TelegramBadRequest:
            if not premium:
                raise
            continue
        await remember(uid, uid, sent.message_id, content=True)
        return


async def show_panel(msg, uid, screen, icons, active):
    def body(premium):
        if screen.get("plain_emoji"):
            return screen["text"]
        return render(screen["text"], premium)

    bot = msg.bot
    chat = msg.chat.id
    if active > 0:
        for premium in (True, False):
            try:
                await bot.edit_message_text(
                    chat_id=chat,
                    message_id=active,
                    text=body(premium),
                    parse_mode="HTML",
                    reply_markup=inline_keyboard(screen, icons, premium),
                )
                return
            except TelegramBadRequest as exc:
                why = exc.message.lower()
                if "not modified" in why:
                    return
                if (
                    "not found" in why
                    or "can't be edited" in why
                    or "cannot edit" in why
                ):
                    break
    for premium in (True, False):
        markup = (
            reply_keyboard(icons, premium)
            if screen["reply"]
            else inline_keyboard(screen, icons, premium)
        )
        try:
            sent = await bot.send_message(
                chat,
                body(premium),
                parse_mode="HTML",
                reply_markup=markup,
            )
        except TelegramBadRequest:
            if not premium:
                raise
            continue
        await remember(uid, chat, sent.message_id)
        return
