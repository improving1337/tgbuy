"""Banka Bot RUB payments. The merchant tariff adds the payer's fee."""

import asyncio
import json
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID

import aiohttp

from .config import settings
from .models import now
from .xrocket import GatewayError, RemoteInvoice

FEE = 8
METHODS = ("sbp", "card")
BASE = "https://api.banka.bot/v1/payments"


def enabled():
    return bool(settings.banka_api_key and not settings.xrocket_testnet)


async def request(bill):
    headers = {"Authorization": f"Bearer {settings.banka_api_key.get_secret_value()}"}
    url, verb, payload = BASE, "POST", None
    if bill.provider_id:
        url += "/" + str(UUID(bill.provider_id))
        verb = "GET"
    else:
        headers["Idempotency-Key"] = bill.reference
        payload = dict(
            amount=bill.rubles,
            currency="RUB",
            method=bill.method,
            order_id=bill.reference,
            description="Пополнение баланса",
        )
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=30)
    ) as session:
        async with session.request(
            verb, url, json=payload, headers=headers, allow_redirects=False
        ) as response:
            if verb == "POST" and response.status in (400, 401, 403):
                return None
            if response.status != (201 if verb == "POST" else 200):
                raise GatewayError
            return json.loads(await response.text(), parse_float=Decimal)


async def sync(bill, action):
    if not enabled() or bill.method not in METHODS or action not in ("check", "create"):
        raise GatewayError
    if not bill.provider_id and (now() - bill.date).total_seconds() > 900:
        raise GatewayError
    try:
        data = await request(bill)
        if data is None and not bill.provider_id:
            return RemoteInvoice(None, "cancelled", None)
        pid = str(UUID(data["payment_id"]))
        status = {
            "pending": "active",
            "paid": "paid",
            "expired": "expired",
            "cancelled": "cancelled",
        }[data["status"]]
        if (
            bill.provider_id
            and pid != bill.provider_id
            or data["order_id"] != bill.reference
            or data["currency"] != "RUB"
            or data["method"] != bill.method
            or Decimal(str(data["amount"])) != bill.rubles
        ):
            raise GatewayError
        link = None
        if status in ("active", "paid"):
            if Decimal(str(data["amount_total"])) * 100 != bill.cents:
                # The link was never shown. Do not send an unexpected price.
                if not bill.provider_id and status == "active":
                    return RemoteInvoice(pid, "cancelled", None)
                raise GatewayError
        if status == "active":
            link = data["payment_url"]
            parsed = urlsplit(link)
            if parsed.scheme != "https" or parsed.netloc != "pay.banka.bot":
                raise GatewayError
        return RemoteInvoice(pid, status, link)
    except (
        aiohttp.ClientError,
        asyncio.TimeoutError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        ArithmeticError,
    ) as exc:
        raise GatewayError from exc
