"""Reconcile xRocket outside the store snapshot and never mutate demo balances."""

import asyncio
import logging
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from . import db
from .config import settings
from .models import RocketInvoice, now
from .xrocket import FINAL, PENDING, GatewayError, api


def invoices(store, user):
    return [
        x
        for x in reversed(list(store.all(RocketInvoice)))
        if x.uid == user.id and x.testnet == settings.xrocket_testnet
    ]


def balance(store, user):
    return sum(x.cents for x in invoices(store, user) if x.status == "paid")


def create(store, user, cents):
    if (
        not settings.xrocket_token
        or not store.cfg["rocket"]
        or not 100 <= cents <= 100000
    ):
        raise ValueError
    recent = [
        x for x in invoices(store, user) if x.date > now() - timedelta(minutes=15)
    ]
    if sum(x.status in PENDING for x in recent) >= 3:
        raise ValueError
    return store.add(
        RocketInvoice,
        uid=user.id,
        reference=uuid4().hex,
        testnet=settings.xrocket_testnet,
        cents=cents,
    )


def reconcile(bill, result):
    if bill.status in FINAL:
        return
    if bill.provider_id and bill.provider_id != result.provider_id:
        raise GatewayError
    if bill.status == "partially_paid" and result.status == "active":
        return
    bill.provider_id = result.provider_id
    bill.status = result.status
    bill.link = result.link
    if result.status == "paid":
        bill.paid_at = now()


async def synchronize(identifier, uid, action):
    async with db.sessions() as session:
        bill = await session.get(RocketInvoice, identifier)
        if not bill or bill.uid != uid or bill.testnet != settings.xrocket_testnet:
            raise GatewayError
        if bill.status in FINAL:
            return True
        if action == "create" and bill.status != "creating":
            raise GatewayError
        if (
            action == "check"
            and bill.checked_at
            and now() - bill.checked_at < timedelta(seconds=3)
        ):
            return True
    # The reference was committed before the POST. On ambiguous failures,
    # retry only a GET by that same reference, never create a second invoice.
    try:
        result = await api.sync(bill, action)
    except GatewayError:
        result = None
    async with db.sessions.begin() as session:
        row = await session.get(RocketInvoice, identifier, with_for_update=True)
        if row.status in FINAL:
            return True
        row.checked_at = now()
        if result is not None:
            reconcile(row, result)
    return result is not None


async def poll_deposits():
    while True:
        await asyncio.sleep(10)
        try:
            async with db.sessions() as session:
                cutoff = now() - timedelta(seconds=30)
                stmt = (
                    select(RocketInvoice.id, RocketInvoice.uid)
                    .where(
                        RocketInvoice.testnet == settings.xrocket_testnet,
                        RocketInvoice.status.in_(PENDING),
                        RocketInvoice.date < now() - timedelta(seconds=15),
                        RocketInvoice.date > now() - timedelta(days=2),
                        (RocketInvoice.checked_at.is_(None))
                        | (RocketInvoice.checked_at < cutoff),
                    )
                    .order_by(
                        RocketInvoice.checked_at.asc().nullsfirst(), RocketInvoice.id
                    )
                    .limit(10)
                )
                batch = (await session.execute(stmt)).all()
            for identifier, uid in batch:
                await synchronize(identifier, uid, "check")
                await asyncio.sleep(1)
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "xRocket reconciliation: %s", type(exc).__name__
            )
