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
from .deposits import sync_payout, synchronize
from .keyboards import inline_keyboard, reply_keyboard
from .middleware import SerializeChat
from .models import User
from .ui.deposits import detail, payout_detail, preview
from .ui.locale_ru import tr
from .ui.texts import ERROR
from .uploads import archive
from .xrocket import GatewayError, api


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


async def handle(
    event: Message | CallbackQuery, event_update: Update, bot_name: str, album=None
):
    cb = isinstance(event, CallbackQuery)
    msg = event.message if cb else event
    user = event.from_user
    files = None
    if not cb and msg.document and user.id in settings.admin_ids:
        async with transaction() as db:
            owner = db[User].get(user.id)
            uploading = (
                owner
                and not owner.blocked
                and (owner.screen.get("input") or [None])[0] == "aunits"
            )
        if not uploading:
            await msg.answer(
                tr("Откройте /admin → Добавить товары и перейдите к загрузке ZIP.")
            )
            return
        try:
            files = [await archive(part) for part in (album or [msg])]
        except ValueError:
            await msg.answer(
                tr(
                    "Группа не добавлена. Проверьте, что каждый файл — непустой ZIP без пароля до 20 МБ."
                )
            )
            return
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
            files=files,
        )
        icons = db.cfg["icons"]
    if cb:
        with suppress(TelegramBadRequest):
            await event.answer(alert, show_alert=bool(alert))
    if alert:
        if not cb:
            await msg.answer(alert)
        return
    while screen.get("request"):
        kind, identifier, action = screen["request"]
        if kind == "rate":
            try:
                rate = await api.rub_rate()
            except GatewayError:
                rate = None
        elif kind == "payout":
            success = await sync_payout(identifier, action == "submit")
        else:
            success = await synchronize(identifier, user.id, action)
        async with transaction() as db:
            buyer = db[User][user.id]
            if buyer.screen.get("token") != screen["token"] or buyer.blocked:
                return
            if kind == "rate":
                view = preview(db, buyer, identifier, action, rate)
            elif kind == "payout":
                view = payout_detail(
                    db, buyer, identifier, buyer.id in settings.admin_ids, not success
                )
            else:
                view = detail(db, buyer, identifier, not success)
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
