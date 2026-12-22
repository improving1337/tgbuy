import asyncio
import logging
from contextlib import suppress
from dataclasses import asdict
from itertools import groupby
from secrets import token_hex

from aiogram import Dispatcher
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import CallbackQuery, ErrorEvent, InputMediaDocument, Message, Update

from . import ton
from .config import settings
from .controller import interact
from .db import transaction
from .deposits import send_reward, sync_payout, synchronize
from .keyboards import MENU_LABELS, payout_keyboard, ticket_keyboard
from .middleware import SerializeChat
from .models import Order, Payment, Ticket, Unit, User
from .panels import notice, remember, show_panel
from .ui.base import View, rub
from .ui.community import support_notice
from .ui.deposits import detail, payout_detail, preview
from .ui.locale_ru import tr
from .ui.start_links import formatted
from .ui.texts import ERROR, WITHDRAW
from .uploads import document
from .xrocket import GatewayError, api


async def send_order(msg, uid, oid):
    async with transaction() as db:
        order = db[Order][oid]
        if order.uid != uid or order.status != "done" or db[User][uid].blocked:
            return
        items = [x.archive for x in db.all(Unit) if x.delivery == oid and x.archive]
        if not items or len(items) != order.qty:
            raise ValueError
    try:
        for kind, batch in groupby(items, key=lambda item: "text" in item):
            if kind:
                for item in batch:
                    try:
                        sent = await msg.answer(item["text"], parse_mode=None)
                    except TelegramRetryAfter as exc:
                        await asyncio.sleep(exc.retry_after + 1)
                        sent = await msg.answer(item["text"], parse_mode=None)
                    await remember(uid, msg.chat.id, sent.message_id, content=True)
            else:
                await send_files(msg, uid, oid, [item["file_id"] for item in batch])
        return True
    except TelegramAPIError:
        return False


async def send_files(msg, uid, oid, files):
    for i in range(0, len(files), 10):
        group = files[i : i + 10]
        caption = tr("Заказ #{0}", oid)
        if len(group) == 1:
            sent = await msg.answer_document(group[0], caption=caption)
            await remember(uid, msg.chat.id, sent.message_id, content=True)
        else:
            sent = await msg.answer_media_group(
                [
                    InputMediaDocument(media=file, caption=caption if j == 0 else None)
                    for j, file in enumerate(group)
                ]
            )
            await remember(uid, msg.chat.id, sent[-1].message_id, content=True)


async def notify_admin(bot, admin, tid, text, icons):
    try:
        await notice(
            bot, admin, text, lambda premium: ticket_keyboard(tid, icons, premium)
        )
    except TelegramAPIError as exc:
        logging.warning(
            "Ticket #%s notification to admin %s failed: %s",
            tid,
            admin,
            type(exc).__name__,
        )


async def handle(
    event: Message | CallbackQuery, event_update: Update, bot_name: str, album=None
):
    cb = isinstance(event, CallbackQuery)
    msg = event.message if cb else event
    user = event.from_user
    files = None
    menu = None
    if not cb and msg.text and not msg.reply_to_message and not msg.forward_origin:
        menu = MENU_LABELS.get(msg.text)
        if menu:
            with suppress(TelegramAPIError):
                await msg.delete()
    if not cb and msg.document and user.id in settings.admin_ids:
        async with transaction() as db:
            owner = db[User].get(user.id)
            uploading = (
                owner
                and not owner.blocked
                and (owner.screen.get("input") or [None])[0] == "aunits"
                and isinstance(owner.screen["input"][-1], dict)
                and owner.screen["input"][-1].get("mode") == "file"
            )
        if not uploading:
            await notice(
                msg.bot,
                user.id,
                "ℹ️ " + tr("Откройте /admin → Добавить товары и выберите «Файл»."),
            )
            return
        try:
            files = [await document(part) for part in (album or [msg])]
        except ValueError:
            await notice(
                msg.bot,
                user.id,
                "ℹ️ "
                + tr(
                    "Файлы не добавлены. Проверьте, что документы не пустые и не содержат файлов авторизации. ZIP должен быть без пароля и до 20 МБ."
                ),
            )
            return
    async with transaction() as db:
        old = db[User].get(user.id)
        incoming = "" if cb else menu or (msg.text or "").strip()
        route = old.screen.get("input") if old else None
        if (
            not cb
            and not menu
            and msg.text
            and route
            and route[0] == "aunits"
            and isinstance(route[-1], dict)
            and route[-1].get("mode") == "messages"
        ):
            incoming = msg.text
        card_input = (
            not cb
            and not menu
            and msg.text
            and not msg.text.startswith("/")
            and old
            and (old.screen.get("input") or [None])[0] == "xcard"
        )
        screen, alert = interact(
            db,
            user.id,
            "@" + user.username if user.username else "—",
            incoming,
            event.data if cb else None,
            settings.admin_ids,
            bot_name,
            event_update.update_id,
            files=files,
            display_name=user.first_name,
        )
        db[User][user.id].display_name = user.full_name
        icons = db.cfg["icons"]
        if screen and screen.get("request") and screen["request"][0] == "support":
            ticket = db[Ticket][screen["request"][1]]
            notification = support_notice(ticket, db[User][user.id])
            receivers = [
                uid
                for uid in settings.admin_ids
                if uid > 0
                and uid != user.id
                and not (uid in db[User] and db[User][uid].blocked)
            ]
        active = db[User][user.id].panels.get(str(msg.chat.id), 0) if cb or menu else 0
    if card_input:
        with suppress(TelegramAPIError):
            await msg.delete()
    await send_reward(msg.bot, db.reward_notice)
    if cb:
        with suppress(TelegramBadRequest):
            await event.answer(alert, show_alert=bool(alert))
    if alert:
        if not cb:
            await notice(msg.bot, user.id, "⚠️ " + alert)
        return
    while screen.get("request"):
        kind, identifier, action = screen["request"]
        if kind in ("ton_notice", "ton_result"):
            await show_panel(msg, user.id, screen, icons, active)
            p = db[Payment][identifier]
            if kind == "ton_notice":
                body = View().block(
                    tr("Заявка на вывод #{0}", p.id),
                    Способ="TON (GRAM)",
                    Сумма=rub(p.amount),
                    Никнейм=p.recipient or "—",
                    Telegram_ID=p.uid,
                )
                for admin in settings.admin_ids:
                    with suppress(TelegramAPIError):
                        await notice(
                            msg.bot,
                            admin,
                            body.text,
                            lambda premium: payout_keyboard(p.id, icons, premium),
                        )
            else:
                body = View().block(
                    tr("Заявка на вывод #{0}", p.id),
                    Способ="TON (GRAM)",
                    Сумма=rub(p.amount),
                    Статус=WITHDRAW[p.status],
                )
                with suppress(TelegramAPIError):
                    await notice(msg.bot, p.uid, body.text)
            return
        if kind == "support":
            await asyncio.gather(
                show_panel(msg, user.id, screen, icons, active),
                *(
                    notify_admin(msg.bot, admin, identifier, notification, icons)
                    for admin in receivers
                ),
            )
            return
        if kind == "documents":
            if cb:
                with suppress(TelegramAPIError):
                    await msg.edit_reply_markup(reply_markup=None)
            sent = await send_order(msg, user.id, identifier)
            delivery = (
                "Товар отправлен в этот чат."
                if sent
                else "⚠️ Не удалось отправить весь заказ. Повторите получение бесплатно или обратитесь в поддержку."
            )
            await show_panel(
                msg,
                user.id,
                {**screen, "text": screen["text"] + "\n\n" + delivery},
                icons,
                0,
            )
            if sent and action:
                await notice(msg.bot, user.id, formatted(action))
            return
        if kind == "rate":
            try:
                rate = (
                    await ton.rub_rate()
                    if identifier == "ton"
                    else await api.rub_rate()
                )
            except GatewayError:
                rate = None
        elif kind == "payout":
            success = await sync_payout(identifier, action == "submit")
        else:
            success = await synchronize(
                identifier, user.id, action, msg.bot, manual=True
            )
        async with transaction() as db:
            buyer = db[User][user.id]
            if buyer.screen.get("token") != screen["token"] or buyer.blocked:
                return
            if kind == "rate":
                view = preview(
                    db, buyer, identifier, action, rate, screen.get("checkout_id")
                )
            elif kind == "payout":
                view = payout_detail(
                    db, buyer, identifier, buyer.id in settings.admin_ids, not success
                )
            else:
                view = detail(db, buyer, identifier, not success, follow=True)
            buyer.screen = screen = {**asdict(view), "token": token_hex(8)}
    await show_panel(msg, user.id, screen, icons, active)


async def error(event: ErrorEvent):
    logging.error("Update failed: %s", type(event.exception).__name__)
    msg = event.update.message
    if event.update.callback_query:
        msg = event.update.callback_query.message
    if msg:
        with suppress(TelegramBadRequest, TelegramForbiddenError):
            await notice(msg.bot, msg.chat.id, "⚠️ " + ERROR)
    return True


def dispatcher(redis):
    dp = Dispatcher(disable_fsm=True)
    guard = SerializeChat(redis)
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(guard)
        observer.register(handle)
    dp.errors.register(error)
    return dp
