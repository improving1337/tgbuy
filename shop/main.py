import asyncio
import logging
from contextlib import suppress
from dataclasses import asdict
from secrets import token_hex

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import CallbackQuery, ErrorEvent, Message, Update
from redis.asyncio import Redis

from .config import settings
from .controller import interact
from .db import engine, transaction
from .deposits import poll_deposits, synchronize
from .keyboards import inline_keyboard, reply_keyboard
from .middleware import SerializeChat
from .models import User
from .ui.deposits import detail
from .ui.texts import ERROR


async def deliver(msg, edit, screen, icons):
    for ids in [icons, {}] if icons else [{}]:
        kb = reply_keyboard(ids) if screen["reply"] else inline_keyboard(screen, ids)
        if edit and not screen["reply"]:
            try:
                await msg.edit_text(screen["text"], reply_markup=kb)
                return
            except TelegramBadRequest as exc:
                if "not modified" in exc.message:
                    return
                if ids:
                    continue
        try:
            await msg.answer(screen["text"], reply_markup=kb)
            return
        except TelegramBadRequest:
            if not ids:
                raise


async def handle(event: Message | CallbackQuery, event_update: Update, bot_name: str):
    cb = isinstance(event, CallbackQuery)
    msg = event.message if cb else event
    user = event.from_user
    async with transaction() as db:
        screen, alert = interact(
            db,
            user.id,
            "@" + user.username if user.username else "—",
            "" if cb else (msg.text or "").strip(),
            event.data if cb else None,
            settings.admin_ids,
            bot_name,
            event_update.update_id,
        )
        icons = db.cfg["icons"]
    if cb:
        with suppress(TelegramBadRequest):
            await event.answer(alert, show_alert=bool(alert))
    if alert:
        if not cb:
            await msg.answer(alert)
        return
    if screen.get("request"):
        invoice_id, action = screen["request"]
        success = await synchronize(invoice_id, user.id, action)
        async with transaction() as db:
            buyer = db[User][user.id]
            if buyer.screen.get("token") != screen["token"] or buyer.blocked:
                return
            view = detail(db, buyer, invoice_id, not success)
            buyer.screen = screen = {**asdict(view), "token": token_hex(8)}
    await deliver(msg, cb, screen, icons)


async def error(event: ErrorEvent):
    logging.error("Update failed: %s", type(event.exception).__name__)
    msg = event.update.message
    if event.update.callback_query:
        msg = event.update.callback_query.message
    if msg:
        with suppress(TelegramBadRequest, TelegramForbiddenError):
            await msg.answer(ERROR)
    return True


def dispatcher(redis):
    dp = Dispatcher(disable_fsm=True)
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(SerializeChat(redis))
        observer.register(handle)
    dp.errors.register(error)
    return dp


async def main():
    if not settings.bot_token:
        raise SystemExit("Set BOT_TOKEN in .env")
    bot = Bot(
        settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode="HTML", link_preview_is_disabled=True),
    )
    async with Redis.from_url(settings.redis_url) as redis:
        await redis.ping()
        poller = (
            asyncio.create_task(poll_deposits()) if settings.xrocket_token else None
        )
        try:
            await dispatcher(redis).start_polling(
                bot, bot_name=(await bot.me()).username
            )
        finally:
            if poller:
                poller.cancel()
                with suppress(asyncio.CancelledError):
                    await poller
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
