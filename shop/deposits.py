"""One ledger posting per verified invoice. Ambiguous payouts stay reserved."""

import asyncio
import logging
from datetime import timedelta
from uuid import uuid4

from aiogram.exceptions import TelegramAPIError
from sqlalchemy import select

from . import banka, channels, cryptobot, db, ton
from .config import settings
from .finance import converted, credit_ref, from_usdt, log, quote, release
from .keyboards import resume_keyboard
from .loyalty import percent, tier
from .models import Config, Payment, RocketInvoice, User, now
from .panels import notice
from .xrocket import FINAL, PENDING, GatewayError, api


def invoices(store, user):
    return [
        x
        for x in reversed(list(store.all(RocketInvoice)))
        if x.uid == user.id and x.testnet == settings.xrocket_testnet
    ]


def create(store, user, rubles, rate, fee, exact_cents=None):
    c = store.cfg
    if (
        not settings.xrocket_token
        or not c["rocket"]
        or not c["low"] <= rubles <= c["high"]
    ):
        raise ValueError
    if exact_cents is not None:
        cents = exact_cents
        net, current_fee = from_usdt(c, cents, rate)
        if net != rubles:
            raise ValueError
    else:
        current_fee, cents = quote(c, rubles, rate)
    if current_fee != fee:
        raise ValueError
    return save_invoice(store, user, rubles, cents, "xrocket", rate, fee)


def create_ton(store, user, rubles, rate):
    c = store.cfg
    if not channels.enabled(c, "ton") or not c["low"] <= rubles <= c["high"]:
        raise ValueError
    fee = percent(rubles * 100, channels.fee(c, "ton"))
    amount = ton.convert(rubles * 100 + fee, rate)
    if amount < ton.MIN_PAYMENT:
        raise ValueError
    nano = ton.unique_amount(store, amount)
    bill = save_invoice(store, user, rubles, nano, "ton", rate, fee)
    bill.link = f"ton://transfer/{settings.wallet_address}?amount={nano}"
    bill.status = "active"
    return bill


FIAT_METHODS = (*banka.METHODS, "cryptobot")


def create_fiat(store, user, rubles, method):
    if (
        not channels.enabled(store.cfg, method)
        or method not in FIAT_METHODS
        or not store.cfg["low"] <= rubles <= channels.limit(store.cfg, method)
    ):
        raise ValueError
    fee = percent(rubles * 100, channels.fee(store.cfg, method))
    return save_invoice(
        store,
        user,
        rubles,
        rubles * 100 + fee,
        method,
        None,
        fee,
    )


def save_invoice(store, user, rubles, cents, method, rate, fee):
    recent = [
        x for x in invoices(store, user) if x.date > now() - timedelta(minutes=15)
    ]
    if sum(x.status in PENDING for x in recent) >= 3:
        raise ValueError
    return store.add(
        RocketInvoice,
        uid=user.id,
        reference=str(uuid4()) if method != "xrocket" else uuid4().hex,
        method=method,
        remind_at=now() + timedelta(hours=1),
        testnet=settings.xrocket_testnet,
        cents=cents,
        rubles=rubles,
        fee_kopecks=fee,
        rate=rate,
    )


def credit(store, bill, legacy_rate=None):
    if (
        bill.status != "paid"
        or not bill.provider_id
        or bill.testnet != settings.xrocket_testnet
        or bill.credited_at
    ):
        raise ValueError
    if not bill.rate and bill.method == "xrocket":
        if not legacy_rate:
            raise ValueError
        bill.rate = legacy_rate
        bill.rubles = converted(bill.cents, legacy_rate)
        bill.fee_rub = 0
    if not bill.rubles or bill.rubles < 1:
        raise ValueError
    buyer = store[User][bill.uid]
    buyer.cash += bill.rubles
    log(store, buyer, "deposit", bill.rubles, bill.id)
    bill.credited_at = now()
    parent = store[User].get(buyer.parent)
    if parent and parent.id > 0 and parent.id != buyer.id and buyer.id > 0:
        rate = tier(store, parent, True)[0][2]
        reward = percent(bill.rubles, rate)
        if reward:
            credit_ref(
                parent,
                reward,
                reward if bill.method in banka.METHODS else 0,
                reward if bill.method == "ton" else 0,
            )
            log(store, parent, "reward", reward, bill.id)
            if not parent.blocked:
                from .ui.deposits import reward_message

                store.reward_notice = (
                    parent.id,
                    reward_message(buyer, bill, rate, reward),
                )


async def send_reward(bot, event):
    if bot and event:
        try:
            await notice(bot, *event)
        except TelegramAPIError:
            logging.warning("Referral notification could not be delivered")


def settled(bill):
    return bill.status in FINAL and not (
        bill.method == "ton"
        and bill.status == "expired"
        and bill.date > now() - timedelta(days=2)
    )


async def synchronize(identifier, uid, action, bot=None, manual=False):
    credited = None
    async with db.sessions() as session:
        bill = await session.get(RocketInvoice, identifier)
        if not bill or bill.uid != uid or bill.testnet != settings.xrocket_testnet:
            raise GatewayError
        if settled(bill):
            return True
        if action == "create" and bill.status != "creating":
            raise GatewayError
    try:
        gateway = {"ton": ton, "xrocket": api, "cryptobot": cryptobot}.get(
            bill.method, banka
        )
        result = await gateway.sync(bill, action)
    except GatewayError:
        result = None
    async with db.transaction() as store:
        row = store[RocketInvoice][identifier]
        if settled(row):
            return True
        row.checked_at = now()
        if result is None:
            return False
        if row.provider_id and row.provider_id != result.provider_id:
            return False
        if row.status == "partially_paid" and result.status == "active":
            return True
        if row.status == "creating" and result.status == "cancelled":
            row.remind_at = None
        if isinstance(result, banka.BankResult):
            row.bank_error = result.error
            if result.total is not None:
                row.cents = result.total
        if (
            row.method == "ton"
            and result.provider_id
            and any(
                x.provider_id == result.provider_id
                for x in store.all(RocketInvoice)
                if x.id != row.id
            )
        ):
            return False
        row.provider_id = result.provider_id
        row.status = result.status
        row.link = result.link
        if row.status == "paid":
            row.paid_at = now()
            row.remind_at = None
            if row.rate or row.method in FIAT_METHODS:
                credit(store, row)
                credited = row.rubles
    await send_reward(bot, store.reward_notice)
    if credited and bot and not manual:
        from .ui.base import rub
        from .ui.locale_ru import tr

        try:
            await notice(
                bot,
                uid,
                "✅ "
                + tr(
                    "На основной баланс зачислено <b>{0}</b>. Счёт #{1}.",
                    rub(credited),
                    identifier,
                ),
                markup=(
                    lambda premium: resume_keyboard(
                        identifier, store.cfg["icons"], premium
                    )
                )
                if row.checkout_id
                else None,
            )
        except TelegramAPIError:
            logging.getLogger(__name__).warning(
                "Could not notify about invoice %s", identifier
            )
    return True


async def sync_payout(pid, submit=False):
    async with db.sessions() as session:
        p = await session.get(Payment, pid)
        if p.method == "ton":
            return False
        if p.status != "sending":
            return True
    try:
        if p.method == "card":
            async with db.sessions() as session:
                config = await session.get(Config, 1)
                active = channels.enabled(config.values, "card")
            if submit and not active:
                raise GatewayError
            result = await banka.payout(p, submit, allow_retry=active)
        else:
            result = await api.payout(p, submit)
    except GatewayError:
        result = None
    async with db.transaction() as store:
        row = store[Payment][pid]
        if row.status != "sending":
            return True
        row.checked_at = now()
        if result is None:
            return False
        remote, status = result
        if row.provider_id and row.provider_id != remote:
            return False
        row.provider_id = remote
        row.sealed_card = None
        if status == "finished":
            row.status = "paid"
        elif status == "failed":
            release(store, row, "failed")
    return True


async def remind(bot, identifier):
    from .ui.deposits import reminder

    async with db.transaction() as store:
        bill = store[RocketInvoice][identifier]
        if (
            not bill.remind_at
            or bill.remind_at > now()
            or bill.status not in ("expired", "cancelled", "active")
        ):
            return
        bill.remind_at = None
        if (not bill.provider_id and bill.method != "ton") or store[User][
            bill.uid
        ].blocked:
            return
        uid = bill.uid
        text = reminder(bill)
    try:
        await notice(bot, uid, text)
    except TelegramAPIError:
        logging.warning("Could not send invoice reminder %s", identifier)


async def poll_deposits(bot):
    while True:
        await asyncio.sleep(10)
        try:
            async with db.sessions() as session:
                cutoff = now() - timedelta(seconds=30)
                stmt = (
                    select(RocketInvoice.id, RocketInvoice.uid, RocketInvoice.remind_at)
                    .where(
                        RocketInvoice.testnet == settings.xrocket_testnet,
                        (
                            RocketInvoice.status.in_(PENDING)
                            | (
                                (RocketInvoice.method == "ton")
                                & (RocketInvoice.status == "expired")
                                & (
                                    RocketInvoice.checked_at
                                    < now() - timedelta(minutes=5)
                                )
                            )
                            | (
                                (RocketInvoice.remind_at <= now())
                                & RocketInvoice.status.in_(["expired", "cancelled"])
                            )
                        ),
                        RocketInvoice.method.in_(
                            (["xrocket"] if settings.xrocket_token else [])
                            + (["cryptobot"] if cryptobot.enabled() else [])
                            + (list(banka.METHODS) if banka.enabled() else [])
                            + (["ton"] if not settings.xrocket_testnet else [])
                        ),
                        RocketInvoice.date < now() - timedelta(seconds=15),
                        (RocketInvoice.date > now() - timedelta(days=2))
                        | (
                            (RocketInvoice.status == "active")
                            & RocketInvoice.provider_id.is_not(None)
                        ),
                        (RocketInvoice.checked_at.is_(None))
                        | (RocketInvoice.checked_at < cutoff),
                    )
                    .order_by(
                        RocketInvoice.checked_at.asc().nullsfirst(), RocketInvoice.id
                    )
                    .limit(10)
                )
                batch = (await session.execute(stmt)).all()
                payouts = list(
                    await session.scalars(
                        select(Payment.id)
                        .where(
                            Payment.status == "sending",
                            Payment.method.in_(
                                (["card"] if banka.enabled() else [])
                                + (["xrocket"] if settings.xrocket_token else [])
                            ),
                            Payment.testnet == settings.xrocket_testnet,
                            Payment.checked_at < cutoff,
                        )
                        .order_by(Payment.checked_at)
                        .limit(10)
                    )
                )
            for pid in payouts:
                await sync_payout(pid)
                await asyncio.sleep(1)
            for identifier, uid, due in batch:
                ok = await synchronize(identifier, uid, "check", bot)
                if ok and due and due <= now():
                    await remind(bot, identifier)
                await asyncio.sleep(1)
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "Payment reconciliation: %s", type(exc).__name__
            )
