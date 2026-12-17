import logging
from contextlib import suppress
from dataclasses import asdict
from secrets import token_hex

from aiogram import Dispatcher
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import CallbackQuery, ErrorEvent, Message, Update

from .config import settings
from .controller import interact
from .db import transaction
from .deposits import synchronize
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
    guard = SerializeChat(redis)
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(guard)
        observer.register(handle)
    dp.errors.register(error)
    return dp
